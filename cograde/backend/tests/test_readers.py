"""Free handwriting readers: Tesseract (run for real here), TrOCR (its parts, with a fake model), the metrics, and how a
reader's output becomes marked answers without ever guessing."""
import shutil

import cv2
import numpy as np
import pytest

from app import ai
from app.ai import readers
from app.ai.metrics import cer, edit_distance, wer
from app.ai.readers import ReadLine, Reading, TrocrReader, answers_from_reading, render_line, segment_lines
from app.ai.textutil import split_answer_spans
from app.ai.types import QuestionSpec
from tests.conftest import approved_exam, read_sample

needs_tesseract = pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract is not installed")
QS = [QuestionSpec(str(i), f"q{i}", 5) for i in range(1, 5)]


def png(img) -> bytes:
    return cv2.imencode(".png", img)[1].tobytes()


def text_page(lines, font=cv2.FONT_HERSHEY_SIMPLEX, scale=1.0, rules=False, width=1500):
    img = np.full((70 * (len(lines) + 1), width, 3), 255, np.uint8)
    for i, line in enumerate(lines):
        cv2.putText(img, line, (40, 70 * (i + 1)), font, scale, (25, 25, 25), 2, cv2.LINE_AA)
        if rules:
            cv2.line(img, (0, 70 * (i + 1) + 14), (width, 70 * (i + 1) + 14), (170, 170, 220), 2)
    return img


ANSWERS = ["Q1. An operating system manages hardware and software resources for programs.",
           "Q2. A process is a program in execution with its own registers and stack.",
           "Q3. Deadlock needs mutual exclusion and hold and wait and circular wait.",
           "Q4. Paging uses fixed size pages while segmentation uses variable sized parts."]


# ---- metrics -------------------------------------------------------------------------------

def test_edit_distance_wer_cer():
    assert edit_distance(list("kitten"), list("sitting")) == 3
    assert wer("the cat sat", "the cat sat down") == pytest.approx(1 / 3)
    assert wer("The Cat, sat!", "the cat sat") == 0                       # case and punctuation ignored
    assert wer("", "") == 0 and wer("", "x") == 1
    assert wer("a b c d", "a x c") == pytest.approx(0.5)                   # one substitution + one deletion
    assert cer("hello world", "helo world") == pytest.approx(1 / 10)
    assert wer("deadlock is bad", "[?deadlock?] is [illegible] bad") == pytest.approx(0)   # markers do not count as errors


# ---- turning reader output into answers ------------------------------------------------------

def line(text, conf, words=None):
    return ReadLine(text, conf, words or [])


def test_markers_and_heading_exemption():
    assert render_line(line("Q1. clear text here", 0.9)) == "Q1. clear text here"
    assert render_line(line("Q1. fuzzy writing", 0.5)) == "Q1. [?fuzzy writing?]"       # whole line unsure, number kept
    assert render_line(line("Q1. xx", 0.1)) == "Q1. [illegible]"
    w = [("Q2.", 0.2), ("good", 0.9), ("maybe", 0.5), ("zzz", 0.1)]
    assert render_line(line("Q2. good maybe zzz", 0.4, w)) == "Q2. good [?maybe?] [illegible]"   # question number never hidden


def test_clean_reading_is_split_by_question_and_trusted():
    reading = Reading([line(t, 0.93) for t in ANSWERS], "\n".join(ANSWERS))
    got = answers_from_reading(reading, QS)
    assert all(a.found and a.confidence > 0.85 for a in got.values())
    assert got["3"].text.startswith("Deadlock needs") and "Q4" not in got["3"].text


def test_unreadable_or_unsure_answers_are_flagged_by_the_same_safety_rules():
    from app.ai.grading import decide_flags

    lines = [line(ANSWERS[0], 0.93), line("Q2. A prcss is a prgrm in xctn wth rgstrs", 0.45),
             line("Q3. Deadlock needs two things", 0.9, [("Q3.", .9), ("Deadlock", .9), ("needs", .1), ("two", .1), ("things", .9)])]
    got = answers_from_reading(Reading(lines, ""), QS)
    assert decide_flags(got["1"].text, got["1"].confidence, got["1"].found) == []
    assert decide_flags(got["2"].text, got["2"].confidence, got["2"].found)           # low confidence and non-words
    assert any("unreadable" in r for r in decide_flags(got["3"].text, got["3"].confidence, got["3"].found))
    assert not got["4"].found and decide_flags("", 0.0, False)                         # never found -> teacher


