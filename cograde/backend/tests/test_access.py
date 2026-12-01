"""Who can see and change what, in the admin / chairman / chief / additional model."""
import pytest

from tests.conftest import approved_exam, make_exam, new_teacher, read_sample


def post(client, url, headers, **kw):
    return client.post(url, headers=headers, **kw)


def upload_sheet(client, headers, exam_id, roll, text=None):
    return client.post(f"/api/exams/{exam_id}/sheets", data={"roll_no": roll, "typed_text": text or read_sample("answers_ria_good.txt")}, headers=headers)


# ---- sign-in -------------------------------------------------------------------------------

def test_login_rejects_bad_password_without_hinting(client):
    r = client.post("/api/auth/login", json={"email": "anupama@cograde.test", "password": "nope-nope"})
    r2 = client.post("/api/auth/login", json={"email": "ghost@cograde.test", "password": "nope-nope"})
    assert r.status_code == r2.status_code == 401 and r.json() == r2.json()


def test_requires_token(client):
    assert client.get("/api/exams").status_code == 401
    assert client.get("/api/exams", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_every_person_has_a_unique_staff_id_and_can_sign_in_with_it(client, auth):
    me = client.get("/api/auth/me", headers=auth("anupama")).json()
    assert me["staff_id"].startswith("TCH-")
    assert {a["camp_role"] for a in me["assignments"]} == {"additional"}
    r = client.post("/api/auth/login", json={"email": me["staff_id"].lower(), "password": "cograde123"})
    assert r.status_code == 200 and r.json()["user"]["email"] == "anupama@cograde.test"
    ids = [client.get("/api/auth/me", headers=auth(w)).json()["staff_id"] for w in ("admin", "chairman", "rajan", "gopal", "anupama", "joseph", "divya", "suresh", "nisha")]
    assert len(set(ids)) == len(ids)


# ---- admin: chairpersons only ---------------------------------------------------------------

def test_admin_creates_chairpersons_and_nothing_else(client, auth):
    h = auth("admin")
    r = client.post("/api/org/chairmen", json={"name": "Second Chair", "email": "chair2@cograde.test", "password": "password123"}, headers=h)
    assert r.status_code == 201 and r.json()["role"] == "chairman" and r.json()["staff_id"].startswith("CHM-")
    assert any(c["email"] == "chair2@cograde.test" for c in client.get("/api/org/chairmen", headers=h).json())
    # none of the chairperson's jobs
    assert client.post("/api/org/teachers", json={"name": "T T", "email": "t@x.test", "password": "password123"}, headers=h).status_code == 403
    assert client.post("/api/org/departments", json={"name": "Nope"}, headers=h).status_code == 403
    assert client.post("/api/camp/assignments", json={"subject_id": 1, "user_id": 1, "camp_role": "chief"}, headers=h).status_code == 403
    assert client.post("/api/exams", json={"subject_id": 1, "title": "Admin paper"}, headers=h).status_code == 403
    # and sees no papers, sheets or marks
    assert client.get("/api/exams", headers=h).json() == []
    assert client.get("/api/dashboard", headers=h).json()["admin"]["chairmen"] >= 2


def test_admin_cannot_read_exam_content(client, auth, os_subject_id):
    exam = make_exam(client, auth, os_subject_id)
    assert client.get(f"/api/exams/{exam['id']}", headers=auth("admin")).status_code == 403


def test_only_the_admin_creates_chairpersons(client, auth):
    body = {"name": "Sneaky", "email": "sneaky@x.test", "password": "password123"}
    for who in ("chairman", "rajan", "anupama"):
        assert client.post("/api/org/chairmen", json=body, headers=auth(who)).status_code == 403


def test_admin_disables_chairpersons_but_not_teachers(client, auth):
    h = auth("admin")
    chair = next(c for c in client.get("/api/org/chairmen", headers=h).json() if c["email"] == "chair2@cograde.test")
    assert client.patch(f"/api/org/users/{chair['id']}", json={"active": False}, headers=h).status_code == 200
    assert client.post("/api/auth/login", json={"email": "chair2@cograde.test", "password": "password123"}).status_code == 401
    teacher_id = client.get("/api/auth/me", headers=auth("suresh")).json()["id"]
    assert client.patch(f"/api/org/users/{teacher_id}", json={"active": False}, headers=h).status_code == 403


# ---- chairperson: structure, exams, teachers -------------------------------------------------

def test_chairman_builds_catalog_teachers_and_exam(client, auth):
    h = auth("chairman")
    dept = client.post("/api/org/departments", json={"name": "Science"}, headers=h).json()
    prog = client.post("/api/org/programs", json={"name": "BSc Physics", "department_id": dept["id"]}, headers=h).json()
    sub = client.post("/api/org/subjects", json={"name": "Optics", "code": "PH101", "semester": 1, "program_id": prog["id"]}, headers=h)
    assert sub.status_code == 201
    assert client.post("/api/org/subjects", json={"name": "Optics 2", "code": "ph101", "semester": 1, "program_id": prog["id"]}, headers=h).status_code == 409
    t = client.post("/api/org/teachers", json={"name": "Phys Teacher", "email": "phys@cograde.test", "password": "password123", "department_id": dept["id"]}, headers=h)
    assert t.status_code == 201 and t.json()["role"] == "teacher" and t.json()["staff_id"].startswith("TCH-")
    ex = client.post("/api/exams", json={"subject_id": sub.json()["id"], "title": "Optics Paper 1"}, headers=h)
    assert ex.status_code == 201 and ex.json()["paper_number"].startswith("QP-") and ex.json()["status"] == "draft"


def test_staff_ids_and_emails_are_unique(client, auth):
    h = auth("chairman")
    ok = client.post("/api/org/teachers", json={"name": "Custom Id", "email": "custom@cograde.test", "password": "password123", "staff_id": "emp-4001"}, headers=h)
    assert ok.status_code == 201 and ok.json()["staff_id"] == "EMP-4001"
    again = client.post("/api/org/teachers", json={"name": "Other", "email": "other@cograde.test", "password": "password123", "staff_id": "EMP-4001"}, headers=h)
    assert again.status_code == 409
    dup_mail = client.post("/api/org/teachers", json={"name": "Other", "email": "custom@cograde.test", "password": "password123"}, headers=h)
    assert dup_mail.status_code == 409
    assert client.post("/api/org/teachers", json={"name": "Bad", "email": "bad@cograde.test", "password": "password123", "staff_id": "x y!"}, headers=h).status_code == 422


def test_each_paper_has_a_unique_name_and_number(client, auth, os_subject_id):
    h = auth("chairman")
    a = client.post("/api/exams", json={"subject_id": os_subject_id, "title": "Unique Name Paper", "paper_number": "bca301-u1"}, headers=h)
    assert a.status_code == 201 and a.json()["paper_number"] == "BCA301-U1"
    assert client.post("/api/exams", json={"subject_id": os_subject_id, "title": "unique name PAPER"}, headers=h).status_code == 409   # same name
    assert client.post("/api/exams", json={"subject_id": os_subject_id, "title": "Different name", "paper_number": "BCA301-U1"}, headers=h).status_code == 409  # same number
    auto = [client.post("/api/exams", json={"subject_id": os_subject_id, "title": f"Auto numbered {i}"}, headers=h).json()["paper_number"] for i in range(2)]
    assert len(set(auto)) == 2
    # rename: still unique, allowed until sheets exist
    r = client.patch(f"/api/exams/{a.json()['id']}", json={"title": "Unique Name Paper (revised)"}, headers=h)
    assert r.status_code == 200 and r.json()["title"].endswith("(revised)")
    other = client.post("/api/exams", json={"subject_id": os_subject_id, "title": "Another one"}, headers=h).json()
    assert client.patch(f"/api/exams/{other['id']}", json={"paper_number": "BCA301-U1"}, headers=h).status_code == 409


def test_only_the_chairman_creates_exams(client, auth, os_subject_id):
    for who in ("rajan", "anupama", "suresh"):
        assert client.post("/api/exams", json={"subject_id": os_subject_id, "title": f"By {who}"}, headers=auth(who)).status_code == 403


# ---- who prepares, who valuates --------------------------------------------------------------

def test_chief_prepares_the_paper_and_rubric_for_their_own_paper_only(client, auth, os_subject_id):
    exam = make_exam(client, auth, os_subject_id)  # rajan is the chief of Operating Systems
    assert [q["number"] for q in exam["questions"]] == ["1", "2", "3", "4"]
    assert client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=auth("rajan")).status_code == 200
    # chief of ANOTHER paper, an additional, the chairman, an unassigned teacher: all refused
    for who in ("gopal", "anupama", "chairman", "suresh"):
        assert client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=auth(who)).status_code == 403, who
        assert client.post(f"/api/exams/{exam['id']}/rubric/approve", headers=auth(who)).status_code == 403, who
        assert client.post(f"/api/exams/{exam['id']}/papers", data={"qp_text": "1. x [1 marks]"}, headers=auth(who)).status_code == 403, who


