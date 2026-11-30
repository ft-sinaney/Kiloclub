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


def make_exam(client, headers, subject_id, title="Internal 1", syllabus=True):
    data = {"subject_id": subject_id, "title": title, "qp_text": read_sample("question_paper.txt")}
    if syllabus:
        data["syllabus_text"] = read_sample("syllabus.txt")
    r = client.post("/api/exams", data=data, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()
