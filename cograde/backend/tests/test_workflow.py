"""End-to-end: paper -> rubric -> approval gate -> sheets -> flags -> teacher verification -> results."""
from tests.conftest import make_exam, read_sample


def _approved_exam(client, auth, os_subject_id, title):
    exam = make_exam(client, auth("anupama"), os_subject_id, title)
    h = auth("anupama")
    assert client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=h).status_code == 200
    r = client.post(f"/api/exams/{exam['id']}/rubric/approve", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _upload(client, headers, exam_id, roll, text, name=""):
    r = client.post(f"/api/exams/{exam_id}/sheets", data={"roll_no": roll, "student_name": name, "typed_text": text}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def test_questions_parsed_with_marks(client, auth, os_subject_id):
    exam = make_exam(client, auth("anupama"), os_subject_id, "Parse test")
    assert exam["warning"] is None
    assert [(q["number"], q["max_marks"]) for q in exam["questions"]] == [("1", 5), ("2", 5), ("3", 6), ("4", 4)]
    assert exam["total_marks"] == 20


def test_rubric_generated_from_syllabus_sums_to_marks(client, auth, os_subject_id):
    exam = make_exam(client, auth("anupama"), os_subject_id, "Rubric test")
    r = client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=auth("anupama")).json()
    assert r["status"] == "rubric_draft" and r["rubric_source"] == "ai"
    for q in r["questions"]:
        assert q["rubric"], f"Q{q['number']} has no criteria"
        assert q["rubric_total"] == q["max_marks"]
    assert r["rubric_problems"] == []


def test_rubric_generation_needs_syllabus_text_to_be_useful(client, auth, os_subject_id):
    exam = make_exam(client, auth("anupama"), os_subject_id, "No syllabus", syllabus=False)
    r = client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=auth("anupama")).json()
    assert all(q["rubric_total"] == q["max_marks"] for q in r["questions"])  # generic, editable criteria


def test_nothing_is_marked_before_rubric_approval(client, auth, os_subject_id):
    exam = make_exam(client, auth("anupama"), os_subject_id, "Gate test")
    h = auth("anupama")
    r = client.post(f"/api/exams/{exam['id']}/sheets", data={"roll_no": "G1", "typed_text": "Q1. something"}, headers=h)
    assert r.status_code == 409 and "approved" in r.json()["detail"]
    client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=h)
    # still a draft: still blocked
    assert client.post(f"/api/exams/{exam['id']}/sheets", data={"roll_no": "G1", "typed_text": "Q1. something"}, headers=h).status_code == 409
    assert client.post(f"/api/exams/{exam['id']}/rubric/approve", headers=h).status_code == 200
    assert client.post(f"/api/exams/{exam['id']}/sheets", data={"roll_no": "G1", "typed_text": "Q1. something"}, headers=h).status_code == 201


def test_cannot_approve_a_rubric_whose_marks_do_not_add_up(client, auth, os_subject_id):
    exam = make_exam(client, auth("anupama"), os_subject_id, "Bad totals")
    h = auth("anupama")
    body = {"questions": [{"number": q["number"], "criteria": [{"label": "All", "description": "x", "marks": q["max_marks"] - 1}]} for q in exam["questions"]]}
    r = client.put(f"/api/exams/{exam['id']}/rubric", json=body, headers=h)
    assert r.status_code == 200 and r.json()["rubric_problems"]
    r = client.post(f"/api/exams/{exam['id']}/rubric/approve", headers=h)
    assert r.status_code == 422 and r.json()["detail"]["problems"]


def test_editing_an_approved_rubric_requires_reapproval(client, auth, os_subject_id):
    exam = _approved_exam(client, auth, os_subject_id, "Re-approval")
    h = auth("joseph")  # a teammate edits
    body = {"questions": [{"number": q["number"], "criteria": q["rubric"]} for q in exam["questions"]]}
    r = client.put(f"/api/exams/{exam['id']}/rubric", json=body, headers=h).json()
    assert r["status"] == "rubric_draft"
    r = client.post(f"/api/exams/{exam['id']}/sheets", data={"roll_no": "R1", "typed_text": "Q1. x"}, headers=h)
    assert r.status_code == 409