def test_confident_nonsense_is_still_caught_by_the_word_check():
    """OCR can be confidently wrong. Text full of non-words must lose trust even at 95% reported confidence."""
    junk = "Q1. xqzv kjhw plmn rtsq bcdf ghjk wxyz lmnp qrst vwxz"
    got = answers_from_reading(Reading([line(junk, 0.95)], ""), QS)["1"]
    assert got.confidence < 0.4
    from app.ai.grading import decide_flags
    assert decide_flags(got.text, got.confidence, got.found)


def test_no_question_numbers_means_nothing_is_guessed():
    reading = Reading([line("An operating system manages hardware.", 0.95), line("A process is a program.", 0.95)], "x")
    assert not any(a.found for a in answers_from_reading(reading, QS).values())
    assert not readers.has_question_numbers(reading, QS)


def test_spans_for_a_numbered_list_inside_an_answer():
    lines = ["Q1. steps:", "1. open", "2. close", "Q2. next"]
    spans = {n: (s, e) for n, s, e, _ in split_answer_spans(lines, ["1", "2"])}
    assert spans == {"1": (0, 3), "2": (3, 4)}


# ---- line segmentation (the first half of TrOCR) -----------------------------------------------

def test_segmentation_finds_each_line_even_on_ruled_paper():
    for rules in (False, True):
        boxes = segment_lines(png(text_page(ANSWERS[:3], rules=rules)))
        assert len(boxes) == 3, rules
        assert all(b[1] > b[0] and b[3] > b[2] for b in boxes) and [b[0] for b in boxes] == sorted(b[0] for b in boxes)


def test_segmentation_of_a_blank_page_is_empty():
    assert segment_lines(png(np.full((600, 800, 3), 255, np.uint8))) == []
    assert segment_lines(b"not an image") == []


# ---- TrOCR with a fake model (the real model cannot be downloaded here) ---------------------------

class FakeProcessor:
    def __call__(self, images, return_tensors):
        assert return_tensors == "pt" and all(i.ndim == 3 and i.shape[2] == 3 for i in images)   # one RGB array per line
        self.n = len(images)
        return type("P", (), {"pixel_values": np.zeros((len(images), 3, 4, 4))})()

    def batch_decode(self, seqs, skip_special_tokens):
        return [f"line {i}" for i in range(len(seqs))]


class FakeModel:
    def generate(self, pixels, **kw):
        assert kw["output_scores"] and kw["return_dict_in_generate"]
        n = len(pixels)
        return type("G", (), {"sequences": np.zeros((n, 5)), "scores": None})()

    def compute_transition_scores(self, seqs, scores, normalize_logits):
        return np.log(np.array([[0.9, 0.9, 0.9]] * (len(seqs) - 1) + [[0.2, 0.1, 0.3]]))   # last line: unsure


def test_trocr_adapter_reads_lines_with_confidence(monkeypatch):
    r = TrocrReader(batch_size=2)
    monkeypatch.setattr(TrocrReader, "available", lambda self: (True, ""))
    monkeypatch.setattr(TrocrReader, "_load", lambda self: (FakeProcessor(), FakeModel()))
    out = r.read_page(png(text_page(ANSWERS[:3])))
    assert [l.text for l in out] == ["line 0", "line 1", "line 0"]                    # 3 lines in batches of 2
    assert out[0].conf == pytest.approx(0.9) and out[2].conf == pytest.approx(np.exp(np.mean(np.log([0.2, 0.1, 0.3]))))
    assert out[2].conf < readers.UNCERTAIN_BELOW                                       # an unsure line is marked, not trusted


def test_trocr_confidence_failure_means_unsure_not_certain(monkeypatch):
    class NoScores(FakeModel):
        def compute_transition_scores(self, *a, **k):
            raise RuntimeError("no scores")

    r = TrocrReader()
    monkeypatch.setattr(TrocrReader, "available", lambda self: (True, ""))
    monkeypatch.setattr(TrocrReader, "_load", lambda self: (FakeProcessor(), NoScores()))
    assert all(l.conf == 0.5 for l in r.read_page(png(text_page(ANSWERS[:2]))))


def test_trocr_not_installed_gives_a_clear_install_message(monkeypatch):
    monkeypatch.setattr(readers, "find_spec", lambda name: None)
    ok, hint = TrocrReader().available()
    assert not ok and "pip install torch transformers" in hint
    with pytest.raises(readers.ReaderError, match="not installed"):
        TrocrReader().read_page(png(text_page(ANSWERS[:1])))


