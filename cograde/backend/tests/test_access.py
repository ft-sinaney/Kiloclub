"""Role-based access: who can see and change what."""
from tests.conftest import make_exam


def test_login_rejects_bad_password(client):
    r = client.post("/api/auth/login", json={"email": "anupama@cograde.test", "password": "nope-nope"})
    assert r.status_code == 401
    r2 = client.post("/api/auth/login", json={"email": "ghost@cograde.test", "password": "nope-nope"})
    assert r.json() == r2.json()  # no hint whether the account exists


def test_requires_token(client):
    assert client.get("/api/exams").status_code == 401
    assert client.get("/api/exams", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_chief_can_read_everything_but_not_write(client, auth, os_subject_id):
    exam = make_exam(client, auth("anupama"), os_subject_id, "Access test A")
    assert client.get(f"/api/exams/{exam['id']}", headers=auth("principal")).status_code == 200
    listed = client.get("/api/exams", headers=auth("principal")).json()
    assert exam["id"] in [e["id"] for e in listed]
    # every write is refused
    h = auth("principal")
    assert client.post("/api/exams", data={"subject_id": os_subject_id, "title": "x", "qp_text": "1. a [1 marks]"}, headers=h).status_code == 403
    assert client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=h).status_code == 403
    assert client.post(f"/api/exams/{exam['id']}/rubric/approve", headers=h).status_code == 403
    assert client.put(f"/api/exams/{exam['id']}/questions", json={"questions": []}, headers=h).status_code == 403


def test_hod_scoped_to_own_department(client, auth, os_subject_id):
    exam = make_exam(client, auth("hod.cs"), os_subject_id, "Access test B")  # CS HOD may write in CS
    assert client.get(f"/api/exams/{exam['id']}", headers=auth("hod.commerce")).status_code == 403
    assert exam["id"] not in [e["id"] for e in client.get("/api/exams", headers=auth("hod.commerce")).json()]
    assert client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=auth("hod.commerce")).status_code == 403
    # and the commerce HOD cannot create an exam in a CS subject
    r = client.post("/api/exams", data={"subject_id": os_subject_id, "title": "x", "qp_text": "1. a [1 marks]"}, headers=auth("hod.commerce"))
    assert r.status_code == 403


def test_teachers_share_subject_but_not_others(client, auth, os_subject_id):
    exam = make_exam(client, auth("anupama"), os_subject_id, "Access test C")
    # joseph teaches the same subject: sees and can edit it, without re-uploading anything
    assert client.get(f"/api/exams/{exam['id']}", headers=auth("joseph")).status_code == 200
    assert client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=auth("joseph")).status_code == 200
    # divya teaches another subject: no access at all
    assert client.get(f"/api/exams/{exam['id']}", headers=auth("divya")).status_code == 403
    assert exam["id"] not in [e["id"] for e in client.get("/api/exams", headers=auth("divya")).json()]
    assert client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=auth("divya")).status_code == 403


def test_teacher_cannot_manage_organisation(client, auth):
    h = auth("anupama")
    assert client.post("/api/org/departments", json={"name": "Hacking"}, headers=h).status_code == 403
    assert client.post("/api/org/users", json={"name": "Eve Evil", "email": "eve@x.test", "password": "password123"}, headers=h).status_code == 403
    assert client.post("/api/org/programs", json={"name": "BX"}, headers=h).status_code == 403


def test_org_setup_by_chief_and_hod(client, auth):
    r = client.post("/api/org/departments", json={"name": "Science"}, headers=auth("principal"))
    assert r.status_code == 201
    dept_id = r.json()["id"]
    r = client.post("/api/org/users", json={"name": "Sci HOD", "email": "hod.sci@cograde.test", "password": "password123", "department_id": dept_id}, headers=auth("principal"))
    assert r.status_code == 201 and r.json()["role"] == "hod"
    login = client.post("/api/auth/login", json={"email": "hod.sci@cograde.test", "password": "password123"}).json()
    h = {"Authorization": f"Bearer {login['token']}"}
    prog = client.post("/api/org/programs", json={"name": "BSc Physics"}, headers=h).json()
    sub = client.post("/api/org/subjects", json={"name": "Optics", "code": "PH1", "semester": 1, "program_id": prog["id"]}, headers=h)
    assert sub.status_code == 201
    t = client.post("/api/org/users", json={"name": "Phys Teacher", "email": "phys@cograde.test", "password": "password123"}, headers=h).json()
    assert t["role"] == "teacher" and t["department_id"] == dept_id
    assert client.post(f"/api/org/subjects/{sub.json()['id']}/teachers", json={"teacher_id": t["id"]}, headers=h).status_code == 201
    # an HOD from another department cannot touch this subject
    assert client.post(f"/api/org/subjects/{sub.json()['id']}/teachers", json={"teacher_id": t["id"]}, headers=auth("hod.cs")).status_code == 403