def test_teacher_uploads_own_rubric_csv(client, auth, os_subject_id):
    exam = make_exam(client, auth("anupama"), os_subject_id, "CSV rubric", syllabus=False)
    rows = ["question_no,criterion,description,marks,keywords"]
    for q in exam["questions"]:
        half = q["max_marks"] / 2
        rows += [f"{q['number']},Part A,first half,{half:g},alpha;beta", f"{q['number']},Part B,second half,{half:g},gamma"]
    r = client.post(f"/api/exams/{exam['id']}/rubric/upload", files={"file": ("rubric.csv", "\n".join(rows).encode(), "text/csv")}, headers=auth("anupama"))
    assert r.status_code == 200, r.text
    assert r.json()["rubric_source"] == "upload" and r.json()["rubric_problems"] == []
    # a rubric that skips a question is rejected, not silently accepted
    r = client.post(f"/api/exams/{exam['id']}/rubric/upload", files={"file": ("r.csv", "\n".join(rows[:3]).encode(), "text/csv")}, headers=auth("anupama"))
    assert r.status_code == 422 and "missing" in r.json()["detail"]


def test_full_evaluation_flow(client, auth, os_subject_id):
    exam = _approved_exam(client, auth, os_subject_id, "Full flow")
    h = auth("anupama")
    good = _upload(client, h, exam["id"], "21BCA001", read_sample("answers_ria_good.txt"), "Ria")
    weak = _upload(client, h, exam["id"], "21BCA002", read_sample("answers_arun_weak.txt"), "Arun")
    # background tasks have run by now
    g = client.get(f"/api/sheets/{good['id']}", headers=h).json()
    w = client.get(f"/api/sheets/{weak['id']}", headers=h).json()
    assert g["status"] == "evaluated" and w["status"] == "evaluated"
    by_q = lambda s: {a["question_number"]: a for a in s["answers"]}
    gq, wq = by_q(g), by_q(w)

    # The offline baseline can only promise this much: a fuller answer never scores below a thin one on the same
    # question, and scores clearly higher overall. Paraphrase understanding is the Claude engine's job (see test_ai).
    assert gq["1"]["ai_marks"] is not None and wq["1"]["ai_marks"] is not None
    for n in ("2", "4"):
        assert gq[n]["ai_marks"] > wq[n]["ai_marks"], n
    assert g["suggested_total"] > w["suggested_total"]
    for a in gq.values():
        assert 0 <= a["ai_marks"] <= a["max_marks"]
        assert a["ai_breakdown"] and sum(b["awarded"] for b in a["ai_breakdown"]) == a["ai_marks"]

    # unreadable handwriting is NEVER guessed at: flagged, and no AI marks at all
    assert wq["3"]["status"] == "flagged" and wq["3"]["ai_marks"] is None
    assert any("unreadable" in r for r in wq["3"]["flag_reasons"])
    assert w["state"] == "needs_attention"

    # bulk-accept takes only warning-free AI-scored answers; flagged ones stay open
    r = client.post(f"/api/sheets/{weak['id']}/accept-ai", headers=h).json()
    still_open = [a for a in r["answers"] if a["status"] != "verified"]
    assert any(a["question_number"] == "3" for a in still_open)
    assert r["state"] == "needs_attention"

    # teacher fixes Q3: types the transcript, re-grades, then verifies with her own marks
    a3 = wq["3"]
    r = client.patch(f"/api/answers/{a3['id']}", json={"transcript": "Deadlock is when processes wait for each other forever. Mutual exclusion, hold and wait, no pre-emption and circular wait.", "regrade": True}, headers=h).json()
    assert r["status"] == "ai_scored" and r["ai_marks"] is not None
    r = client.patch(f"/api/answers/{a3['id']}", json={"final_marks": 4, "verify": True, "teacher_note": "Good"}, headers=h).json()
    assert r["status"] == "verified" and r["final_marks"] == 4
    w = client.get(f"/api/sheets/{weak['id']}", headers=h).json()
    # remaining answers not yet verified -> not finalized; accept the rest
    client.post(f"/api/sheets/{weak['id']}/accept-ai", headers=h)
    w = client.get(f"/api/sheets/{weak['id']}", headers=h).json()
    assert w["state"] == "finalized" or w["flagged"] == 0

    # marks cannot exceed the question maximum
    bad = client.patch(f"/api/answers/{gq['2']['id']}", json={"final_marks": 99}, headers=h)
    assert bad.status_code == 422


