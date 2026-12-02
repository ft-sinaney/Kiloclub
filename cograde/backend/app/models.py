"""Database models.

Hierarchy:  Department -> Program (class, e.g. BCA) -> Subject (per semester).
Teachers are linked to subjects (many-to-many); every teacher on the same subject
shares that subject's exams and rubrics.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# Account roles. Everyone except the admin is a teacher. The admin appoints ONE teacher as chairman. The chairman
# then allocates other teachers as chiefs and additionals (User.camp_role), which are not account types.
ROLE_ADMIN = "admin"
ROLE_CHAIRMAN = "chairman"
ROLE_TEACHER = "teacher"
ROLES = (ROLE_ADMIN, ROLE_CHAIRMAN, ROLE_TEACHER)

CAMP_CHIEF = "chief"
CAMP_ADDITIONAL = "additional"


class Department(Base):
    __tablename__ = "departments"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    programs: Mapped[list["Program"]] = relationship(back_populates="department", cascade="all, delete-orphan")


class Program(Base):
    __tablename__ = "programs"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    department: Mapped[Department] = relationship(back_populates="programs")
    subjects: Mapped[list["Subject"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    __table_args__ = (UniqueConstraint("department_id", "name"),)


class Subject(Base):
    __tablename__ = "subjects"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    code: Mapped[str] = mapped_column(String(40), default="")
    semester: Mapped[int] = mapped_column(Integer, default=1)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    program: Mapped[Program] = relationship(back_populates="subjects")
    exams: Mapped[list["Exam"]] = relationship(back_populates="subject", cascade="all, delete-orphan")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    # Unique staff ID (e.g. TCH-0007). Shown wherever a person is named, and usable to sign in.
    staff_id: Mapped[str | None] = mapped_column(String(20), unique=True, index=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Camp allocation by the chairman. A chief heads a "bubble": their additionals plus their exams.
    camp_role: Mapped[str | None] = mapped_column(String(20), nullable=True)  # chief | additional | None
    chief_code: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)  # e.g. CHIEF-001
    chief_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)  # an additional's chief
    department: Mapped[Department | None] = relationship(foreign_keys=[department_id])


class Exam(Base):
    """One exam (e.g. 'Internal 1') for a subject. Shared by every teacher on the subject."""

    __tablename__ = "exams"
    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id"))
    title: Mapped[str] = mapped_column(String(160))  # the question paper's name; unique (checked case-insensitively)
    paper_number: Mapped[str | None] = mapped_column(String(40), unique=True, nullable=True)  # unique, e.g. QP-0003
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    chief_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)  # the chief whose bubble valuates it
    semester: Mapped[int | None] = mapped_column(Integer, nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    qp_text: Mapped[str] = mapped_column(Text, default="")
    syllabus_text: Mapped[str] = mapped_column(Text, default="")
    # Relative file names under UPLOAD_DIR/exam_<id>/ ; lists of page images (PNG).
    qp_pages: Mapped[list] = mapped_column(JSON, default=list)
    syllabus_pages: Mapped[list] = mapped_column(JSON, default=list)
    # draft -> rubric_draft -> rubric_approved
    status: Mapped[str] = mapped_column(String(30), default="draft")
    rubric_source: Mapped[str] = mapped_column(String(30), default="")  # ai | upload | edited
    rubric_version: Mapped[int] = mapped_column(Integer, default=0)
    rubric_approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    rubric_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    subject: Mapped[Subject] = relationship(back_populates="exams")
    # AI tokens and cost spent preparing the exam (reading the paper, building the rubric); sheets track their own.
    usage: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    chief: Mapped["User | None"] = relationship(foreign_keys=[chief_id])
    questions: Mapped[list["Question"]] = relationship(
        back_populates="exam", cascade="all, delete-orphan", order_by="Question.position"
    )
    sheets: Mapped[list["AnswerSheet"]] = relationship(back_populates="exam", cascade="all, delete-orphan")


class Question(Base):
    __tablename__ = "questions"
    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer, default=0)
    number: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    max_marks: Mapped[float] = mapped_column(Float)
    # [{id, label, description, marks, concepts: [..], keywords: [..]}]
    rubric: Mapped[list] = mapped_column(JSON, default=list)
    exam: Mapped[Exam] = relationship(back_populates="questions")


class AnswerSheet(Base):
    __tablename__ = "answer_sheets"
    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"))
    roll_no: Mapped[str] = mapped_column(String(40))
    student_name: Mapped[str] = mapped_column(String(160), default="")
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    pages: Mapped[list] = mapped_column(JSON, default=list)  # page image names
    page_quality: Mapped[list] = mapped_column(JSON, default=list)  # [{page, score, issues}]
    typed_text: Mapped[str] = mapped_column(Text, default="")  # teacher-provided transcript, skips OCR
    ocr_text: Mapped[str] = mapped_column(Text, default="")  # what a free OCR reader read from the pages, unsplit
    # uploaded -> queued -> evaluating -> evaluated | error
    status: Mapped[str] = mapped_column(String(30), default="uploaded")
    error: Mapped[str] = mapped_column(Text, default="")
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    engine: Mapped[str] = mapped_column(String(60), default="")
    # AI tokens, calls and estimated cost spent on this sheet: {input_tokens, output_tokens, calls, cost_usd, model}
    usage: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Set when a chief confirms the whole sheet after rechecking; locks the additional's edits.
    rechecked_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    rechecked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recheck_note: Mapped[str] = mapped_column(Text, default="")
    uploader: Mapped[User] = relationship(foreign_keys=[uploaded_by])
    rechecker: Mapped[User | None] = relationship(foreign_keys=[rechecked_by])
    exam: Mapped[Exam] = relationship(back_populates="sheets")
    answers: Mapped[list["Answer"]] = relationship(
        back_populates="sheet", cascade="all, delete-orphan", order_by="Answer.question_id"
    )
    __table_args__ = (UniqueConstraint("exam_id", "roll_no"),)


class Answer(Base):
    __tablename__ = "answers"
    id: Mapped[int] = mapped_column(primary_key=True)
    sheet_id: Mapped[int] = mapped_column(ForeignKey("answer_sheets.id", ondelete="CASCADE"))
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"))
    transcript: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(30), default="")  # handwriting | typed | pdf_text | teacher
    ocr_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    attempted: Mapped[bool] = mapped_column(Boolean, default=True)
    # pending | flagged | ai_scored | verified
    status: Mapped[str] = mapped_column(String(20), default="pending")
    flag_reasons: Mapped[list] = mapped_column(JSON, default=list)
    ai_marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_breakdown: Mapped[list] = mapped_column(JSON, default=list)
    ai_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_comment: Mapped[str] = mapped_column(Text, default="")
    graded_rubric_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    final_marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Chief recheck: the additional's verified marks are kept here the first time a chief changes them.
    original_marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    recheck_note: Mapped[str] = mapped_column(Text, default="")
    rechecked_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    rechecked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    teacher_note: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rechecker: Mapped[User | None] = relationship(foreign_keys=[rechecked_by])
    sheet: Mapped[AnswerSheet] = relationship(back_populates="answers")
    question: Mapped[Question] = relationship()
    __table_args__ = (UniqueConstraint("sheet_id", "question_id"),)


class AuditLog(Base):
    """Append-only trail of who changed what; marks disputes need this."""

    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(80))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class AiSetting(Base):
    """An AI engine configured in the app. scope 'user': one teacher's own key. scope 'camp': the default the admin
    sets for everyone who has no key of their own. The key is stored encrypted and is never sent back to anyone."""

    __tablename__ = "ai_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    scope: Mapped[str] = mapped_column(String(10))  # user | camp
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True, unique=True)
    provider: Mapped[str] = mapped_column(String(20))  # claude | gemini | openai | custom (custom: camp scope only)
    model: Mapped[str] = mapped_column(String(120), default="")
    base_url: Mapped[str] = mapped_column(String(300), default="")  # custom only
    api_key_enc: Mapped[str] = mapped_column(Text, default="")
    key_hint: Mapped[str] = mapped_column(String(12), default="")  # last 4 characters, for display
    price_in: Mapped[float | None] = mapped_column(Float, nullable=True)  # USD per million tokens, optional
    price_out: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AppSetting(Base):
    """Small camp-wide settings (for example which handwriting reader is in use)."""

    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(String(200), default="")
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
