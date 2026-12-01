"""End-to-end: chairman creates the exam -> chief uploads paper + builds/approves rubric -> additional valuates
-> chief rechecks -> chairman reads results."""
from tests.conftest import approved_exam, make_exam, new_teacher, read_sample, uid


def _upload(client, headers, exam_id, roll, text, name=""):
    r = client.post(f"/api/exams/{exam_id}/sheets", data={"roll_no": roll, "student_name": name, "typed_text": text}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _finish(client, h, sheet_id):
    """Additional accepts every clean AI mark and fixes any flagged question by hand, so the sheet is finalized."""
    client.post(f"/api/sheets/{sheet_id}/accept-ai", headers=h)
    for a in client.get(f"/api/sheets/{sheet_id}", headers=h).json()["answers"]:
        if a["status"] != "verified":
            r = client.patch(f"/api/answers/{a['id']}", json={"final_marks": 1, "verify": True}, headers=h)
            assert r.status_code == 200, r.text
    s = client.get(f"/api/sheets/{sheet_id}", headers=h).json()
    assert s["state"] == "finalized", s["state"]
    return s


def test_questions_parsed_with_marks_when_the_chief_uploads_the_paper(client, auth, os_subject_id):
    exam = make_exam(client, auth, os_subject_id)
    assert exam["warning"] is None
    assert [(q["number"], q["max_marks"]) for q in exam["questions"]] == [("1", 5), ("2", 5), ("3", 6), ("4", 4)]
    assert exam["total_marks"] == 20 and exam["has_question_paper"] and exam["has_syllabus"]


def test_new_exam_is_an_empty_shell_until_the_chief_uploads(client, auth, os_subject_id):
    body = {"subject_id": os_subject_id, "title": "Shell paper", "chief_id": uid(client, auth, "rajan"), "start_date": "2026-12-01", "end_date": "2026-12-05"}
    r = client.post("/api/exams", json=body, headers=auth("chairman")).json()
    assert r["questions"] == [] and not r["has_question_paper"]
    # rubric can't be built from nothing
    assert client.post(f"/api/exams/{r['id']}/rubric/generate", headers=auth("rajan")).status_code == 409


def test_rubric_generated_from_syllabus_sums_to_marks(client, auth, os_subject_id):
    exam = make_exam(client, auth, os_subject_id)
    r = client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=auth("rajan")).json()
    assert r["status"] == "rubric_draft" and r["rubric_source"] == "ai"
    for q in r["questions"]:
        assert q["rubric"] and q["rubric_total"] == q["max_marks"], f"Q{q['number']}"
    assert r["rubric_problems"] == []


def test_rubric_without_syllabus_falls_back_to_editable_criteria(client, auth, os_subject_id):
    exam = make_exam(client, auth, os_subject_id, syllabus=False)
    r = client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=auth("rajan")).json()
    assert all(q["rubric_total"] == q["max_marks"] for q in r["questions"])


def test_nothing_is_marked_before_rubric_approval(client, auth, os_subject_id):
    exam = make_exam(client, auth, os_subject_id)
    h, chief = auth("anupama"), auth("rajan")
    body = {"roll_no": "G1", "typed_text": "Q1. something"}
    r = client.post(f"/api/exams/{exam['id']}/sheets", data=body, headers=h)
    assert r.status_code == 409 and "approved" in r.json()["detail"]
    client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=chief)
    assert client.post(f"/api/exams/{exam['id']}/sheets", data=body, headers=h).status_code == 409  # still a draft
    assert client.post(f"/api/exams/{exam['id']}/rubric/approve", headers=chief).status_code == 200
    assert client.post(f"/api/exams/{exam['id']}/sheets", data=body, headers=h).status_code == 201


def test_cannot_approve_a_rubric_whose_marks_do_not_add_up(client, auth, os_subject_id):
    exam = make_exam(client, auth, os_subject_id)
    h = auth("rajan")
    body = {"questions": [{"number": q["number"], "criteria": [{"label": "All", "description": "x", "marks": q["max_marks"] - 1}]} for q in exam["questions"]]}
    r = client.put(f"/api/exams/{exam['id']}/rubric", json=body, headers=h)
    assert r.status_code == 200 and r.json()["rubric_problems"]
    r = client.post(f"/api/exams/{exam['id']}/rubric/approve", headers=h)
    assert r.status_code == 422 and r.json()["detail"]["problems"]


