from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


class ProviderError(Exception):
    """The AI engine could not do the job. The message is safe to show to a teacher."""


@dataclass
class QuestionSpec:
    number: str
    text: str
    max_marks: float


@dataclass
class TranscribedAnswer:
    question_number: str
    found: bool
    text: str  # may contain [?word?] (unsure) and [illegible] markers
    confidence: float  # 0..1, reader's own estimate of how reliably the text was read


@dataclass
class RawCriterionGrade:
    id: str
    awarded: float
    status: str  # full | partial | missing
    evidence: str
    reasoning: str
    confidence: float


@dataclass
class RawGrade:
    criteria: list[RawCriterionGrade] = field(default_factory=list)
    comment: str = ""


class Provider(Protocol):
    name: str
    can_read_handwriting: bool

    def analyse_paper(self, qp_text: str, qp_images: list[bytes], syllabus_text: str) -> list[QuestionSpec]: ...

    def generate_rubric(
        self, questions: list[QuestionSpec], syllabus_text: str, syllabus_images: list[bytes]
    ) -> dict[str, list[dict]]: ...

    def structure_rubric(
        self, questions: list[QuestionSpec], doc_text: str, doc_images: list[bytes]
    ) -> dict[str, list[dict]]: ...

    def transcribe(self, pages: list[bytes], questions: list[QuestionSpec]) -> list[TranscribedAnswer]: ...

    def grade(self, question: QuestionSpec, criteria: list[dict], answer_text: str) -> RawGrade: ...
