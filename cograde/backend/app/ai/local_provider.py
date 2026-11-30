"""Offline baseline engine. No network, no API key.

It exists so the whole workflow runs (and is testable) without an AI service. It is NOT a
substitute for the Claude engine:
  * it cannot read handwriting, so scanned pages are sent to the teacher to transcribe;
  * it judges meaning with TF-IDF over character n-grams plus fuzzy keyword matching. That tolerates
    spelling slips and word-form changes, and catches some paraphrase, but it does not understand
    meaning the way an LLM does.
The UI shows which engine produced every mark.
"""
from __future__ import annotations

import difflib
import re

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .textutil import STOPWORDS, content_stems, round_half, split_marks, split_sentences, strip_markers
from .types import ProviderError, QuestionSpec, RawCriterionGrade, RawGrade, TranscribedAnswer

_Q_START = re.compile(r"^\s*(?:q(?:uestion)?\.?\s*)?(\d{1,2}\s?[a-z]?)\s*[\.\):\-]\s+(\S.*)$", re.I)
_MARKS = [
    re.compile(r"[\[\(]\s*(\d+(?:\.\d+)?)\s*(?:marks?|mks?|m)?\s*[\]\)]\s*$", re.I),
    re.compile(r"[\-–—,:]?\s*(\d+(?:\.\d+)?)\s*(?:marks?|mks?)\s*[\.\)]?\s*$", re.I),
]


def parse_questions(text: str) -> list[QuestionSpec]:
    """Find numbered questions with their marks in the extracted text of a question paper."""
    questions: list[list] = []  # [number, [lines]]
    for line in text.splitlines():
        m = _Q_START.match(line)
        if m:
            questions.append([m.group(1).replace(" ", "").lower(), [m.group(2).strip()]])
        elif questions and line.strip():
            questions[-1][1].append(line.strip())
    out: list[QuestionSpec] = []
    for number, lines in questions:
        body = " ".join(lines)
        marks = 0.0
        for pat in _MARKS:
            mm = pat.search(body)
            if mm:
                marks = float(mm.group(1))
                body = body[: mm.start()].rstrip(" -–—,:")
                break
        out.append(QuestionSpec(number=number, text=body.strip(), max_marks=marks))
    return out