def test_editing_an_approved_rubric_requires_reapproval(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    body = {"questions": [{"number": q["number"], "criteria": q["rubric"]} for q in exam["questions"]]}
    r = client.put(f"/api/exams/{exam['id']}/rubric", json=body, headers=auth("rajan")).json()
    assert r["status"] == "rubric_draft"
    assert client.post(f"/api/exams/{exam['id']}/sheets", data={"roll_no": "R1", "typed_text": "Q1. x"}, headers=auth("anupama")).status_code == 409


def test_chief_uploads_own_rubric_csv(client, auth, os_subject_id):
    exam = make_exam(client, auth, os_subject_id, syllabus=False)
    rows = ["question_no,criterion,description,marks,keywords"]
    for q in exam["questions"]:
        half = q["max_marks"] / 2
        rows += [f"{q['number']},Part A,first half,{half:g},alpha;beta", f"{q['number']},Part B,second half,{half:g},gamma"]
    r = client.post(f"/api/exams/{exam['id']}/rubric/upload", files={"file": ("rubric.csv", "\n".join(rows).encode(), "text/csv")}, headers=auth("rajan"))
    assert r.status_code == 200, r.text
    assert r.json()["rubric_source"] == "upload" and r.json()["rubric_problems"] == []
    r = client.post(f"/api/exams/{exam['id']}/rubric/upload", files={"file": ("r.csv", "\n".join(rows[:3]).encode(), "text/csv")}, headers=auth("rajan"))
    assert r.status_code == 422 and "missing" in r.json()["detail"]


def test_full_valuation_flow(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    h = auth("anupama")
    good = _upload(client, h, exam["id"], "21BCA001", read_sample("answers_ria_good.txt"), "Ria")
    weak = _upload(client, h, exam["id"], "21BCA002", read_sample("answers_arun_weak.txt"), "Arun")
    g = client.get(f"/api/sheets/{good['id']}", headers=h).json()
    w = client.get(f"/api/sheets/{weak['id']}", headers=h).json()
    assert g["status"] == "evaluated" and w["status"] == "evaluated"
    assert g["valuer"]["name"] == "Anupama M" and g["valuer"]["staff_id"].startswith("TCH-")
    by_q = lambda s: {a["question_number"]: a for a in s["answers"]}
    gq, wq = by_q(g), by_q(w)

    # The offline baseline can only promise this much (paraphrase understanding is the LLM engines' job)
    for n in ("2", "4"):
        assert gq[n]["ai_marks"] > wq[n]["ai_marks"], n
    assert g["suggested_total"] > w["suggested_total"]
    for a in gq.values():
        assert 0 <= a["ai_marks"] <= a["max_marks"]
        assert a["ai_breakdown"] and sum(b["awarded"] for b in a["ai_breakdown"]) == a["ai_marks"]

    # unreadable handwriting is never guessed at
    assert wq["3"]["status"] == "flagged" and wq["3"]["ai_marks"] is None and w["state"] == "needs_attention"
    r = client.post(f"/api/sheets/{weak['id']}/accept-ai", headers=h).json()
    assert any(a["question_number"] == "3" and a["status"] != "verified" for a in r["answers"])

    # the additional fixes Q3, re-marks it, verifies with their own marks
    a3 = wq["3"]
    text = "Deadlock is when processes wait for each other forever. Mutual exclusion, hold and wait, no pre-emption and circular wait."
    r = client.patch(f"/api/answers/{a3['id']}", json={"transcript": text, "regrade": True}, headers=h).json()
    assert r["status"] == "ai_scored" and r["ai_marks"] is not None
    r = client.patch(f"/api/answers/{a3['id']}", json={"final_marks": 4, "verify": True, "teacher_note": "Good"}, headers=h).json()
    assert r["status"] == "verified" and r["final_marks"] == 4
    assert client.patch(f"/api/answers/{gq['2']['id']}", json={"final_marks": 99}, headers=h).status_code == 422


def test_verified_marks_survive_reevaluation(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    h = auth("anupama")
    s = _upload(client, h, exam["id"], "K1", read_sample("answers_ria_good.txt"))
    a = client.get(f"/api/sheets/{s['id']}", headers=h).json()["answers"][0]
    client.patch(f"/api/answers/{a['id']}", json={"final_marks": 1, "verify": True}, headers=h)
    client.post(f"/api/sheets/{s['id']}/evaluate", headers=h)
    again = client.get(f"/api/sheets/{s['id']}", headers=h).json()["answers"][0]
    assert again["status"] == "verified" and again["final_marks"] == 1


def test_duplicate_roll_number_rejected(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    h = auth("anupama")
    _upload(client, h, exam["id"], "D1", "Q1. x")
    assert client.post(f"/api/exams/{exam['id']}/sheets", data={"roll_no": "D1", "typed_text": "Q1. y"}, headers=auth("joseph")).status_code == 409


# ---- chief recheck -------------------------------------------------------------------------

def test_chief_rechecks_changes_marks_with_a_note_and_locks_the_sheet(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    add, chief = auth("anupama"), auth("rajan")
    s = _upload(client, add, exam["id"], "RC1", read_sample("answers_ria_good.txt"))
    # cannot recheck before the additional has finished
    assert client.post(f"/api/sheets/{s['id']}/recheck", json={}, headers=chief).status_code == 409
    sheet = _finish(client, add, s["id"])
    q1 = sheet["answers"][0]
    before = q1["final_marks"]
    new = 0 if before != 0 else 1
    assert client.post(f"/api/answers/{q1['id']}/recheck", json={"marks": new, "note": "ab"}, headers=chief).status_code == 422   # note too short
    assert client.post(f"/api/answers/{q1['id']}/recheck", json={"marks": before, "note": "same marks"}, headers=chief).status_code == 422
    assert client.post(f"/api/answers/{q1['id']}/recheck", json={"marks": 99, "note": "way too high"}, headers=chief).status_code == 422
    r = client.post(f"/api/answers/{q1['id']}/recheck", json={"marks": new, "note": "Definition missing key point"}, headers=chief)
    assert r.status_code == 200
    a = r.json()
    assert a["final_marks"] == new and a["original_marks"] == before and a["rechecked_by"] == "Prof. Rajan Menon"
    # a second change keeps the FIRST (the additional's) marks as the original
    client.post(f"/api/answers/{q1['id']}/recheck", json={"marks": 2, "note": "On reflection, two marks"}, headers=chief)
    again = client.get(f"/api/sheets/{s['id']}", headers=chief).json()["answers"][0]
    assert again["original_marks"] == before and again["final_marks"] == 2
    # the additional can no longer edit that question, even before the sheet is confirmed
    assert client.patch(f"/api/answers/{q1['id']}", json={"final_marks": 3}, headers=add).status_code == 409
    # confirm: the whole sheet locks for the additional
    done = client.post(f"/api/sheets/{s['id']}/recheck", json={"note": "Checked"}, headers=chief).json()
    assert done["rechecked_by"] == "Prof. Rajan Menon" and done["recheck_changes"] == 1 and done["can_recheck"]
    other = sheet["answers"][1]
    assert client.patch(f"/api/answers/{other['id']}", json={"verify": False}, headers=add).status_code == 403
    assert client.post(f"/api/sheets/{s['id']}/evaluate", headers=add).status_code == 403
    assert client.post(f"/api/answers/{q1['id']}/recheck", json={"marks": 1, "note": "locked now"}, headers=chief).status_code == 409
    # reopening unlocks it
    assert client.delete(f"/api/sheets/{s['id']}/recheck", headers=chief).status_code == 200
    assert client.patch(f"/api/answers/{other['id']}", json={"verify": False}, headers=add).status_code == 200


def test_only_the_responsible_chief_rechecks(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    s = _upload(client, auth("anupama"), exam["id"], "RC2", read_sample("answers_ria_good.txt"))
    sheet = _finish(client, auth("anupama"), s["id"])
    a = sheet["answers"][0]
    for who in ("gopal", "latha", "divya", "joseph", "anupama", "chairman", "suresh"):
        assert client.post(f"/api/answers/{a['id']}/recheck", json={"marks": 1, "note": "not mine"}, headers=auth(who)).status_code == 403, who
        assert client.post(f"/api/sheets/{s['id']}/recheck", json={}, headers=auth(who)).status_code == 403, who
    caps = client.get(f"/api/sheets/{s['id']}", headers=auth("rajan")).json()
    assert caps["can_recheck"] and not caps["can_edit"]
    caps = client.get(f"/api/sheets/{s['id']}", headers=auth("anupama")).json()
    assert caps["can_edit"] and not caps["can_recheck"]
    caps = client.get(f"/api/sheets/{s['id']}", headers=auth("chairman")).json()
    assert not caps["can_edit"] and not caps["can_recheck"]


def test_chief_edits_unverified_answers_in_the_bubble_and_rechecks_verified_ones(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    s = _upload(client, auth("anupama"), exam["id"], "RC3", read_sample("answers_arun_weak.txt"))
    chief = auth("rajan")
    answers = {a["question_number"]: a for a in client.get(f"/api/sheets/{s['id']}", headers=chief).json()["answers"]}
    flagged = answers["3"]
    # recheck is for verified questions only
    assert client.post(f"/api/answers/{flagged['id']}/recheck", json={"marks": 1, "note": "too early"}, headers=chief).status_code == 409
    # but the chief can edit the reading, re-mark and set marks on a question nobody has verified yet
    text = "Deadlock is when processes wait for each other forever. Mutual exclusion, hold and wait, no pre-emption and circular wait."
    r = client.patch(f"/api/answers/{flagged['id']}", json={"transcript": text, "regrade": True}, headers=chief)
    assert r.status_code == 200 and r.json()["status"] == "ai_scored"
    r = client.patch(f"/api/answers/{flagged['id']}", json={"final_marks": 5, "verify": True, "teacher_note": "Chief verified"}, headers=chief)
    assert r.status_code == 200 and r.json()["status"] == "verified" and r.json()["final_marks"] == 5
    # once verified, changing marks goes through recheck (reason required, original kept)
    assert client.patch(f"/api/answers/{flagged['id']}", json={"final_marks": 4}, headers=chief).status_code == 409
    assert client.post(f"/api/answers/{flagged['id']}/regrade", headers=chief).status_code == 409
    # a chief from another bubble cannot edit
    assert client.patch(f"/api/answers/{answers['1']['id']}", json={"final_marks": 1}, headers=auth("gopal")).status_code == 403
    # the examiner still owns the rest of the sheet
    assert client.patch(f"/api/answers/{answers['1']['id']}", json={"final_marks": 1, "verify": True}, headers=auth("anupama")).status_code == 200


def test_chief_may_approve_without_changing_anything(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    s = _upload(client, auth("anupama"), exam["id"], "AP1", read_sample("answers_ria_good.txt"))
    _finish(client, auth("anupama"), s["id"])
    done = client.post(f"/api/sheets/{s['id']}/recheck", json={}, headers=auth("rajan")).json()
    assert done["rechecked_by"] == "Prof. Rajan Menon" and done["recheck_changes"] == 0
    # approved: locked for the examiner AND for the chief until reopened
    first = done["answers"][0]
    assert client.patch(f"/api/answers/{first['id']}", json={"verify": False}, headers=auth("anupama")).status_code == 403
    assert client.post(f"/api/answers/{first['id']}/recheck", json={"marks": 0, "note": "locked"}, headers=auth("rajan")).status_code == 409


# ---- results, dashboards ---------------------------------------------------------------------

def test_results_and_csv_export_for_the_chairman(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    h = auth("anupama")
    s = _upload(client, h, exam["id"], "=SUM(A1)", read_sample("answers_ria_good.txt"), "+Evil")
    client.post(f"/api/sheets/{s['id']}/accept-ai", headers=h)
    res = client.get(f"/api/exams/{exam['id']}/results", headers=auth("chairman")).json()
    assert res["rows"][0]["max_total"] == 20
    csv_text = client.get(f"/api/exams/{exam['id']}/results.csv", headers=auth("chairman")).text
    assert "'=SUM(A1)" in csv_text and "'+Evil" in csv_text  # formula injection neutralised


def test_dashboards_are_scoped_by_role(client, auth, os_subject_id):
    approved_exam(client, auth, os_subject_id)
    chair = client.get("/api/dashboard", headers=auth("chairman")).json()["totals"]
    assert chair["exams"] > 0
    _, fresh = new_teacher(client, auth)
    assert client.get("/api/dashboard", headers=fresh).json()["totals"]["exams"] == 0            # in the pool, unassigned
    assert client.get("/api/dashboard", headers=auth("latha")).json()["totals"]["exams"] == 0    # a chief with no exams yet
    assert client.get("/api/dashboard", headers=auth("rajan")).json()["totals"]["exams"] > 0
