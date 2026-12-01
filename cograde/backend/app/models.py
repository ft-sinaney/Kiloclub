"""Database models.

Hierarchy:  Department -> Program (class, e.g. BCA) -> Subject (per semester).
Teachers are linked to subjects (many-to-many); every teacher on the same subject
shares that subject's exams and rubrics.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# Account roles. "chief" and "additional" are NOT account types: the chairman assigns them per paper
# (see Assignment), so the same teacher can be chief for one paper and an additional for another.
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


class Assignment(Base):
    """A teacher's camp role on one paper (subject), set by the chairman.

    chief       heads the paper's valuation: prepares the paper and rubric, rechecks additionals' sheets
    additional  valuates answer sheets; `chief_id` is the chief this additional reports to (None = any chief
                of the paper may recheck their sheets)
    """

    __tablename__ = "assignments"
    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    camp_role: Mapped[str] = mapped_column(String(20))
    chief_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    assigned_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    subject: Mapped[Subject] = relationship()
    user: Mapped["User"] = relationship(foreign_keys=[user_id])
    __table_args__ = (UniqueConstraint("subject_id", "user_id"),)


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
    department: Mapped[Department | None] = relationship()


class Exam(Base):
    """One exam (e.g. 'Internal 1') for a subject. Shared by every teacher on the subject."""

    __tablename__ = "exams"
    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id"))
    title: Mapped[str] = mapped_column(String(160))  # the question paper's name; unique (checked case-insensitively)
    paper_number: Mapped[str | None] = mapped_column(String(40), unique=True, nullable=True)  # unique, e.g. QP-0003
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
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
