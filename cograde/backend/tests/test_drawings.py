"""Drawings: the AI never marks them. A person does, and sees where the drawing is on the scan."""
import cv2
import numpy as np

from app.ai.documents import _png, detect_drawings, render_text_to_png
from app.ai.grading import decide_flags, is_drawing_criterion, split_drawing_criteria
from app.ai.readers import ReadLine, answers_from_reading, insert_drawings, read_pages, Reader
from app.ai.textutil import analyse_markers, has_drawing, hide_drawing_notes, strip_markers
from app.ai.types import QuestionSpec
from tests.conftest import make_exam, read_sample, uid


# ---- wording and markers -------------------------------------------------------------------------------

def test_criteria_about_drawing_are_left_to_the_teacher_but_subject_words_are_not():
    crit = lambda label, desc="": {"id": "c", "label": label, "description": desc, "marks": 1}
    assert is_drawing_criterion(crit("Diagram: process states"))
    assert is_drawing_criterion(crit("State machine", "Draws and labels each transition"))
    assert is_drawing_criterion(crit("Flowchart of the algorithm"))
    assert not is_drawing_criterion(crit("Graph traversal", "Explains breadth-first search on a graph"))
    assert not is_drawing_criterion(crit("Tree structure", "Describes a binary tree"))
    assert is_drawing_criterion({**crit("Graph traversal"), "visual": True})          # the chief's tick wins
    assert not is_drawing_criterion({**crit("Diagram: states"), "visual": False})     # ... in both directions
    text, drawn = split_drawing_criteria([crit("Definition"), crit("Diagram: states")])
    assert [c["label"] for c in text] == ["Definition"] and [c["label"] for c in drawn] == ["Diagram: states"]


def test_a_drawing_note_is_not_text_and_its_description_never_reaches_the_grader():
    t = "A process has states. [diagram: three boxes labelled New, Ready, Running] Then it ends."
    assert has_drawing(t) and analyse_markers(t)["diagram_count"] == 1
    assert "boxes" not in strip_markers(t) and "Ready" not in strip_markers(t)
    assert hide_drawing_notes(t) == "A process has states. [drawing] Then it ends."


def test_an_answer_that_is_only_a_drawing_is_never_graded():
    assert decide_flags("[diagram: boxes and arrows]", 0.9, True)
    assert "drawing" in decide_flags("[diagram]", 1.0, True)[0].lower()
    assert decide_flags("A process is a program in execution. [diagram]", 0.9, True) == []


# ---- finding drawings on a page ------------------------------------------------------------------------

def _text_page(rows=4):
    lines = ["Q1. An operating system manages the hardware and", "gives programs a way to use memory and files safely.",
             "It also schedules the processes on the cpu fairly", "Q2. A deadlock is when two processes wait forever."] * rows
    return render_text_to_png(lines, 1100)


