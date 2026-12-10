"""Runs the real CoGrade functions on the sample files and returns what they print, for the document's worked example."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "backend" / "samples"


def run() -> dict[str, str]:
    os.environ.setdefault("COGRADE_DATA_DIR", tempfile.mkdtemp(prefix="cograde-doc-"))
    sys.path.insert(0, str(ROOT / "backend"))
    from app.ai.grading import decide_flags, finalize_grade
    from app.ai.local_provider import LocalProvider, parse_questions
    from app.ai.textutil import split_answers_by_question

    qp = (SAMPLES / "question_paper.txt").read_text()
    syl = (SAMPLES / "syllabus.txt").read_text()
    good = (SAMPLES / "answers_ria_good.txt").read_text()
    weak = (SAMPLES / "answers_arun_weak.txt").read_text()
    out: dict[str, str] = {}

    qs = parse_questions(qp)
    out["parse"] = "\n".join(f"Q{q.number:<3} max={q.max_marks:<4g} {q.text}" for q in qs)

    lp = LocalProvider()
    rub = lp.generate_rubric(qs, syl, [])
    lines = []
    for c in rub[qs[0].number]:
        lines.append(f"{c['id']}  {c['marks']:>3g} marks  label={c['label']!r}")
        lines.append(f"      keywords={c['keywords']}")
    out["rubric_q1"] = "\n".join(lines)

    nums = [q.number for q in qs]
    spans_good, spans_weak = split_answers_by_question(good, nums), split_answers_by_question(weak, nums)
    out["split"] = "\n".join(f"Q{n}: {len(spans_good[n].split()):>3} words (Ria)   {len(spans_weak[n].split()):>3} words (Arun)" for n in nums)

    q1 = qs[0]
    rows = []
    for who, txt in (("Ria (full answer)", spans_good[q1.number]), ("Arun (thin answer)", spans_weak[q1.number])):
        raw = lp.grade(q1, rub[q1.number], txt)
        res = finalize_grade(raw, rub[q1.number], q1.max_marks, txt)
        rows.append(f"{who}: AI suggests {res['marks']:g} / {q1.max_marks:g}   confidence {res['confidence']:.2f}")
        for b in res["breakdown"]:
            rows.append(f"   {b['id']}  {b['awarded']:>3g}/{b['max']:<3g} {b['status']:<8} verified={b['evidence_verified']!s:<5} {b['reasoning']}")
        if res["review_reasons"]:
            rows.append("   review: " + " | ".join(res["review_reasons"]))
    out["grade_q1"] = "\n".join(rows)

    q3 = qs[2]
    t = spans_weak[q3.number]
    flags = decide_flags(t, 0.9, True)
    out["flag_q3"] = f"Transcript of Arun's Q3:\n  {t}\n\ndecide_flags(...) ->\n" + "\n".join(f"  - {f}" for f in flags)
    return out


if __name__ == "__main__":
    for k, v in run().items():
        print(f"=== {k}\n{v}\n")
