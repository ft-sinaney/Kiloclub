"""Deterministic guardrails around the AI.

The AI proposes; this module decides what is allowed to stand.
  * decide_flags()   - when must a question go to the teacher instead of being graded?
  * finalize_grade() - clamp, verify and total the AI's per-criterion output. Totals are computed
                       in code, never taken from the model.
"""
from __future__ import annotations

from .. import config
from .textutil import analyse_markers, round_half, strip_markers, tokenize
from .types import RawGrade


def decide_flags(transcript: str, ocr_confidence: float | None, found: bool, page_issues: list[str] | None = None) -> list[str]:
    """Reasons this answer must NOT be auto-graded. Empty list = safe to grade.

    Policy: the system never guesses at handwriting. Any unreadable segment, too many uncertain words,
    low reader confidence, or a missing answer sends the question to the teacher with no AI marks.
    """
    reasons: list[str] = []
    if not found or not transcript.strip():
        reasons.append("No answer was detected for this question. Confirm whether it was left blank.")
        return reasons
    m = analyse_markers(transcript)
    if m["illegible_count"]:
        reasons.append(f"{m['illegible_count']} unreadable segment(s) in the handwriting.")
    if m["uncertain_count"]:
        frac = m["uncertain_count"] / m["token_count"]
        if frac > config.UNCERTAIN_TOKEN_FRACTION or m["uncertain_count"] >= 3:
            reasons.append(
                f"{m['uncertain_count']} word(s) read with low certainty: " + ", ".join(m["uncertain_words"][:6])
            )
    if ocr_confidence is not None and ocr_confidence < config.OCR_CONFIDENCE_THRESHOLD:
        reasons.append(f"Handwriting reading confidence is low ({ocr_confidence:.0%}).")
    if page_issues:
        reasons.append("Scan quality problem: " + "; ".join(sorted(set(page_issues))) + ".")
    return reasons


def _evidence_supported(evidence: str, transcript: str) -> bool:
    ev = [t for t in tokenize(evidence) if len(t) > 2]
    if not ev:
        return False
    have = set(tokenize(transcript))
    return sum(1 for t in ev if t in have) / len(ev) >= 0.6


def finalize_grade(raw: RawGrade, criteria: list[dict], max_marks: float, transcript: str) -> dict:
    """Validate the AI's grade against the rubric. Returns marks, breakdown, confidence and review flags."""
    by_id = {c.id: c for c in raw.criteria}
    clean = strip_markers(transcript)
    breakdown, flags, confidences = [], [], []
    total = 0.0
    for crit in criteria:
        cmax = float(crit["marks"])
        got = by_id.get(crit["id"])
        if got is None:
            breakdown.append({
                "id": crit["id"], "label": crit["label"], "max": cmax, "awarded": 0.0, "status": "missing",
                "evidence": "", "reasoning": "The grader did not assess this criterion.", "confidence": 0.3,
                "evidence_verified": True,
            })
            flags.append(f"Criterion '{crit['label']}' was not assessed.")
            confidences.append(0.3)
            continue
        awarded = min(max(round_half(float(got.awarded)), 0.0), cmax)
        verified = True
        if awarded > 0:
            verified = _evidence_supported(got.evidence, clean)
            if not verified:
                flags.append(f"Marks for '{crit['label']}' cite text that was not found in the answer.")
        conf = min(max(float(got.confidence), 0.0), 1.0)
        if not verified:
            conf = min(conf, 0.4)
        status = "full" if awarded >= cmax else ("partial" if awarded > 0 else "missing")
        total += awarded
        confidences.append(conf)
        breakdown.append({
            "id": crit["id"], "label": crit["label"], "max": cmax, "awarded": awarded, "status": status,
            "evidence": got.evidence.strip(), "reasoning": got.reasoning.strip(), "confidence": round(conf, 2),
            "evidence_verified": verified,
        })
    total = min(total, float(max_marks))
    confidence = round(sum(confidences) / len(confidences), 2) if confidences else 0.0
    if confidence < config.GRADE_REVIEW_THRESHOLD:
        flags.append(f"Grader confidence is low ({confidence:.0%}).")
    return {"marks": total, "breakdown": breakdown, "confidence": confidence, "comment": raw.comment.strip(), "review_reasons": flags}
