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
    out["drawing"] = _drawing_demo()
    return out


def _drawing_demo() -> str:
    """A generated page: writing, then a state diagram. The real detector, the real line merge and the real criterion split."""
    import cv2
    import numpy as np

    from app.ai.documents import _png, detect_drawings, render_text_to_png
    from app.ai.grading import split_drawing_criteria
    from app.ai.readers import ReadLine, insert_drawings

    page = cv2.imdecode(np.frombuffer(render_text_to_png(["2. A process is a program in execution."] * 4), np.uint8), 1)
    top = page.shape[0]
    page = cv2.copyMakeBorder(page, 0, 400, 0, 0, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    y, ink = top + 30, (20, 20, 20)
    for x in (60, 400, 740):
        cv2.rectangle(page, (x, y + 40), (x + 200, y + 120), ink, 3)
    for x in (260, 600):
        cv2.arrowedLine(page, (x, y + 80), (x + 140, y + 80), ink, 3, tipLength=0.2)
    cv2.arrowedLine(page, (840, y + 120), (840, y + 300), ink, 3)
    cv2.line(page, (840, y + 300), (160, y + 300), ink, 3)
    cv2.arrowedLine(page, (160, y + 300), (160, y + 125), ink, 3)
    boxes, (w, h) = detect_drawings(_png(page))
    lines = [ReadLine("2. A process is a program in execution.", 0.93, box=(30, 10, 700, 50)),
             ReadLine("Rea dy Rnn1ng Nw", 0.31, box=(90, top + 90, 700, top + 150)),      # what a reader makes of the labels
             ReadLine("3. Deadlock is when", 0.9, box=(30, h - 40, 600, h - 5))]
    merged = insert_drawings(lines, boxes)
    crits = [{"id": "c1", "label": "Process states", "description": "Names the states", "marks": 3},
             {"id": "c2", "label": "Diagram: state transitions", "description": "Draws and labels the state diagram", "marks": 2}]
    ai, person = split_drawing_criteria(crits)
    rows = [f"page {w} x {h} px; detect_drawings -> {len(boxes)} region(s): {boxes}", "", "reader output, before and after insert_drawings:"]
    rows += [f"   {l.text!r:<44} conf {l.conf:.2f}" for l in lines]
    rows += ["   ->"] + [f"   {l.text!r:<44} conf {l.conf:.2f}" for l in merged]
    rows += ["", "split_drawing_criteria for Q2 (5 marks):", f"   AI may mark : {[c['label'] for c in ai]}", f"   a person    : {[c['label'] for c in person]}"]
    return "\n".join(rows)


if __name__ == "__main__":
    for k, v in run().items():
        print(f"=== {k}\n{v}\n")
