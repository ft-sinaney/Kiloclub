"""Exams: question paper + syllabus upload, question list, rubric (generate / upload / edit / approve)."""
from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config
from ..access import exam_caps, get_exam_for, require_role, visible_exam_filter
from ..ai import resolve_provider, usage
from ..ai.documents import load_upload
from ..ai.types import ProviderError, QuestionSpec
from ..db import get_db
from ..ids import clean_code, next_paper_number
from ..files import exam_dir, read_file, write_file
from ..models import CAMP_CHIEF, ROLE_CHAIRMAN, AuditLog, Exam, Question, Subject, User
from ..rubric import CSV_TEMPLATE, normalize_criteria, parse_rubric_csv, parse_rubric_json, rubric_problems
from ..security import current_user
from ..serializers import exam_out


def exam_view(db: Session, user: User, exam: Exam, detail: bool = True) -> dict:
    return exam_out(exam, detail=detail, caps=exam_caps(user, exam))

router = APIRouter(prefix="/api", tags=["exams"])


def audit(db: Session, user: User, action: str, target: str, **detail) -> None:
    db.add(AuditLog(user_id=user.id, action=action, target=target, detail=detail))


async def _read_uploads(files: list[UploadFile] | None) -> list[tuple[str, bytes]]:
    out = []
    for f in files or []:
        if not f.filename:
            continue
        data = await f.read()
        if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"'{f.filename}' is larger than {config.MAX_UPLOAD_MB} MB")
        out.append((f.filename, data))
    return out


def _load(uploads: list[tuple[str, bytes]]) -> tuple[str, list[bytes], bool]:
    """-> (text, page images, any scan without text). Raises ProviderError with a teacher-friendly message."""
    texts, pages, scanned = [], [], False
    for name, data in uploads:
        doc = load_upload(name, data)
        if doc.text.strip():
            texts.append(doc.text)
        if doc.pages:
            pages += doc.pages
        if doc.pages and not doc.has_text_layer:
            scanned = True
    return "\n".join(texts), pages, scanned


def _store_pages(exam: Exam, kind: str, pages: list[bytes], replace: bool = True) -> list[str]:
    d = exam_dir(exam.id)
    old = list(getattr(exam, f"{kind}_pages") or [])
    start = 0 if replace else len(old)
    names = [] if replace else old
    for i, png in enumerate(pages, start=start):
        name = f"{kind}_{i + 1}.png"
        write_file(d / name, png)
        names.append(name)
    return names


def _apply_documents(exam: Exam, qp: tuple[str, list[bytes]] | None, syl: tuple[str, list[bytes]] | None) -> None:
    if qp is not None:
        exam.qp_text = qp[0]
        exam.qp_pages = _store_pages(exam, "qp", qp[1])
    if syl is not None:
        exam.syllabus_text = syl[0]
        exam.syllabus_pages = _store_pages(exam, "syllabus", syl[1])


def _questions_from_specs(exam: Exam, specs: list[QuestionSpec]) -> None:
    exam.questions.clear()
    for i, s in enumerate(specs):
        exam.questions.append(Question(position=i, number=s.number, text=s.text, max_marks=s.max_marks, rubric=[]))
    _reset_rubric(exam)


def _reset_rubric(exam: Exam) -> None:
    exam.status = "draft"
    exam.rubric_source = ""
    exam.rubric_approved_by = None
    exam.rubric_approved_at = None


def _charge(exam: Exam, used, provider) -> None:
    """Record what an AI call cost on the exam, whether or not it succeeded: the provider bills either way."""
    exam.usage = usage.merge(exam.usage, used, getattr(provider, "model", "") or "", getattr(provider, "price", None))


def _analyse(db: Session, user: User, exam: Exam) -> str | None:
    """Extract questions from the stored paper. Returns a warning message instead of raising."""
    d = exam_dir(exam.id)
    images = [read_file(d / n) for n in exam.qp_pages] if not exam.qp_text.strip() else []
    provider = None
    try:
        provider = resolve_provider(db, user)
        with usage.track() as used:
            try:
                specs = provider.analyse_paper(exam.qp_text, images, exam.syllabus_text)
            finally:
                _charge(exam, used, provider)
    except ProviderError as exc:
        return str(exc)
    _questions_from_specs(exam, specs)
    return None


