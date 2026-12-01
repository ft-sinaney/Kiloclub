"""Who can see and change what: admin, chairperson (a teacher), chiefs and additionals in bubbles.

Seeded camp: Dr. Meera Nair (chairperson); chiefs rajan = CHIEF-001 (additionals anupama, joseph),
gopal = CHIEF-002 (divya, hari), latha = CHIEF-003 (none yet); suresh and nisha not allocated.
"""
from tests.conftest import approved_exam, make_exam, new_teacher, read_sample, uid


def upload_sheet(client, headers, exam_id, roll, text=None):
    return client.post(f"/api/exams/{exam_id}/sheets", data={"roll_no": roll, "typed_text": text or read_sample("answers_ria_good.txt")}, headers=headers)


def exam_body(client, auth, subject_id, title, chief="rajan", **kw):
    return {"subject_id": subject_id, "title": title, "chief_id": uid(client, auth, chief),
            "start_date": "2026-12-01", "end_date": "2026-12-10", **kw}


# ---- sign-in and IDs -----------------------------------------------------------------------

def test_login_rejects_bad_password_without_hinting(client):
    r = client.post("/api/auth/login", json={"email": "anupama@cograde.test", "password": "nope-nope"})
    r2 = client.post("/api/auth/login", json={"email": "ghost@cograde.test", "password": "nope-nope"})
    assert r.status_code == r2.status_code == 401 and r.json() == r2.json()