def _with_diagram(png: bytes) -> tuple[bytes, int]:
    img = cv2.imdecode(np.frombuffer(png, np.uint8), 1)
    top = img.shape[0]
    img = cv2.copyMakeBorder(img, 0, 400, 0, 0, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    y = top + 30
    ink = (20, 20, 20)
    for x, name in zip((60, 400, 740), ("New", "Ready", "Run")):
        cv2.rectangle(img, (x, y + 40), (x + 200, y + 120), ink, 3)
        cv2.putText(img, name, (x + 40, y + 95), cv2.FONT_HERSHEY_SIMPLEX, 1, ink, 2)
    for x in (260, 600):
        cv2.arrowedLine(img, (x, y + 80), (x + 140, y + 80), ink, 3, tipLength=0.2)
    cv2.arrowedLine(img, (840, y + 120), (840, y + 300), ink, 3)
    cv2.line(img, (840, y + 300), (160, y + 300), ink, 3)
    cv2.arrowedLine(img, (160, y + 300), (160, y + 125), ink, 3)
    return _png(img), top


def test_a_page_of_writing_has_no_drawing_and_a_diagram_is_found():
    assert detect_drawings(_text_page())[0] == []
    page, top = _with_diagram(_text_page())
    boxes, (w, h) = detect_drawings(page)
    assert len(boxes) == 1 and (w, h) == (1100, top + 400)
    x0, y0, x1, y1 = boxes[0]
    assert y0 >= top and x1 - x0 > 600                      # around the drawing, not the writing above it


def test_notebook_rules_and_margin_lines_are_not_a_drawing():
    img = cv2.imdecode(np.frombuffer(_text_page(), np.uint8), 1)
    h, w = img.shape[:2]
    for y in range(40, h, 46):
        cv2.line(img, (0, y), (w, y), (170, 170, 170), 1)
    cv2.line(img, (20, 0), (20, h), (150, 150, 200), 2)
    assert detect_drawings(_png(img))[0] == []


# ---- what a free reader does with it -------------------------------------------------------------------

def test_lines_inside_a_drawing_are_replaced_by_one_note_in_the_right_place():
    lines = [ReadLine("Q1. States are new ready running", 0.9, box=(10, 10, 600, 50)),
             ReadLine("Rea dy Rnn1ng", 0.3, box=(100, 200, 300, 240)),        # labels the reader mangled, inside the drawing
             ReadLine("Q2. A deadlock is", 0.9, box=(10, 500, 600, 540))]
    out = insert_drawings(lines, [(50, 150, 700, 450)])
    assert [l.text for l in out] == ["Q1. States are new ready running", "[diagram]", "Q2. A deadlock is"]
    assert insert_drawings(lines, []) == lines
    unplaced = [ReadLine("no position known", 0.9)]
    assert insert_drawings(unplaced, [(0, 0, 9, 9)]) == unplaced                  # the AI reader supplies its own note


def test_the_drawing_note_ends_up_inside_the_right_answer():
    lines = [ReadLine("Q1. States are new ready running", 0.9, box=(10, 10, 600, 50)), ReadLine("[diagram]", 1.0, box=(50, 150, 700, 450)),
             ReadLine("Q2. A deadlock is when processes wait", 0.9, box=(10, 500, 600, 540))]
    from app.ai.readers import Reading
    got = answers_from_reading(Reading(lines, ""), [QuestionSpec("1", "q", 5), QuestionSpec("2", "q", 5)])
    assert has_drawing(got["1"].text) and not has_drawing(got["2"].text)


def test_read_pages_uses_the_drawing_regions_it_is_given():
    class Fake(Reader):
        def read_page(self, png):
            return [ReadLine("Q1. text", 0.9, box=(0, 0, 100, 20)), ReadLine("junk", 0.2, box=(60, 100, 160, 130))]
    reading = read_pages(Fake(), [b"x"], [[(40, 80, 400, 300)]])
    assert [l.text for l in reading.lines] == ["Q1. text", "[diagram]"]


# ---- the whole flow ------------------------------------------------------------------------------------

def _rubric(client, auth, exam, extra):
    qs = []
    for q in exam["questions"]:
        crits = [{"label": "Explanation", "description": "Explains the idea in words", "marks": q["max_marks"]}]
        if q["number"] in extra:
            crits = extra[q["number"]](q["max_marks"])
        qs.append({"number": q["number"], "criteria": crits})
    r = client.put(f"/api/exams/{exam['id']}/rubric", json={"questions": qs}, headers=auth("rajan"))
    assert r.status_code == 200, r.text
    assert client.post(f"/api/exams/{exam['id']}/rubric/approve", headers=auth("rajan")).status_code == 200


def test_drawing_marks_are_left_to_the_teacher_and_the_written_part_is_still_marked(client, auth, os_subject_id):
    exam = make_exam(client, auth, os_subject_id)
    _rubric(client, auth, exam, {
        "2": lambda m: [{"label": "Process states", "description": "Names the states ready running waiting", "marks": m - 2,
                         "keywords": ["ready", "running", "waiting"]},
                        {"label": "Diagram: state transitions", "description": "Draws and labels the state diagram", "marks": 2}],
        "3": lambda m: [{"label": "Diagram: deadlock graph", "description": "Draws a resource allocation graph", "marks": m}],
    })
    h = auth("anupama")
    text = ("1. An operating system manages hardware and gives programs memory files and devices.\n"
            "2. A process is a program in execution. It moves between ready, running and waiting states. [diagram: boxes and arrows]\n"
            "3. [diagram: two circles joined by arrows]\n"
            "4. Paging uses fixed size pages and segmentation uses variable size segments.")
    r = client.post(f"/api/exams/{exam['id']}/sheets", data={"roll_no": "D1", "typed_text": text}, headers=h)
    assert r.status_code == 201, r.text
    answers = {a["question_number"]: a for a in client.get(f"/api/sheets/{r.json()['id']}", headers=h).json()["answers"]}

    q2 = answers["2"]                                        # written part marked, drawing left to the teacher
    assert q2["status"] == "ai_scored" and q2["ai_marks"] is not None and q2["ai_marks"] <= 3
    rows = {b["label"]: b for b in q2["ai_breakdown"]}
    assert rows["Diagram: state transitions"]["status"] == "teacher" and rows["Diagram: state transitions"]["awarded"] == 0
    assert rows["Process states"]["status"] != "teacher"
    assert any("written part only" in f and "2" in f for f in q2["flag_reasons"])   # so it can never be bulk-accepted
    assert q2["ai_marks"] == sum(b["awarded"] for b in q2["ai_breakdown"])

    q3 = answers["3"]                                        # the whole question is a drawing: no AI marks at all
    assert q3["status"] == "flagged" and q3["ai_marks"] is None
    assert "drawing" in q3["flag_reasons"][0] and q3["ai_breakdown"][0]["status"] == "teacher"

    assert answers["1"]["status"] == "ai_scored" and answers["4"]["status"] == "ai_scored"
    accepted = client.post(f"/api/sheets/{r.json()['id']}/accept-ai", headers=h).json()["answers"]
    assert {a["question_number"]: a["status"] for a in accepted}["2"] != "verified"   # drawing questions are not bulk-accepted


def test_a_drawing_where_the_rubric_did_not_ask_for_one_is_pointed_out(client, auth, os_subject_id):
    exam = make_exam(client, auth, os_subject_id)
    _rubric(client, auth, exam, {})
    h = auth("anupama")
    text = "1. An operating system manages hardware. [diagram: a box] It gives programs memory.\n2. x\n3. y\n4. z"
    r = client.post(f"/api/exams/{exam['id']}/sheets", data={"roll_no": "D2", "typed_text": text}, headers=h)
    a1 = client.get(f"/api/sheets/{r.json()['id']}", headers=h).json()["answers"][0]
    assert a1["ai_marks"] is not None and any("includes a drawing" in f for f in a1["flag_reasons"])


def test_the_chief_can_tick_a_criterion_as_a_drawing_and_the_tick_survives(client, auth, os_subject_id):
    exam = make_exam(client, auth, os_subject_id)
    qs = [{"number": q["number"], "criteria": [{"label": "Graph of waiting", "description": "plain words", "marks": q["max_marks"], "visual": True}]}
          for q in exam["questions"]]
    r = client.put(f"/api/exams/{exam['id']}/rubric", json={"questions": qs}, headers=auth("rajan"))
    assert r.status_code == 200 and r.json()["questions"][0]["rubric"][0]["visual"] is True