@router.get("/exams")
def list_exams(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The exams the user may read: the chairperson sees all, a chief and their additionals see the chief's."""
    q = select(Exam).order_by(Exam.created_at.desc())
    cond = visible_exam_filter(user)
    if user.role == "admin":
        return []
    if cond is not None:
        q = q.where(cond)
    return [exam_view(db, user, e, detail=False) for e in db.scalars(q).all()]


class ExamIn(BaseModel):
    subject_id: int
    title: str = Field(min_length=2, max_length=160)
    paper_number: str | None = None
    chief_id: int
    start_date: date
    end_date: date
    semester: int | None = Field(default=None, ge=1, le=12)


def _check_unique_exam(db: Session, title: str, number: str, exclude_id: int | None = None) -> None:
    q = select(Exam.id).where(func.lower(Exam.title) == title.lower())
    if exclude_id:
        q = q.where(Exam.id != exclude_id)
    if db.scalar(q):
        raise HTTPException(status.HTTP_409_CONFLICT, f"A question paper named '{title}' already exists. Names must be unique.")
    q = select(Exam.id).where(func.lower(Exam.paper_number) == number.lower())
    if exclude_id:
        q = q.where(Exam.id != exclude_id)
    if db.scalar(q):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Paper number {number} is already used. Numbers must be unique.")


def _chief_or_422(db: Session, chief_id: int) -> User:
    chief = db.get(User, chief_id)
    if chief is None or chief.camp_role != CAMP_CHIEF or not chief.active:
        raise HTTPException(422, "Choose one of the allocated chiefs")
    return chief


def _check_dates(start: date, end: date) -> None:
    if end < start:
        raise HTTPException(422, "The end date cannot be before the start date")


@router.post("/exams", status_code=201)
def create_exam(body: ExamIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The chairperson creates the exam: class and subject, semester, dates, a unique name and paper number, and the
    chief who will run it. The chief uploads the question paper and syllabus and builds the rubric."""
    require_role(user, ROLE_CHAIRMAN)
    subject = db.get(Subject, body.subject_id)
    if subject is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Subject not found")
    chief = _chief_or_422(db, body.chief_id)
    _check_dates(body.start_date, body.end_date)
    title = body.title.strip()
    try:
        number = clean_code(body.paper_number, "Paper number") if body.paper_number else next_paper_number(db)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    _check_unique_exam(db, title, number)
    exam = Exam(subject_id=subject.id, title=title, paper_number=number, created_by=user.id, chief_id=chief.id,
                semester=body.semester or subject.semester, start_date=body.start_date, end_date=body.end_date)
    db.add(exam)
    db.flush()
    audit(db, user, "exam.create", f"exam:{exam.id}", title=title, paper_number=number, chief=chief.chief_code)
    db.commit()
    return exam_view(db, user, exam)


class ExamPatch(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=160)
    paper_number: str | None = None
    chief_id: int | None = None
    start_date: date | None = None
    end_date: date | None = None
    semester: int | None = Field(default=None, ge=1, le=12)


@router.patch("/exams/{exam_id}")
def update_exam(exam_id: int, body: ExamPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Chairperson corrects the exam. Dates and semester can always change; the name, number and chief are fixed
    once the first answer sheet exists."""
    require_role(user, ROLE_CHAIRMAN)
    exam = get_exam_for(db, user, exam_id)
    fixed = bool(exam.sheets)
    if fixed and (body.title or body.paper_number or (body.chief_id and body.chief_id != exam.chief_id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Answer sheets already exist, so the paper's name, number and chief are fixed.")
    title = body.title.strip() if body.title else exam.title
    try:
        number = clean_code(body.paper_number, "Paper number") if body.paper_number else exam.paper_number
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    _check_unique_exam(db, title, number, exclude_id=exam.id)
    if body.chief_id:
        exam.chief_id = _chief_or_422(db, body.chief_id).id
    start, end = body.start_date or exam.start_date, body.end_date or exam.end_date
    if start and end:
        _check_dates(start, end)
    exam.title, exam.paper_number, exam.start_date, exam.end_date = title, number, start, end
    if body.semester:
        exam.semester = body.semester
    audit(db, user, "exam.update", f"exam:{exam.id}", title=title, paper_number=number)
    db.commit()
    return exam_view(db, user, exam)


@router.get("/exams/{exam_id}")
def get_exam(exam_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return exam_view(db, user, get_exam_for(db, user, exam_id))


@router.post("/exams/{exam_id}/papers")
async def upload_papers(
    exam_id: int, qp_text: str = Form(""), syllabus_text: str = Form(""), reanalyse: bool = Form(False),
    qp_files: list[UploadFile] | None = File(None), syllabus_files: list[UploadFile] | None = File(None),
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    """Add or replace the question paper and/or syllabus. Re-reading the questions is refused once sheets exist."""
    exam = get_exam_for(db, user, exam_id, write=True)
    qp_up, syl_up = await _read_uploads(qp_files), await _read_uploads(syllabus_files)
    try:
        qp_t, qp_pages, _ = _load(qp_up)
        syl_t, syl_pages, _ = _load(syl_up)
    except ProviderError as exc:
        raise HTTPException(422, str(exc))
    new_qp = ((qp_text + "\n" + qp_t).strip(), qp_pages) if (qp_text.strip() or qp_up) else None
    new_syl = ((syllabus_text + "\n" + syl_t).strip(), syl_pages) if (syllabus_text.strip() or syl_up) else None
    if (new_qp or reanalyse) and exam.sheets:
        raise HTTPException(status.HTTP_409_CONFLICT, "Answer sheets already exist for this exam; the question paper can no longer be replaced.")
    _apply_documents(exam, new_qp, new_syl)
    warning = _analyse(db, user, exam) if (new_qp or reanalyse) else None
    audit(db, user, "exam.papers", f"exam:{exam.id}", qp=bool(new_qp), syllabus=bool(new_syl))
    db.commit()
    return {**exam_view(db, user, exam), "warning": warning}


class QuestionIn(BaseModel):
    number: str = Field(min_length=1, max_length=20)
    text: str = Field(min_length=1)
    max_marks: float = Field(ge=0, le=1000)


class QuestionsIn(BaseModel):
    questions: list[QuestionIn]


@router.put("/exams/{exam_id}/questions")
def put_questions(exam_id: int, body: QuestionsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Replace the question list (fix numbers/marks, add missing questions). Rubrics of questions that keep their number survive."""
    exam = get_exam_for(db, user, exam_id, write=True)
    if exam.sheets:
        raise HTTPException(status.HTTP_409_CONFLICT, "Answer sheets already exist; the question list can no longer change.")
    numbers = [q.number.strip() for q in body.questions]
    if len(set(n.lower() for n in numbers)) != len(numbers):
        raise HTTPException(422, "Question numbers must be unique")
    keep_rubrics = {q.number.lower(): q.rubric for q in exam.questions}
    exam.questions.clear()
    db.flush()
    for i, q in enumerate(body.questions):
        rub = keep_rubrics.get(q.number.strip().lower(), [])
        exam.questions.append(Question(position=i, number=q.number.strip(), text=q.text.strip(), max_marks=q.max_marks,
                                       rubric=rub))
    if exam.status == "rubric_approved":
        _reset_rubric(exam)
        exam.status = "rubric_draft"
    audit(db, user, "exam.questions", f"exam:{exam.id}", count=len(body.questions))
    db.commit()
    return exam_view(db, user, exam)


# ---- rubric --------------------------------------------------------------------------------

def _specs(exam: Exam) -> list[QuestionSpec]:
    return [QuestionSpec(q.number, q.text, q.max_marks) for q in exam.questions]


def _require_questions(exam: Exam) -> None:
    if not exam.questions:
        raise HTTPException(status.HTTP_409_CONFLICT, "Upload the question paper (or add questions) first.")
    if any(q.max_marks <= 0 for q in exam.questions):
        raise HTTPException(status.HTTP_409_CONFLICT, "Every question needs its maximum marks before a rubric can be made.")


def _set_rubric(exam: Exam, by_number: dict[str, list[dict]], source: str, fit: bool) -> None:
    for q in exam.questions:
        crits = by_number.get(q.number.lower().lstrip("q"))
        if crits is not None:
            q.rubric = normalize_criteria(crits, q.max_marks, fit=fit)
    _reset_rubric(exam)
    exam.status, exam.rubric_source = "rubric_draft", source


@router.post("/exams/{exam_id}/rubric/generate")
def generate_rubric(exam_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    exam = get_exam_for(db, user, exam_id, write=True)
    _require_questions(exam)
    d = exam_dir(exam.id)
    syl_images = [read_file(d / n) for n in exam.syllabus_pages] if not exam.syllabus_text.strip() else []
    try:
        provider = resolve_provider(db, user)
        with usage.track() as used:
            try:
                result = provider.generate_rubric(_specs(exam), exam.syllabus_text, syl_images)
            finally:
                _charge(exam, used, provider)
    except ProviderError as exc:
        db.commit()   # keep the cost of the failed attempt: the provider still billed it
        raise HTTPException(422, str(exc))
    _set_rubric(exam, {k.lower().lstrip("q"): v for k, v in result.items()}, "ai", fit=True)
    audit(db, user, "rubric.generate", f"exam:{exam.id}", engine=provider.name)
    db.commit()
    return exam_view(db, user, exam)


class CriterionIn(BaseModel):
    id: str | None = None
    label: str = Field(min_length=1)
    description: str = ""
    marks: float = Field(ge=0, le=1000)
    concepts: list[str] = []
    keywords: list[str] = []
    visual: bool | None = None     # True/False = the chief's decision that a person marks this drawing; None = guess from the wording


class RubricQuestionIn(BaseModel):
    number: str
    criteria: list[CriterionIn]


class RubricIn(BaseModel):
    questions: list[RubricQuestionIn]


@router.put("/exams/{exam_id}/rubric")
def put_rubric(exam_id: int, body: RubricIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Teacher edits. Numbers are kept as typed; approval is what checks the totals."""
    exam = get_exam_for(db, user, exam_id, write=True)
    known = {q.number.lower() for q in exam.questions}
    for rq in body.questions:
        if rq.number.lower().lstrip("q") not in {k.lstrip("q") for k in known}:
            raise HTTPException(422, f"Unknown question {rq.number}")
    _set_rubric(exam, {rq.number.lower().lstrip("q"): [c.model_dump() for c in rq.criteria] for rq in body.questions}, "edited", fit=False)
    audit(db, user, "rubric.edit", f"exam:{exam.id}")
    db.commit()
    return exam_view(db, user, exam)


@router.get("/rubric/template.csv")
def rubric_template(user: User = Depends(current_user)):
    return Response(CSV_TEMPLATE, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="rubric-template.csv"'})


@router.post("/exams/{exam_id}/rubric/upload")
async def upload_rubric(exam_id: int, file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Teacher's own rubric: JSON or CSV (exact), or a PDF/image/text marking scheme (structured by the AI)."""
    exam = get_exam_for(db, user, exam_id, write=True)
    _require_questions(exam)
    (name, data), = await _read_uploads([file])
    lower = name.lower()
    try:
        if lower.endswith(".json"):
            by_num, fit = parse_rubric_json(data), False
        elif lower.endswith(".csv"):
            by_num, fit = parse_rubric_csv(data), False
        else:
            text, pages, _ = _load([(name, data)])
            provider = resolve_provider(db, user)
            with usage.track() as used:
                try:
                    result = provider.structure_rubric(_specs(exam), text, pages if not text.strip() else [])
                finally:
                    _charge(exam, used, provider)
            by_num, fit = {k.lower().lstrip("q"): v for k, v in result.items()}, True
    except ProviderError as exc:
        db.commit()
        raise HTTPException(422, str(exc))
    wanted = {q.number.lower().lstrip("q") for q in exam.questions}
    missing = sorted(wanted - set(by_num), key=str)
    unknown = sorted(set(by_num) - wanted, key=str)
    if missing or unknown:
        parts = []
        if missing:
            parts.append("missing questions: " + ", ".join(missing))
        if unknown:
            parts.append("not in this paper: " + ", ".join(unknown))
        raise HTTPException(422, "The rubric does not match the question paper (" + "; ".join(parts) + ").")
    _set_rubric(exam, by_num, "upload", fit=fit)
    audit(db, user, "rubric.upload", f"exam:{exam.id}", file=name)
    db.commit()
    return exam_view(db, user, exam)


@router.post("/exams/{exam_id}/rubric/approve")
def approve_rubric(exam_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The gate: no answer is uploaded or marked until a teacher has approved the rubric."""
    exam = get_exam_for(db, user, exam_id, write=True)
    problems = rubric_problems(exam.questions)
    if problems:
        raise HTTPException(422, {"message": "The rubric is not ready to approve.", "problems": problems})
    exam.status = "rubric_approved"
    exam.rubric_version += 1
    exam.rubric_approved_by = user.id
    exam.rubric_approved_at = datetime.now(timezone.utc)
    audit(db, user, "rubric.approve", f"exam:{exam.id}", version=exam.rubric_version)
    db.commit()
    return exam_view(db, user, exam)


@router.get("/exams/{exam_id}/pages/{kind}/{n}")
def exam_page(exam_id: int, kind: str, n: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    exam = get_exam_for(db, user, exam_id)
    if kind not in ("qp", "syllabus"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown document")
    pages = exam.qp_pages if kind == "qp" else exam.syllabus_pages
    if not 1 <= n <= len(pages):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such page")
    return Response(read_file(exam_dir(exam.id) / pages[n - 1]), media_type="image/png")