def test_requires_token(client):
    assert client.get("/api/exams").status_code == 401
    assert client.get("/api/exams", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_staff_ids_are_unique_and_work_for_sign_in(client, auth):
    me = client.get("/api/auth/me", headers=auth("anupama")).json()
    assert me["staff_id"].startswith("TCH-") and me["camp_role"] == "additional"
    assert me["chief"]["chief_code"] == "CHIEF-001"
    r = client.post("/api/auth/login", json={"email": me["staff_id"].lower(), "password": "cograde123"})
    assert r.status_code == 200 and r.json()["user"]["email"] == "anupama@cograde.test"
    who = ("admin", "chairman", "rajan", "gopal", "latha", "anupama", "joseph", "divya", "hari", "suresh", "nisha")
    ids = [client.get("/api/auth/me", headers=auth(w)).json()["staff_id"] for w in who]
    assert len(set(ids)) == len(ids)


def test_each_chief_has_a_unique_code(client, auth):
    codes = {w: client.get("/api/auth/me", headers=auth(w)).json()["chief_code"] for w in ("rajan", "gopal", "latha")}
    assert codes == {"rajan": "CHIEF-001", "gopal": "CHIEF-002", "latha": "CHIEF-003"}
    assert client.get("/api/auth/me", headers=auth("anupama")).json()["chief_code"] is None


# ---- admin: teacher accounts and the chairperson -------------------------------------------

def test_admin_creates_teacher_accounts_with_unique_ids(client, auth):
    h = auth("admin")
    ok = client.post("/api/org/teachers", json={"name": "Custom Id", "email": "custom@cograde.test", "password": "password123", "staff_id": "emp-4001"}, headers=h)
    assert ok.status_code == 201 and ok.json()["staff_id"] == "EMP-4001" and ok.json()["role"] == "teacher"
    auto = client.post("/api/org/teachers", json={"name": "Auto Id", "email": "auto@cograde.test", "password": "password123"}, headers=h).json()
    assert auto["staff_id"].startswith("TCH-")
    assert client.post("/api/org/teachers", json={"name": "X Y", "email": "x@cograde.test", "password": "password123", "staff_id": "EMP-4001"}, headers=h).status_code == 409
    assert client.post("/api/org/teachers", json={"name": "X Y", "email": "custom@cograde.test", "password": "password123"}, headers=h).status_code == 409
    assert client.post("/api/org/teachers", json={"name": "X Y", "email": "bad@cograde.test", "password": "password123", "staff_id": "x y!"}, headers=h).status_code == 422
    listed = client.get("/api/org/teachers", headers=h).json()
    assert {"Dr. Meera Nair", "Custom Id"} <= {t["name"] for t in listed} and all(t["role"] != "admin" for t in listed)


def test_only_the_admin_manages_accounts_and_appoints(client, auth):
    tid = uid(client, auth, "nisha")
    for who in ("chairman", "rajan", "anupama", "suresh"):
        h = auth(who)
        assert client.post("/api/org/teachers", json={"name": "Sneaky", "email": f"s-{who}@x.test", "password": "password123"}, headers=h).status_code == 403
        assert client.post("/api/org/chairman", json={"user_id": tid}, headers=h).status_code == 403
        assert client.get("/api/org/teachers", headers=h).status_code == 403


def test_admin_appoints_one_chairperson_from_the_teachers(client, auth):
    h = auth("admin")
    new_id, new_h = new_teacher(client, auth, "chair")
    # a chief or additional cannot be the chairperson
    for who in ("rajan", "anupama"):
        assert client.post("/api/org/chairman", json={"user_id": uid(client, auth, who)}, headers=h).status_code == 409
    assert client.post("/api/org/chairman", json={"user_id": uid(client, auth, "admin")}, headers=h).status_code == 422
    r = client.post("/api/org/chairman", json={"user_id": new_id}, headers=h)
    assert r.status_code == 200 and r.json()["role"] == "chairman"
    # the previous chairperson is an ordinary teacher again: no chairperson powers
    assert client.get("/api/camp/overview", headers=auth("chairman")).status_code == 403
    assert client.get("/api/camp/overview", headers=new_h).status_code == 200
    # put the original back (and the fresh teacher goes back to the pool)
    assert client.post("/api/org/chairman", json={"user_id": uid(client, auth, "chairman")}, headers=h).status_code == 200
    assert client.get("/api/camp/overview", headers=auth("chairman")).status_code == 200
    assert client.get("/api/camp/overview", headers=new_h).status_code == 403
    assert len([t for t in client.get("/api/org/teachers", headers=h).json() if t["role"] == "chairman"]) == 1


def test_admin_can_disable_teachers_and_nothing_else(client, auth, os_subject_id):
    h = auth("admin")
    tid, th = new_teacher(client, auth, "off")
    assert client.patch(f"/api/org/users/{tid}", json={"active": False}, headers=h).status_code == 200
    assert client.get("/api/auth/me", headers=th).status_code == 401           # existing sessions stop working too
    assert client.patch(f"/api/org/users/{tid}", json={"active": True}, headers=h).status_code == 200
    # the admin's other doors are closed
    assert client.post("/api/org/departments", json={"name": "Nope"}, headers=h).status_code == 403
    assert client.post("/api/camp/chiefs", json={"user_id": tid}, headers=h).status_code == 403
    assert client.post("/api/exams", json={"subject_id": os_subject_id, "title": "Admin paper", "chief_id": 1, "start_date": "2026-12-01", "end_date": "2026-12-02"}, headers=h).status_code == 403
    assert client.get("/api/exams", headers=h).json() == []
    assert client.get("/api/dashboard", headers=h).json()["admin"]["chairman"]["name"] == "Dr. Meera Nair"


def test_admin_cannot_read_exam_content(client, auth, os_subject_id):
    exam = make_exam(client, auth, os_subject_id)
    assert client.get(f"/api/exams/{exam['id']}", headers=auth("admin")).status_code == 403


# ---- chairperson: structure and exams ----------------------------------------------------------

def test_chairman_builds_the_catalog_but_not_the_teachers(client, auth):
    h = auth("chairman")
    dept = client.post("/api/org/departments", json={"name": "Science"}, headers=h).json()
    prog = client.post("/api/org/programs", json={"name": "BSc Physics", "department_id": dept["id"]}, headers=h).json()
    sub = client.post("/api/org/subjects", json={"name": "Optics", "code": "PH101", "semester": 1, "program_id": prog["id"]}, headers=h)
    assert sub.status_code == 201
    assert client.post("/api/org/subjects", json={"name": "Optics 2", "code": "ph101", "semester": 1, "program_id": prog["id"]}, headers=h).status_code == 409
    assert client.post("/api/org/teachers", json={"name": "No Way", "email": "noway@x.test", "password": "password123"}, headers=h).status_code == 403
    tree = client.get("/api/org/catalog", headers=h).json()
    assert {"Computer Science", "Commerce", "Science"} <= {d["name"] for d in tree}


def test_exam_has_class_subject_semester_dates_and_a_chief(client, auth, os_subject_id):
    h = auth("chairman")
    ex = client.post("/api/exams", json=exam_body(client, auth, os_subject_id, "Dated Paper", semester=3), headers=h)
    assert ex.status_code == 201, ex.text
    e = ex.json()
    assert (e["start_date"], e["end_date"], e["semester"], e["program"], e["department"]) == ("2026-12-01", "2026-12-10", 3, "BCA", "Computer Science")
    assert e["chief"]["chief_code"] == "CHIEF-001" and e["paper_number"].startswith("QP-") and e["status"] == "draft"
    bad_dates = {**exam_body(client, auth, os_subject_id, "Bad dates"), "start_date": "2026-12-10", "end_date": "2026-12-01"}
    assert client.post("/api/exams", json=bad_dates, headers=h).status_code == 422
    # the chief must be an allocated chief: not an additional, not an unallocated teacher
    for who in ("anupama", "suresh"):
        assert client.post("/api/exams", json=exam_body(client, auth, os_subject_id, f"Wrong chief {who}", chief=who), headers=h).status_code == 422
    assert client.post("/api/exams", json={k: v for k, v in exam_body(client, auth, os_subject_id, "No chief").items() if k != "chief_id"}, headers=h).status_code == 422


def test_each_paper_has_a_unique_name_and_number(client, auth, os_subject_id):
    h = auth("chairman")
    a = client.post("/api/exams", json=exam_body(client, auth, os_subject_id, "Unique Name Paper", paper_number="bca301-u1"), headers=h)
    assert a.status_code == 201 and a.json()["paper_number"] == "BCA301-U1"
    assert client.post("/api/exams", json=exam_body(client, auth, os_subject_id, "unique name PAPER"), headers=h).status_code == 409
    assert client.post("/api/exams", json=exam_body(client, auth, os_subject_id, "Different name", paper_number="BCA301-U1"), headers=h).status_code == 409
    auto = [client.post("/api/exams", json=exam_body(client, auth, os_subject_id, f"Auto numbered {i}"), headers=h).json()["paper_number"] for i in range(2)]
    assert len(set(auto)) == 2
    r = client.patch(f"/api/exams/{a.json()['id']}", json={"title": "Unique Name Paper (revised)"}, headers=h)
    assert r.status_code == 200 and r.json()["title"].endswith("(revised)")
    other = client.post("/api/exams", json=exam_body(client, auth, os_subject_id, "Another one"), headers=h).json()
    assert client.patch(f"/api/exams/{other['id']}", json={"paper_number": "BCA301-U1"}, headers=h).status_code == 409


def test_only_the_chairman_creates_exams(client, auth, os_subject_id):
    for who in ("rajan", "anupama", "suresh"):
        assert client.post("/api/exams", json=exam_body(client, auth, os_subject_id, f"By {who}"), headers=auth(who)).status_code == 403


def test_exam_chief_can_change_until_sheets_exist(client, auth, os_subject_id):
    h = auth("chairman")
    exam = make_exam(client, auth, os_subject_id)
    r = client.patch(f"/api/exams/{exam['id']}", json={"chief_id": uid(client, auth, "gopal")}, headers=h)
    assert r.status_code == 200 and r.json()["chief"]["chief_code"] == "CHIEF-002"
    assert client.get(f"/api/exams/{exam['id']}", headers=auth("rajan")).status_code == 403      # no longer Rajan's bubble
    assert client.get(f"/api/exams/{exam['id']}", headers=auth("divya")).status_code == 200      # now Gopal's bubble
    client.patch(f"/api/exams/{exam['id']}", json={"chief_id": uid(client, auth, "rajan")}, headers=h)
    approved = approved_exam(client, auth, os_subject_id)
    upload_sheet(client, auth("anupama"), approved["id"], "FIX-1")
    assert client.patch(f"/api/exams/{approved['id']}", json={"chief_id": uid(client, auth, "gopal")}, headers=h).status_code == 409
    assert client.patch(f"/api/exams/{approved['id']}", json={"end_date": "2026-12-20"}, headers=h).status_code == 200   # dates can still move


# ---- bubbles: who prepares, who valuates -------------------------------------------------------

def test_chief_prepares_only_their_own_exam(client, auth, os_subject_id):
    exam = make_exam(client, auth, os_subject_id)  # Rajan's exam
    assert [q["number"] for q in exam["questions"]] == ["1", "2", "3", "4"]
    assert client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=auth("rajan")).status_code == 200
    for who in ("gopal", "latha", "anupama", "joseph", "chairman", "suresh"):
        assert client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=auth(who)).status_code == 403, who
        assert client.post(f"/api/exams/{exam['id']}/rubric/approve", headers=auth(who)).status_code == 403, who
        assert client.post(f"/api/exams/{exam['id']}/papers", data={"qp_text": "1. x [1 marks]"}, headers=auth(who)).status_code == 403, who