# ---- Tesseract, for real ---------------------------------------------------------------------

@needs_tesseract
def test_tesseract_reads_a_printed_page_with_word_confidence():
    lines = readers.TesseractReader().read_page(png(text_page(ANSWERS)))
    text = " ".join(l.text for l in lines).lower()
    assert "operating system" in text and "deadlock" in text and "segmentation" in text
    assert all(0 <= l.conf <= 1 for l in lines) and np.mean([l.conf for l in lines]) > 0.8
    assert all(l.words for l in lines)
    got = answers_from_reading(Reading(lines, ""), QS)
    assert all(a.found for a in got.values()) and got["2"].text.lower().startswith("a process")


@needs_tesseract
def test_tesseract_on_a_blank_page_finds_nothing_and_does_not_crash():
    assert readers.TesseractReader().read_page(png(np.full((600, 800, 3), 255, np.uint8))) == []


# ---- the whole app with a free reader ----------------------------------------------------------

def set_reader(client, auth, choice):
    return client.put("/api/ai/reader", json={"reader": choice}, headers=auth("admin"))


def upload_scan(client, auth, exam_id, roll, img, who="anupama"):
    r = client.post(f"/api/exams/{exam_id}/sheets", data={"roll_no": roll}, files=[("files", ("p1.png", png(img), "image/png"))], headers=auth(who))
    assert r.status_code == 201, r.text
    return client.get(f"/api/sheets/{r.json()['id']}", headers=auth(who)).json()


def test_reader_choice_is_admin_only_and_must_be_installed(client, auth):
    assert [o["id"] for o in client.get("/api/ai/settings", headers=auth("anupama")).json()["reader"]["options"]] == ["ai", "tesseract", "trocr"]
    for who in ("chairman", "rajan", "anupama"):
        assert set_reader(client, auth, "ai").status_code == 200
        assert client.put("/api/ai/reader", json={"reader": "ai"}, headers=auth(who)).status_code == 403, who
    assert set_reader(client, auth, "nonsense").status_code == 422
    options = {o["id"]: o for o in client.get("/api/ai/settings", headers=auth("admin")).json()["reader"]["options"]}
    if not options["trocr"]["available"]:                                              # torch/transformers are not installed here
        r = set_reader(client, auth, "trocr")
        assert r.status_code == 422 and "pip install" in r.json()["detail"]
    assert client.get("/api/ai/settings", headers=auth("anupama")).json()["reader"]["current"] == "ai"