def test_additionals_read_the_chiefs_paper_and_rubric(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    for who in ("anupama", "joseph", "chairman", "rajan"):
        got = client.get(f"/api/exams/{exam['id']}", headers=auth(who))
        assert got.status_code == 200 and got.json()["questions"][0]["rubric"], who
    anu = client.get(f"/api/exams/{exam['id']}", headers=auth("anupama")).json()
    assert anu["my_role"] == "additional" and not anu["can_prepare"] and anu["can_valuate"]
    for who in ("gopal", "divya", "suresh"):  # other papers' team, or nobody
        assert client.get(f"/api/exams/{exam['id']}", headers=auth(who)).status_code == 403, who
        assert exam["id"] not in [e["id"] for e in client.get("/api/exams", headers=auth(who)).json()]


def test_only_additionals_valuate(client, auth, os_subject_id):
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
    assert client.post(f"/api/sheets/{s['id']}/accept-ai", headers=h).status_code == 403
    assert client.post(f"/api/sheets/{s['id']}/evaluate", headers=h).status_code == 403
    assert client.post(f"/api/answers/{a['id']}/recheck", json={"marks": 1, "note": "not allowed"}, headers=h).status_code == 403
    assert client.post(f"/api/sheets/{s['id']}/recheck", json={}, headers=h).status_code == 403


# ---- who sees which sheets -------------------------------------------------------------------

def test_sheet_visibility_follows_the_team_structure(client, auth, os_subject_id):
    exam = approved_exam(client, auth, os_subject_id)
    a = upload_sheet(client, auth("anupama"), exam["id"], "S-ANU").json()
    j = upload_sheet(client, auth("joseph"), exam["id"], "S-JOS").json()
    rolls = lambda who: {s["roll_no"] for s in client.get(f"/api/exams/{exam['id']}/sheets", headers=auth(who)).json()}
    assert rolls("anupama") == {"S-ANU"} and rolls("joseph") == {"S-JOS"}   # additionals: only their own
    assert rolls("rajan") == {"S-ANU", "S-JOS"} and rolls("chairman") == {"S-ANU", "S-JOS"}
    assert client.get(f"/api/sheets/{a['id']}", headers=auth("joseph")).status_code == 403
    assert client.get(f"/api/sheets/{a['id']}/pages/1", headers=auth("joseph")).status_code in (403, 404)
    assert client.get(f"/api/sheets/{a['id']}", headers=auth("rajan")).status_code == 200
    assert client.get(f"/api/sheets/{j['id']}", headers=auth("chairman")).status_code == 200
    for who in ("gopal", "divya", "suresh", "admin"):
        assert client.get(f"/api/sheets/{a['id']}", headers=auth(who)).status_code == 403, who
    # results are scoped the same way
    res = lambda who: {r["roll_no"] for r in client.get(f"/api/exams/{exam['id']}/results", headers=auth(who)).json()["rows"]}
    assert res("anupama") == {"S-ANU"} and res("rajan") == {"S-ANU", "S-JOS"}
    assert "S-JOS" not in client.get(f"/api/exams/{exam['id']}/results.csv", headers=auth("anupama")).text


def test_a_chief_only_sees_their_own_group(client, auth, os_subject_id):
    h = auth("chairman")
    t = client.post("/api/org/teachers", json={"name": "Second Chief", "email": "chief2@cograde.test", "password": "password123"}, headers=h).json()
    team = client.post("/api/camp/assignments", json={"subject_id": os_subject_id, "user_id": t["id"], "camp_role": "chief"}, headers=h).json()
    chief2 = next(c for c in team["chiefs"] if c["user_id"] == t["id"])
    t2 = client.post("/api/org/teachers", json={"name": "Group Two", "email": "group2@cograde.test", "password": "password123"}, headers=h).json()
    client.post("/api/camp/assignments", json={"subject_id": os_subject_id, "user_id": t2["id"], "camp_role": "additional", "chief_id": t["id"]}, headers=h)
    exam = approved_exam(client, auth, os_subject_id)
    login = lambda e: {"Authorization": "Bearer " + client.post("/api/auth/login", json={"email": e, "password": "password123"}).json()["token"]}
    g2, c2 = login("group2@cograde.test"), login("chief2@cograde.test")
    mine = upload_sheet(client, g2, exam["id"], "G2-1").json()
    theirs = upload_sheet(client, auth("anupama"), exam["id"], "G1-1").json()
    assert {s["roll_no"] for s in client.get(f"/api/exams/{exam['id']}/sheets", headers=c2).json()} == {"G2-1"}
    assert client.get(f"/api/sheets/{theirs['id']}", headers=c2).status_code == 403          # Rajan's group
    assert client.get(f"/api/sheets/{mine['id']}", headers=auth("rajan")).status_code == 403  # not Rajan's group
    assert client.get(f"/api/sheets/{mine['id']}", headers=auth("chairman")).status_code == 200
    assert chief2["user_id"] == t["id"]


# ---- the chairman assigns the team ---------------------------------------------------------

def test_only_the_chairman_assigns_and_only_from_teachers(client, auth, os_subject_id):
    body = lambda uid, role="additional", **kw: {"subject_id": os_subject_id, "user_id": uid, "camp_role": role, **kw}
    suresh = client.get("/api/auth/me", headers=auth("suresh")).json()["id"]
    for who in ("rajan", "anupama", "suresh", "admin"):
        assert client.post("/api/camp/assignments", json=body(suresh), headers=auth(who)).status_code == 403, who
    h = auth("chairman")
    chairman_id = client.get("/api/auth/me", headers=h).json()["id"]
    assert client.post("/api/camp/assignments", json=body(chairman_id), headers=h).status_code == 422   # not a teacher
    pool = client.get("/api/camp/teachers", headers=h).json()
    ids = [t["staff_id"] for t in pool]
    assert all(ids) and len(set(ids)) == len(ids)   # the team screen shows these, and they are unique
    team = next(t for t in client.get("/api/camp/overview", headers=h).json() if t["subject_id"] == os_subject_id)
    assert all(c["staff_id"] and all(a["staff_id"] for a in c["additionals"]) for c in team["chiefs"])
    assert {"Suresh Babu", "Nisha Varghese", "Anupama M", "Prof. Rajan Menon"} <= {t["name"] for t in pool}   # all teachers, any department


def test_assignment_rules(client, auth, os_subject_id):
    h = auth("chairman")
    ids = {w: client.get("/api/auth/me", headers=auth(w)).json()["id"] for w in ("suresh", "nisha", "rajan", "gopal", "anupama")}
    ok = client.post("/api/camp/assignments", json={"subject_id": os_subject_id, "user_id": ids["suresh"], "camp_role": "additional", "chief_id": ids["rajan"]}, headers=h)
    assert ok.status_code == 201
    dup = client.post("/api/camp/assignments", json={"subject_id": os_subject_id, "user_id": ids["suresh"], "camp_role": "chief"}, headers=h)
    assert dup.status_code == 409                                              # one role per paper
    bad_chief = client.post("/api/camp/assignments", json={"subject_id": os_subject_id, "user_id": ids["nisha"], "camp_role": "additional", "chief_id": ids["gopal"]}, headers=h)
    assert bad_chief.status_code == 422                                        # gopal is not a chief of this paper
    assert client.post("/api/camp/assignments", json={"subject_id": os_subject_id, "user_id": ids["nisha"], "camp_role": "chief", "chief_id": ids["rajan"]}, headers=h).status_code == 422
    assert client.post("/api/camp/assignments", json={"subject_id": os_subject_id, "user_id": ids["nisha"], "camp_role": "boss"}, headers=h).status_code == 422
    team = next(t for t in client.get("/api/camp/overview", headers=h).json() if t["subject_id"] == os_subject_id)
    rajan = next(c for c in team["chiefs"] if c["user_id"] == ids["rajan"])
    sur = next(a for a in rajan["additionals"] if a["user_id"] == ids["suresh"])
    # move to unplaced, then remove
    moved = client.patch(f"/api/camp/assignments/{sur['assignment_id']}", json={"chief_id": None}, headers=h).json()
    assert ids["suresh"] in [a["user_id"] for a in moved["unplaced_additionals"]]
    gone = client.delete(f"/api/camp/assignments/{sur['assignment_id']}", headers=h).json()
    assert ids["suresh"] not in [a["user_id"] for a in gone["unplaced_additionals"]]
    # an unassigned teacher sees nothing at all
    _, fresh = new_teacher(client, auth)
    assert client.get("/api/exams", headers=fresh).json() == []
    assert client.get("/api/auth/me", headers=fresh).json()["assignments"] == []


def test_removing_a_chief_keeps_their_additionals_and_removing_a_working_additional_is_blocked(client, auth):
    h = auth("chairman")
    subs = {s["name"]: s["id"] for s in client.get("/api/org/subjects", headers=h).json()}
    fa = subs["Financial Accounting"]
    me = lambda w: client.get("/api/auth/me", headers=auth(w)).json()["id"]
    c = client.post("/api/camp/assignments", json={"subject_id": fa, "user_id": me("nisha"), "camp_role": "chief"}, headers=h).json()
    nisha_a = c["chiefs"][0]["assignment_id"]
    add = client.post("/api/camp/assignments", json={"subject_id": fa, "user_id": me("suresh"), "camp_role": "additional", "chief_id": me("nisha")}, headers=h).json()
    suresh_a = add["chiefs"][0]["additionals"][0]["assignment_id"]
    left = client.delete(f"/api/camp/assignments/{nisha_a}", headers=h).json()
    assert left["chiefs"] == [] and [a["user_id"] for a in left["unplaced_additionals"]] == [me("suresh")]
    # a working additional cannot be removed
    c = client.post("/api/camp/assignments", json={"subject_id": fa, "user_id": me("nisha"), "camp_role": "chief"}, headers=h).json()
    exam = make_exam(client, auth, fa, chief="nisha")
    client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=auth("nisha"))
    client.post(f"/api/exams/{exam['id']}/rubric/approve", headers=auth("nisha"))
    assert upload_sheet(client, auth("suresh"), exam["id"], "FA-1", "Q1. something").status_code == 201
    assert client.delete(f"/api/camp/assignments/{suresh_a}", headers=h).status_code == 409