def test_everyone_in_the_bubble_reads_the_paper_and_rubric(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    for who in ("rajan", "anupama", "joseph", "chairman"):
        got = client.get(f"/api/exams/{exam['id']}", headers=auth(who))
        assert got.status_code == 200 and got.json()["questions"][0]["rubric"], who
    anu = client.get(f"/api/exams/{exam['id']}", headers=auth("anupama")).json()
    assert anu["my_role"] == "additional" and not anu["can_prepare"] and anu["can_valuate"]
    # other bubbles, an unallocated teacher, the admin: nothing
    for who in ("gopal", "divya", "hari", "latha", "suresh", "admin"):
        assert client.get(f"/api/exams/{exam['id']}", headers=auth(who)).status_code == 403, who
        assert exam["id"] not in [e["id"] for e in client.get("/api/exams", headers=auth(who)).json()], who


def test_only_additionals_of_the_bubble_valuate(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    for who in ("rajan", "chairman", "gopal", "divya", "suresh", "admin"):
        assert upload_sheet(client, auth(who), exam["id"], f"X-{who}").status_code == 403, who
    assert upload_sheet(client, auth("anupama"), exam["id"], "A-ONLY").status_code == 201


def test_chairman_is_view_only_on_sheets_and_marks(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    s = upload_sheet(client, auth("anupama"), exam["id"], "V1").json()
    h = auth("chairman")
    assert client.get(f"/api/sheets/{s['id']}", headers=h).status_code == 200
    a = client.get(f"/api/sheets/{s['id']}", headers=auth("anupama")).json()["answers"][0]
    assert client.patch(f"/api/answers/{a['id']}", json={"final_marks": 1}, headers=h).status_code == 403
    assert client.post(f"/api/answers/{a['id']}/regrade", headers=h).status_code == 403
    assert client.post(f"/api/sheets/{s['id']}/accept-ai", headers=h).status_code == 403
    assert client.post(f"/api/sheets/{s['id']}/evaluate", headers=h).status_code == 403
    assert client.post(f"/api/answers/{a['id']}/recheck", json={"marks": 1, "note": "not allowed"}, headers=h).status_code == 403
    assert client.post(f"/api/sheets/{s['id']}/recheck", json={}, headers=h).status_code == 403


def test_sheet_visibility_follows_the_bubble(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    a = upload_sheet(client, auth("anupama"), exam["id"], "S-ANU").json()
    j = upload_sheet(client, auth("joseph"), exam["id"], "S-JOS").json()
    rolls = lambda who: {s["roll_no"] for s in client.get(f"/api/exams/{exam['id']}/sheets", headers=auth(who)).json()}
    assert rolls("anupama") == {"S-ANU"} and rolls("joseph") == {"S-JOS"}        # additionals: only their own
    assert rolls("rajan") == {"S-ANU", "S-JOS"} and rolls("chairman") == {"S-ANU", "S-JOS"}
    assert client.get(f"/api/sheets/{a['id']}", headers=auth("joseph")).status_code == 403
    assert client.get(f"/api/sheets/{a['id']}/pages/1", headers=auth("joseph")).status_code in (403, 404)
    assert client.get(f"/api/sheets/{a['id']}", headers=auth("rajan")).status_code == 200
    assert client.get(f"/api/sheets/{j['id']}", headers=auth("chairman")).status_code == 200
    for who in ("gopal", "divya", "latha", "suresh", "admin"):
        assert client.get(f"/api/sheets/{a['id']}", headers=auth(who)).status_code == 403, who
    res = lambda who: {r["roll_no"] for r in client.get(f"/api/exams/{exam['id']}/results", headers=auth(who)).json()["rows"]}
    assert res("anupama") == {"S-ANU"} and res("rajan") == {"S-ANU", "S-JOS"}
    assert "S-JOS" not in client.get(f"/api/exams/{exam['id']}/results.csv", headers=auth("anupama")).text


def test_chairman_sees_every_result_sectioned_by_department_and_class(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    s = upload_sheet(client, auth("anupama"), exam["id"], "OV-1").json()
    tree = client.get("/api/overview/results", headers=auth("chairman")).json()
    assert {d["name"] for d in tree} >= {"Computer Science", "Commerce"}
    cs = next(d for d in tree if d["name"] == "Computer Science")
    assert {c["name"] for c in cs["classes"]} >= {"BCA", "BSc CS"}
    com = next(d for d in tree if d["name"] == "Commerce")
    assert {c["name"] for c in com["classes"]} >= {"BCom CA", "BCom Finance"}
    bca = next(c for c in cs["classes"] if c["name"] == "BCA")
    row = next(r for e in bca["exams"] if e["id"] == exam["id"] for r in e["sheets"] if r["sheet_id"] == s["id"])
    assert row["roll_no"] == "OV-1" and row["examiner"]["name"] == "Anupama M" and row["max_total"] == 20
    assert not any(e["id"] == exam["id"] for c in com["classes"] for e in c["exams"])      # sectioned: not under Commerce
    for who in ("rajan", "anupama", "suresh", "admin"):
        assert client.get("/api/overview/results", headers=auth(who)).status_code == 403, who


# ---- the chairperson allocates the team: chiefs first, then additionals ----------------------

def test_only_the_chairman_allocates(client, auth):
    sid = uid(client, auth, "suresh")
    for who in ("rajan", "anupama", "suresh", "admin"):
        h = auth(who)
        assert client.post("/api/camp/chiefs", json={"user_id": sid}, headers=h).status_code == 403, who
        assert client.post("/api/camp/additionals", json={"user_id": sid, "chief_id": uid(client, auth, "rajan")}, headers=h).status_code == 403, who
        assert client.get("/api/camp/overview", headers=h).status_code == 403, who


def test_overview_lists_chiefs_with_codes_additionals_and_the_pool(client, auth):
    ov = client.get("/api/camp/overview", headers=auth("chairman")).json()
    assert ov["chairman"]["name"] == "Dr. Meera Nair"
    chiefs = {c["chief_code"]: c for c in ov["chiefs"]}
    assert {"CHIEF-001", "CHIEF-002", "CHIEF-003"} <= set(chiefs)
    assert {a["name"] for a in chiefs["CHIEF-001"]["additionals"]} == {"Anupama M", "Joseph Thomas"}
    assert all(a["staff_id"] for c in ov["chiefs"] for a in c["additionals"])
    pool = {u["name"] for u in ov["unallocated"]}
    assert {"Suresh Babu", "Nisha Varghese"} <= pool and "Dr. Meera Nair" not in pool and "Anupama M" not in pool


def test_allocation_rules_chiefs_first_and_one_role_each(client, auth):
    h = auth("chairman")
    t1, _ = new_teacher(client, auth, "al1")
    t2, _ = new_teacher(client, auth, "al2")
    # an additional needs a real chief
    assert client.post("/api/camp/additionals", json={"user_id": t1, "chief_id": uid(client, auth, "anupama")}, headers=h).status_code == 422   # not a chief
    assert client.post("/api/camp/additionals", json={"user_id": t1, "chief_id": t2}, headers=h).status_code == 422                            # not a chief (yet)
    # make a chief: the next code in order
    ov = client.post("/api/camp/chiefs", json={"user_id": t2}, headers=h)
    assert ov.status_code == 201
    mine = next(c for c in ov.json()["chiefs"] if c["user_id"] == t2)
    assert mine["chief_code"].startswith("CHIEF-") and mine["chief_code"] not in {"CHIEF-001", "CHIEF-002", "CHIEF-003"}
    # now an additional can be placed under them
    ov = client.post("/api/camp/additionals", json={"user_id": t1, "chief_id": t2}, headers=h).json()
    assert [a["user_id"] for a in next(c for c in ov["chiefs"] if c["user_id"] == t2)["additionals"]] == [t1]
    # one role per teacher
    assert client.post("/api/camp/chiefs", json={"user_id": t1}, headers=h).status_code == 409
    assert client.post("/api/camp/additionals", json={"user_id": t2, "chief_id": uid(client, auth, "rajan")}, headers=h).status_code == 409
    # the chairperson, the admin and disabled teachers are not in the pool
    assert client.post("/api/camp/chiefs", json={"user_id": uid(client, auth, "chairman")}, headers=h).status_code == 422
    assert client.post("/api/camp/chiefs", json={"user_id": uid(client, auth, "admin")}, headers=h).status_code == 422


def test_deallocation_rules(client, auth, os_subject_id):
    h = auth("chairman")
    chief_id, _ = new_teacher(client, auth, "dc")
    add_id, _ = new_teacher(client, auth, "da")
    client.post("/api/camp/chiefs", json={"user_id": chief_id}, headers=h)
    client.post("/api/camp/additionals", json={"user_id": add_id, "chief_id": chief_id}, headers=h)
    assert client.delete(f"/api/camp/members/{chief_id}", headers=h).status_code == 409        # still has an additional
    moved = client.patch(f"/api/camp/additionals/{add_id}", json={"chief_id": uid(client, auth, "latha")}, headers=h)
    assert moved.status_code == 200
    assert next(c for c in moved.json()["chiefs"] if c["user_id"] == chief_id)["additionals"] == []
    # a chief with an exam cannot be removed
    ex = client.post("/api/exams", json={"subject_id": os_subject_id, "title": "Held by new chief", "chief_id": chief_id,
                                         "start_date": "2026-12-01", "end_date": "2026-12-02"}, headers=h)
    assert ex.status_code == 201
    assert client.delete(f"/api/camp/members/{chief_id}", headers=h).status_code == 409
    client.patch(f"/api/exams/{ex.json()['id']}", json={"chief_id": uid(client, auth, "rajan")}, headers=h)
    left = client.delete(f"/api/camp/members/{chief_id}", headers=h)
    assert left.status_code == 200 and chief_id in [u["user_id"] for u in left.json()["unallocated"]]
    # an additional who has valuated cannot be moved or removed
    exam = approved_exam(client, auth, os_subject_id)
    assert upload_sheet(client, auth("joseph"), exam["id"], "DEAL-1").status_code == 201
    assert client.delete(f"/api/camp/members/{uid(client, auth, 'joseph')}", headers=h).status_code == 409
    assert client.patch(f"/api/camp/additionals/{uid(client, auth, 'joseph')}", json={"chief_id": uid(client, auth, "gopal")}, headers=h).status_code == 409
    assert client.delete(f"/api/camp/members/{uid(client, auth, 'suresh')}", headers=h).status_code == 404   # never allocated


def test_a_second_bubble_works_independently(client, auth, os_subject_id):
    """Gopal's bubble (divya, hari) cannot see or touch Rajan's, and vice versa."""
    mine = approved_exam(client, auth, os_subject_id, chief="gopal")
    theirs = approved_exam(client, auth, os_subject_id, chief="rajan")
    d = upload_sheet(client, auth("divya"), mine["id"], "B2-D").json()
    h = upload_sheet(client, auth("hari"), mine["id"], "B2-H").json()
    assert {s["roll_no"] for s in client.get(f"/api/exams/{mine['id']}/sheets", headers=auth("gopal")).json()} == {"B2-D", "B2-H"}
    assert client.get(f"/api/sheets/{d['id']}", headers=auth("rajan")).status_code == 403
    assert client.get(f"/api/sheets/{d['id']}", headers=auth("anupama")).status_code == 403
    assert client.get(f"/api/exams/{theirs['id']}", headers=auth("divya")).status_code == 403
    assert upload_sheet(client, auth("divya"), theirs["id"], "NOPE").status_code == 403
    assert client.get(f"/api/sheets/{h['id']}", headers=auth("divya")).status_code == 403   # a colleague's sheet in the same bubble