class LocalProvider:
    name = "offline-baseline"
    can_read_handwriting = False

    # -- question paper ------------------------------------------------------------------
    def analyse_paper(self, qp_text: str, qp_images: list[bytes], syllabus_text: str) -> list[QuestionSpec]:
        if not qp_text.strip():
            raise ProviderError(
                "This question paper is a scan with no text layer, and the offline engine cannot read images. "
                "Paste the questions into the text box, or set ANTHROPIC_API_KEY to enable image reading."
            )
        qs = parse_questions(qp_text)
        if not qs:
            raise ProviderError(
                "No numbered questions were found. Questions should start like '1.', 'Q2)' or '3a.' "
                "and end with their marks, e.g. '[5 marks]'. You can also add questions by hand."
            )
        return qs

    # -- rubric --------------------------------------------------------------------------
    def generate_rubric(self, questions, syllabus_text, syllabus_images) -> dict[str, list[dict]]:
        """Pick the syllabus section that matches each question, then turn its key sentences into criteria.

        1. split the syllabus into sections (blank-line separated, heading kept for matching)
        2. choose the section most similar to the question (TF-IDF cosine)
        3. inside it, take the k most relevant sentences (k ~ marks), kept in syllabus order
        """
        sections = []
        for block in re.split(r"\n\s*\n", syllabus_text):
            sents = [x for x in split_sentences(block) if 25 <= len(x) <= 400 and x[-1] in ".!?"]
            if sents:
                sections.append((block.strip(), sents))
        out: dict[str, list[dict]] = {}
        if not sections:
            return {q.number: _generic_criteria(q) for q in questions}
        vec = TfidfVectorizer(stop_words=list(STOPWORDS), ngram_range=(1, 2), sublinear_tf=True)
        all_sents = [x for _, ss in sections for x in ss]
        matrix = vec.fit_transform([b for b, _ in sections] + all_sents + [q.text for q in questions])
        n_sec, n_sent = len(sections), len(all_sents)
        sec_m, sent_m, q_m = matrix[:n_sec], matrix[n_sec:n_sec + n_sent], matrix[n_sec + n_sent:]
        vocab = vec.get_feature_names_out()
        offsets = [0]
        for _, ss in sections:
            offsets.append(offsets[-1] + len(ss))
        for qi, q in enumerate(questions):
            sec_sims = cosine_similarity(q_m[qi], sec_m).ravel()
            best = int(sec_sims.argmax())
            if sec_sims[best] <= 0:
                out[q.number] = _generic_criteria(q)
                continue
            lo, hi = offsets[best], offsets[best + 1]
            sims = cosine_similarity(q_m[qi], sent_m[lo:hi]).ravel()
            k = min(1 if q.max_marks < 2 else max(int(round(q.max_marks)), 2), hi - lo, 6)
            picked = sorted(int(i) for i in sims.argsort()[::-1][:k])  # syllabus order
            shares = split_marks(q.max_marks, len(picked))
            crits = []
            for n, (i, marks) in enumerate(zip(picked, shares), start=1):
                sentence = all_sents[lo + i]
                row = sent_m[lo + i].toarray().ravel()
                words = [vocab[j] for j in row.argsort()[::-1][:8] if row[j] > 0 and " " not in vocab[j]][:5]
                label = " ".join(sentence.split()[:6]).rstrip(",;:.")
                crits.append({"id": f"c{n}", "label": label, "description": sentence, "marks": marks,
                              "concepts": [sentence], "keywords": words})
            out[q.number] = crits
        return out

    def structure_rubric(self, questions, doc_text, doc_images) -> dict[str, list[dict]]:
        raise ProviderError(
            "Free-form rubric files need the Claude engine to be structured. Upload the rubric as the JSON or CSV "
            "template instead, or edit the rubric in the editor."
        )

    # -- reading handwriting -------------------------------------------------------------
    def transcribe(self, pages, questions) -> list[TranscribedAnswer]:
        # Cannot read handwriting. Every question is marked 'not found'; the evaluator turns that into a
        # teacher flag. We never pretend to have read something.
        return [TranscribedAnswer(q.number, False, "", 0.0) for q in questions]

    # -- grading -------------------------------------------------------------------------
    def grade(self, question: QuestionSpec, criteria: list[dict], answer_text: str) -> RawGrade:
        text = strip_markers(answer_text)
        sents = split_sentences(text) or [text]
        windows = list(sents) + [f"{a} {b}" for a, b in zip(sents, sents[1:])]
        answer_stems = set(content_stems(text))
        refs = [" ".join([c.get("description", ""), *c.get("concepts", []), " ".join(c.get("keywords", []))]) for c in criteria]
        vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
        vec.fit(refs + windows)
        ref_m, win_m = vec.transform(refs), vec.transform(windows)
        sims = cosine_similarity(ref_m, win_m)
        graded: list[RawCriterionGrade] = []
        for i, c in enumerate(criteria):
            cmax = float(c["marks"])
            best = int(sims[i].argmax())
            sim = float(sims[i, best])
            kws = [stem for kw in c.get("keywords", []) for stem in content_stems(kw)]
            if kws:
                hit = sum(1 for k in kws if k in answer_stems or difflib.get_close_matches(k, answer_stems, 1, 0.84))
                kw_cov = hit / len(kws)
            else:
                kw_cov = min(1.0, sim / 0.5)
            score = 0.55 * min(1.0, sim / 0.5) + 0.45 * kw_cov
            if score >= 0.6:
                awarded, status = cmax, "full"
            elif score >= 0.3 and cmax >= 1:
                awarded, status = max(round_half(cmax / 2), 0.5), "partial"
            else:
                awarded, status = 0.0, "missing"
            conf = min(0.85, 0.55 + 1.5 * min(abs(score - 0.6), abs(score - 0.3)))
            graded.append(RawCriterionGrade(
                id=c["id"], awarded=awarded, status=status,
                evidence=windows[best][:240] if awarded > 0 else "",
                reasoning=f"Offline baseline: similarity {sim:.2f}, keyword coverage {kw_cov:.0%}.",
                confidence=conf,
            ))
        return RawGrade(criteria=graded, comment="Scored by the offline baseline engine; review recommended.")


def _generic_criteria(q: QuestionSpec) -> list[dict]:
    """No syllabus text to draw on: neutral structure the teacher is expected to edit."""
    names = [("Definition / introduction", "Defines or introduces the topic correctly."),
             ("Core explanation", "Explains the main concepts accurately and completely."),
             ("Example or application", "Gives a relevant example, diagram or application.")]
    k = 1 if q.max_marks < 2 else (2 if q.max_marks < 4 else 3)
    shares = split_marks(q.max_marks, k)
    return [{"id": f"c{i+1}", "label": names[i][0], "description": names[i][1] + f" (edit to match: {q.text[:80]})",
             "marks": shares[i], "concepts": [], "keywords": content_stems(q.text)[:4]} for i in range(k)]