@needs_tesseract
def test_full_flow_with_the_free_reader_costs_nothing_and_matches_answers_to_questions(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    assert set_reader(client, auth, "tesseract").json()["reader"]["current"] == "tesseract"
    try:
        sheet = upload_scan(client, auth, exam["id"], "FREE-1", text_page(ANSWERS))
        assert sheet["status"] == "evaluated" and "reads with tesseract" in sheet["engine"]
        assert sheet["usage"] is None                                                  # free reader + offline grader: no AI spend
        assert "operating system" in sheet["ocr_text"].lower()
        a = {x["question_number"]: x for x in sheet["answers"]}
        assert all(x["source"] == "handwriting" and x["attempted"] for x in a.values())
        assert a["1"]["status"] == "ai_scored" and a["1"]["ai_marks"] is not None       # read, matched to Q1, and marked
        assert a["2"]["transcript"].lower().startswith("a process")
        # the teacher sees the same reading the grader used
        assert client.get(f"/api/sheets/{sheet['id']}", headers=auth("rajan")).json()["ocr_text"] == sheet["ocr_text"]
    finally:
        set_reader(client, auth, "ai")


@needs_tesseract
def test_free_reader_sends_garbled_pages_to_the_teacher_instead_of_guessing(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    set_reader(client, auth, "tesseract")
    try:
        junk = ["Q1. xqzv kjhw plmn rtsq bcdf ghjk wxyz lmnp qrst", "Q2. vwxz bcdfg hjklm npqrs tvwxz bcdfg hjklm",
                "Q3. qqqqq wwwww rrrrr ttttt yyyyy ppppp sssss", "Q4. zxcvb nmlkj hgfds qwrty plkjh gfdsa mnbvc"]
        sheet = upload_scan(client, auth, exam["id"], "JUNK-1", text_page(junk))
        assert all(x["status"] == "flagged" and x["ai_marks"] is None and x["flag_reasons"] for x in sheet["answers"])
    finally:
        set_reader(client, auth, "ai")


@needs_tesseract
def test_text_without_question_numbers_explains_why(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    set_reader(client, auth, "tesseract")
    try:
        sheet = upload_scan(client, auth, exam["id"], "NONUM-1", text_page(["An operating system manages hardware and software.", "A process is a program in execution."]))
        assert all(x["status"] == "flagged" and "no question numbers" in x["flag_reasons"][0] for x in sheet["answers"])
        assert "operating system" in sheet["ocr_text"].lower()                        # the teacher can still read what was found
    finally:
        set_reader(client, auth, "ai")


def test_a_reader_that_stops_working_gives_a_clear_error_not_a_crash(client, auth, os_subject_id, monkeypatch):
    exam = approved_exam(client, auth, os_subject_id)
    monkeypatch.setattr(readers.TesseractReader, "available", lambda self: (True, ""))
    set_reader(client, auth, "tesseract")
    try:
        def boom(self, png_bytes):
            raise readers.ReaderError("Tesseract failed on this page: simulated")
        monkeypatch.setattr(readers.TesseractReader, "read_page", boom)
        sheet = upload_scan(client, auth, exam["id"], "BOOM-1", text_page(ANSWERS))
        assert sheet["status"] == "error" and "simulated" in sheet["error"]
    finally:
        set_reader(client, auth, "ai")


def test_ai_reader_remains_the_default_and_typed_sheets_never_use_a_reader(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    assert client.get("/api/system", headers=auth("anupama")).json()["reader"] == "ai"
    r = client.post(f"/api/exams/{exam['id']}/sheets", data={"roll_no": "TYP-1", "typed_text": read_sample("answers_ria_good.txt")}, headers=auth("anupama"))
    assert "reads with" not in client.get(f"/api/sheets/{r.json()['id']}", headers=auth("anupama")).json()["engine"]


# ---- the comparison script ---------------------------------------------------------------------

def test_bench_reports_errors_for_every_reader_and_skips_unusable_ones(tmp_path, capsys):
    from app import bench
    (tmp_path / "p1.png").write_bytes(png(text_page(["An operating system manages hardware."], width=1500)))
    (tmp_path / "p1.txt").write_text("An operating system manages hardware.")
    (tmp_path / "p2.png").write_bytes(png(text_page(["A process is a program."], width=1500)))
    (tmp_path / "p2.txt").write_text("A process is a completely different sentence.")      # a deliberately wrong "truth"
    (tmp_path / "orphan.png").write_bytes(png(text_page(["no truth file"])))                # ignored: nothing to compare with
    out = tmp_path / "report.md"
    code = bench.main(["--pages", str(tmp_path), "--readers", "tesseract,trocr,bogus", "--out", str(out)])
    text = capsys.readouterr()
    assert code == 0 and out.exists()
    assert "tesseract" in text.out and "p1.png" in text.out and "orphan" not in text.out
    assert "Skipping bogus" in text.err and "Skipping trocr" in text.err                   # reported, not fatal
    row = next(l for l in text.out.splitlines() if l.startswith("| p1.png"))
    assert row.split("|")[2].strip() == "0%"                                                # read perfectly
    assert next(l for l in text.out.splitlines() if l.startswith("| p2.png")).split("|")[2].strip() != "0%"   # wrong truth shows as errors


def test_bench_demo_and_helpful_errors(tmp_path, capsys):
    from app import bench
    assert bench.main(["--demo", "--readers", "tesseract"]) == 0
    assert "Reader comparison (3 pages)" in capsys.readouterr().out
    assert bench.main(["--pages", str(tmp_path)]) == 2 and "No page + .txt pairs" in capsys.readouterr().out
    assert bench.main(["--pages", str(tmp_path / "missing")]) == 2
    assert bench.main([]) == 2


def test_bench_can_measure_an_ai_reader_and_its_cost(tmp_path, capsys, monkeypatch):
    from app import bench
    (tmp_path / "a.png").write_bytes(png(text_page(["hello world"])))
    (tmp_path / "a.txt").write_text("hello world")

    class FakeAi:
        name, model, price, can_read_handwriting = "fake-ai", "m", (1.0, 2.0), True

        def read_text(self, png_bytes):
            usage.record(1000, 100)
            return "hello [?word?]", 0.9

    from app.ai import usage
    monkeypatch.setattr(ai, "get_provider", lambda: FakeAi())
    assert bench.main(["--pages", str(tmp_path), "--readers", "ai"]) == 0
    out = capsys.readouterr().out
    assert "ai fake-ai" in out and "1100" in out and "$0.0012" in out