def test_verified_marks_survive_reevaluation(client, auth, os_subject_id):
    exam = _approved_exam(client, auth, os_subject_id, "Keep teacher decisions")
    h = auth("anupama")
    s = _upload(client, h, exam["id"], "K1", read_sample("answers_ria_good.txt"))
    sheet = client.get(f"/api/sheets/{s['id']}", headers=h).json()
    a = sheet["answers"][0]
    client.patch(f"/api/answers/{a['id']}", json={"final_marks": 1, "verify": True}, headers=h)
    client.post(f"/api/sheets/{s['id']}/evaluate", headers=h)
    again = client.get(f"/api/sheets/{s['id']}", headers=h).json()["answers"][0]
    assert again["status"] == "verified" and again["final_marks"] == 1


def test_duplicate_roll_number_rejected(client, auth, os_subject_id):
    exam = _approved_exam(client, auth, os_subject_id, "Dupes")
    h = auth("anupama")
    _upload(client, h, exam["id"], "D1", "Q1. x")
    r = client.post(f"/api/exams/{exam['id']}/sheets", data={"roll_no": "D1", "typed_text": "Q1. y"}, headers=h)
    assert r.status_code == 409


def test_sheet_visibility_follows_roles(client, auth, os_subject_id):
    exam = _approved_exam(client, auth, os_subject_id, "Visibility")
    s = _upload(client, auth("anupama"), exam["id"], "V1", read_sample("answers_ria_good.txt"))
    for who, code in [("joseph", 200), ("hod.cs", 200), ("principal", 200), ("divya", 403), ("hod.commerce", 403)]:
        assert client.get(f"/api/sheets/{s['id']}", headers=auth(who)).status_code == code, who
        assert client.get(f"/api/exams/{exam['id']}/results", headers=auth(who)).status_code == code, who
    # view-only roles cannot change marks
    a = client.get(f"/api/sheets/{s['id']}", headers=auth("anupama")).json()["answers"][0]
    assert client.patch(f"/api/answers/{a['id']}", json={"final_marks": 1}, headers=auth("principal")).status_code == 403
    assert client.post(f"/api/sheets/{s['id']}/accept-ai", headers=auth("principal")).status_code == 403


def test_results_and_csv_export(client, auth, os_subject_id):
    exam = _approved_exam(client, auth, os_subject_id, "Results")
    h = auth("anupama")
    s = _upload(client, h, exam["id"], "=SUM(A1)", read_sample("answers_ria_good.txt"), "+Evil")
    client.post(f"/api/sheets/{s['id']}/accept-ai", headers=h)
    res = client.get(f"/api/exams/{exam['id']}/results", headers=auth("hod.cs")).json()
    assert res["rows"][0]["max_total"] == 20
    csv_text = client.get(f"/api/exams/{exam['id']}/results.csv", headers=auth("principal")).text
    assert "'=SUM(A1)" in csv_text and "'+Evil" in csv_text  # formula injection neutralised


def test_dashboard_is_scoped(client, auth):
    chief = client.get("/api/dashboard", headers=auth("principal")).json()["totals"]
    teacher = client.get("/api/dashboard", headers=auth("divya")).json()["totals"]
    assert chief["exams"] > teacher["exams"] == 0
