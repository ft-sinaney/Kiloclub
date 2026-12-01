import os
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="cograde-test-")
os.environ["COGRADE_DATA_DIR"] = _tmp
os.environ["COGRADE_DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["COGRADE_AI"] = "local"
os.environ.pop("ANTHROPIC_API_KEY", None)

import pytest
from fastapi.testclient import TestClient

from app import ai
from app.ai.local_provider import LocalProvider
from app.db import Base, engine
from app.main import app
from app.seed import DEMO_PASSWORD, seed

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


@pytest.fixture(scope="session", autouse=True)
def _db():
    seed(reset=True)
    yield


@pytest.fixture(autouse=True)
def _local_engine():
    ai.set_provider(LocalProvider())
    yield
    ai.set_provider(None)


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def auth(client):
    tokens = {}

    def _auth(who: str) -> dict:
        if who not in tokens:
            r = client.post("/api/auth/login", json={"email": f"{who}@cograde.test", "password": DEMO_PASSWORD})
            assert r.status_code == 200, r.text
            tokens[who] = {"Authorization": f"Bearer {r.json()['token']}"}
        return tokens[who]

    return _auth


@pytest.fixture(scope="session")
def os_subject_id(client, auth):
    subs = client.get("/api/org/subjects", headers=auth("anupama")).json()
    return next(s["id"] for s in subs if s["name"] == "Operating Systems")


def read_sample(name: str) -> str:
    return (SAMPLES / name).read_text()


_counter = iter(range(1, 10_000))


def make_exam(client, auth, subject_id, title=None, syllabus=True, chief="rajan", paper_number=None):
    """The real flow: the chairperson creates the exam, then the paper's chief uploads the paper and syllabus."""
    n = next(_counter)
    body = {"subject_id": subject_id, "title": title or f"Test paper {n}"}
    if paper_number:
        body["paper_number"] = paper_number
    r = client.post("/api/exams", json=body, headers=auth("chairman"))
    assert r.status_code == 201, r.text
    exam_id = r.json()["id"]
    data = {"qp_text": read_sample("question_paper.txt")}
    if syllabus:
        data["syllabus_text"] = read_sample("syllabus.txt")
    r = client.post(f"/api/exams/{exam_id}/papers", data=data, headers=auth(chief))
    assert r.status_code == 200, r.text
    return r.json()


def approved_exam(client, auth, subject_id, title=None, chief="rajan"):
    exam = make_exam(client, auth, subject_id, title, chief=chief)
    assert client.post(f"/api/exams/{exam['id']}/rubric/generate", headers=auth(chief)).status_code == 200
    r = client.post(f"/api/exams/{exam['id']}/rubric/approve", headers=auth(chief))
    assert r.status_code == 200, r.text
    return r.json()


def new_teacher(client, auth, label="t"):
    """A brand-new teacher in the pool with no assignments. Returns (user id, auth headers)."""
    n = next(_counter)
    email = f"{label}{n}@cograde.test"
    r = client.post("/api/org/teachers", json={"name": f"Fresh Teacher {n}", "email": email, "password": "password123"}, headers=auth("chairman"))
    assert r.status_code == 201, r.text
    token = client.post("/api/auth/login", json={"email": email, "password": "password123"}).json()["token"]
    return r.json()["id"], {"Authorization": f"Bearer {token}"}
