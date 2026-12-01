"""Teachers and the admin can save API keys. Keys are encrypted, never shown again, and the right person's key is used."""
import json
import re

import anthropic
import httpx
import pytest

from app import ai, config, vault
from app.ai.claude_provider import ClaudeProvider
from app.ai.local_provider import LocalProvider, parse_questions
from app.ai.types import ProviderError, QuestionSpec
from app.db import SessionLocal
from app.models import AiSetting
from tests.conftest import approved_exam, make_exam, read_sample, uid
from tests.test_ai import CRITERIA, Q, FakeClient


# ---- the vault ------------------------------------------------------------------------------

def test_vault_roundtrip_hint_and_unreadable_after_secret_change(monkeypatch):
    token = vault.encrypt("sk-secret-1234567890")
    assert "sk-secret" not in token and vault.decrypt(token) == "sk-secret-1234567890"
    assert vault.hint("sk-secret-1234567890") == "…7890" and vault.hint("short") == "…"
    monkeypatch.setattr(config, "SECRET_KEY", "a-different-secret")
    assert vault.decrypt(token) is None            # the owner is asked to enter it again, nothing crashes


# ---- settings API ---------------------------------------------------------------------------

@pytest.fixture
def clean_ai():
    """Real resolution (no forced test engine), and no saved settings left behind."""
    def wipe():
        with SessionLocal() as db:
            db.query(AiSetting).delete()
            db.commit()
        ai.set_provider(None)
    wipe()
    yield
    wipe()


KEY = "AIza-teacher-key-0001-abcd"


def put_me(client, who, auth, **kw):
    body = {"provider": "gemini", "model": "gemini-test-model", "api_key": KEY, **kw}
    return client.put("/api/ai/settings/me", json=body, headers=auth(who))


def test_saved_key_is_encrypted_and_never_returned(client, auth, clean_ai):
    r = put_me(client, "anupama", auth)
    assert r.status_code == 200, r.text
    mine = r.json()["mine"]
    assert mine["provider"] == "gemini" and mine["key_hint"] == "…abcd" and mine["has_key"] is True
    for path in ("/api/ai/settings", "/api/system", "/api/auth/me"):
        assert KEY not in client.get(path, headers=auth("anupama")).text, path
    assert KEY not in r.text
    with SessionLocal() as db:
        row = db.query(AiSetting).one()
        assert row.api_key_enc and KEY not in row.api_key_enc and vault.decrypt(row.api_key_enc) == KEY
    # nobody else can read it: not another teacher, not the chairperson, not the admin
    for who in ("joseph", "chairman", "admin"):
        text = client.get("/api/ai/settings", headers=auth(who)).text
        assert KEY not in text and "…abcd" not in text, who
        assert client.get("/api/ai/settings", headers=auth(who)).json()["mine"] is None
    # and it never appears in the audit trail
    with SessionLocal() as db:
        from app.models import AuditLog
        assert not any(KEY in json.dumps(a.detail) for a in db.query(AuditLog).all())


def test_key_validation(client, auth, clean_ai):
    for bad in ("short", "has a space inside-1234", "line\nbreak-1234567890", "x" * 500):
        assert put_me(client, "anupama", auth, api_key=bad).status_code == 422, repr(bad[:10])
    assert put_me(client, "anupama", auth, model="").status_code == 422                     # gemini needs a model
    assert put_me(client, "anupama", auth, api_key=None).status_code == 422                 # first save needs a key
    assert put_me(client, "anupama", auth, price_in=1.0).status_code == 422                 # both prices or neither
    assert put_me(client, "anupama", auth, provider="custom", base_url="http://169.254.169.254").status_code == 422   # teachers cannot pick a server
    assert put_me(client, "anupama", auth, provider="nope").status_code == 422
    assert client.put("/api/ai/settings/me", json={"provider": "claude", "api_key": KEY}, headers=auth("anupama")).status_code == 200   # claude needs no model


def test_update_keeps_the_key_unless_the_provider_changes(client, auth, clean_ai):
    put_me(client, "anupama", auth)
    r = client.put("/api/ai/settings/me", json={"provider": "gemini", "model": "another-model"}, headers=auth("anupama"))
    assert r.status_code == 200 and r.json()["mine"]["model"] == "another-model" and r.json()["mine"]["key_hint"] == "…abcd"
    with SessionLocal() as db:
        assert vault.decrypt(db.query(AiSetting).one().api_key_enc) == KEY               # unchanged
    r = client.put("/api/ai/settings/me", json={"provider": "openai", "model": "gpt-test"}, headers=auth("anupama"))
    assert r.status_code == 422                                                           # a different provider needs its own key
    r = client.put("/api/ai/settings/me", json={"provider": "openai", "model": "gpt-test", "api_key": "sk-openai-key-99999"}, headers=auth("anupama"))
    assert r.status_code == 200 and r.json()["mine"]["provider"] == "openai" and r.json()["mine"]["key_hint"] == "…9999"
    assert client.delete("/api/ai/settings/me", headers=auth("anupama")).json()["mine"] is None


def test_who_may_save_what(client, auth, clean_ai):
    assert put_me(client, "chairman", auth).status_code == 403
    assert put_me(client, "admin", auth).status_code == 403                               # the admin has no personal engine
    camp = {"provider": "gemini", "model": "m", "api_key": KEY}
    for who in ("chairman", "rajan", "anupama"):
        assert client.put("/api/ai/settings/camp", json=camp, headers=auth(who)).status_code == 403, who
        assert client.delete("/api/ai/settings/camp", headers=auth(who)).status_code == 403, who
    assert client.put("/api/ai/settings/camp", json=camp, headers=auth("admin")).status_code == 200
    # everyone can learn WHICH engine the camp provides, but only the admin sees more
    seen = client.get("/api/ai/settings", headers=auth("anupama")).json()["camp"]
    assert seen == {"provider": "gemini", "model": "m"}
    assert client.get("/api/ai/settings", headers=auth("admin")).json()["camp"]["key_hint"] == "…abcd"


def test_admin_custom_server_validation(client, auth, clean_ai):
    h = auth("admin")
    for url in ("", "localhost:11434/v1", "ftp://host/v1", "javascript:alert(1)"):
        r = client.put("/api/ai/settings/camp", json={"provider": "custom", "model": "m", "base_url": url}, headers=h)
        assert r.status_code == 422, url
    ok = client.put("/api/ai/settings/camp", json={"provider": "custom", "model": "qwen3-vl:8b", "base_url": "http://localhost:11434/v1/"}, headers=h)
    assert ok.status_code == 200 and ok.json()["camp"]["base_url"] == "http://localhost:11434/v1"   # a local model needs no key
    assert ok.json()["camp"]["has_key"] is False


# ---- which engine a person gets ---------------------------------------------------------------

def test_resolution_order_own_key_then_camp_then_offline(client, auth, clean_ai):
    eff = lambda who: client.get("/api/ai/settings", headers=auth(who)).json()["effective"]
    assert (eff("joseph")["source"], eff("joseph")["engine"]) == ("offline", "offline-baseline")
    client.put("/api/ai/settings/camp", json={"provider": "openai", "model": "gpt-camp", "api_key": "sk-camp-key-000001"}, headers=auth("admin"))
    assert (eff("joseph")["source"], eff("joseph")["engine"]) == ("camp key", "chatgpt (gpt-camp)")
    put_me(client, "joseph", auth)
    assert (eff("joseph")["source"], eff("joseph")["engine"]) == ("your key", "gemini (gemini-test-model)")
    assert eff("anupama")["source"] == "camp key"                                     # others unaffected
    client.delete("/api/ai/settings/me", headers=auth("joseph"))
    assert eff("joseph")["source"] == "camp key"
    client.delete("/api/ai/settings/camp", headers=auth("admin"))
    assert eff("joseph")["source"] == "offline"
    # the top bar endpoint tells the same story
    put_me(client, "joseph", auth)
    sysinfo = client.get("/api/system", headers=auth("joseph")).json()
    assert sysinfo["engine"] == "gemini (gemini-test-model)" and sysinfo["source"] == "your key" and sysinfo["reads_handwriting"] is True


def test_claude_key_builds_a_claude_engine(client, auth, clean_ai):
    client.put("/api/ai/settings/me", json={"provider": "claude", "api_key": "sk-ant-teacher-0000"}, headers=auth("divya"))
    assert client.get("/api/ai/settings", headers=auth("divya")).json()["effective"]["engine"] == "claude (claude-haiku-5-5)"


def test_unreadable_saved_key_gives_a_clear_message_not_a_crash(client, auth, clean_ai, monkeypatch):
    put_me(client, "anupama", auth)
    monkeypatch.setattr(config, "SECRET_KEY", "rotated")
    eff = client.get("/api/ai/settings", headers=auth("anupama")).json()["effective"]
    assert eff["engine"] is None and "enter it again" in eff["error"]
    monkeypatch.undo()


# ---- the engine is actually used, per person --------------------------------------------------

def make_handler(seen):
    """A stand-in model server that records whose key each request carried."""
    def handler(req):
        body = json.loads(req.content)
        system = body["messages"][0]["content"]
        user = body["messages"][1]["content"]
        text = user if isinstance(user, str) else "\n".join(p.get("text", "") for p in user if p["type"] == "text")
        seen.append((req.headers.get("authorization"), body["model"]))
        if "list every question" in system:
            qs = parse_questions(re.search(r"<question_paper>\n(.*)\n</question_paper>", text, re.S).group(1))
            out = {"questions": [{"number": q.number, "text": q.text, "max_marks": q.max_marks} for q in qs]}
        elif "marking rubric" in system:
            qs = [QuestionSpec(n, t, float(m)) for n, m, t in re.findall(r"Q(\S+) \[([\d.]+) marks\]: (.*)", text)]
            syl = re.search(r"<syllabus>\n(.*)\n</syllabus>", text, re.S).group(1)
            out = {"questions": [{"number": n, "criteria": c} for n, c in LocalProvider().generate_rubric(qs, syl, []).items()]}
        else:  # grading
            ids = re.findall(r"id=(\w+) \|", text)
            out = {"criteria": [{"id": i, "awarded": 0.5, "status": "partial", "evidence": "operating system", "reasoning": "r", "confidence": 0.9} for i in ids], "comment": ""}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(out)}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 1000, "completion_tokens": 200}})
    return handler


def test_each_person_uses_their_own_key_for_their_own_work(client, auth, os_subject_id, clean_ai, monkeypatch):
    seen = []
    monkeypatch.setattr(ai, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(make_handler(seen))))
    keys = {"rajan": "RAJAN-key-0000001", "anupama": "ANUPAMA-key-00001", "joseph": "JOSEPH-key-000001"}
    for who, k in keys.items():
        r = client.put("/api/ai/settings/me", json={"provider": "gemini", "model": f"model-{who}", "api_key": k,
                                                    "price_in": 1.0, "price_out": 2.0}, headers=auth(who))
        assert r.status_code == 200, r.text

    # the chief's key reads the paper and builds the rubric
    exam = approved_exam(client, auth, os_subject_id, chief="rajan")
    assert seen and all(h == f"Bearer {keys['rajan']}" and m == "model-rajan" for h, m in seen)
    assert exam["rubric_source"] == "ai" and exam["status"] == "rubric_approved"

    # each additional's key valuates their own sheet
    seen.clear()
    ids = {}
    for who, roll in (("anupama", "K-ANU"), ("joseph", "K-JOS")):
        r = client.post(f"/api/exams/{exam['id']}/sheets", data={"roll_no": roll, "typed_text": read_sample("answers_ria_good.txt")}, headers=auth(who))
        ids[who] = r.json()["id"]
    by_header = {h for h, _ in seen}
    assert by_header == {f"Bearer {keys['anupama']}", f"Bearer {keys['joseph']}"}
    for who in ("anupama", "joseph"):
        sheet = client.get(f"/api/sheets/{ids[who]}", headers=auth(who)).json()
        assert sheet["engine"] == f"gemini (model-{who})" and sheet["usage"]["calls"] == 4
        assert sheet["usage"]["cost_usd"] == pytest.approx(4 * (1000 * 1.0 + 200 * 2.0) / 1e6)    # priced with their own prices

    # the chief re-marking a question in the bubble uses the chief's key
    seen.clear()
    a = client.get(f"/api/sheets/{ids['anupama']}", headers=auth("rajan")).json()["answers"][0]
    assert client.post(f"/api/answers/{a['id']}/regrade", headers=auth("rajan")).status_code == 200
    assert {h for h, _ in seen} == {f"Bearer {keys['rajan']}"}

    # the chairperson sees the exam's AI cost: the chief's paper + rubric work AND the examiners' valuation
    ov = client.get("/api/overview/results", headers=auth("chairman")).json()
    mine = next(e for d in ov for c in d["classes"] for e in c["exams"] if e["id"] == exam["id"])
    rajan_calls = 1 + 1                     # reading the paper, building the rubric
    prep = rajan_calls * (1000 * 1.0 + 200 * 2.0) / 1e6
    sheets_cost = 2 * 4 * (1000 * 1.0 + 200 * 2.0) / 1e6
    assert mine["ai"]["cost_usd"] == pytest.approx(prep + sheets_cost + (1000 * 1.0 + 200 * 2.0) / 1e6)   # + the chief's re-mark
    stats = client.get(f"/api/exams/{exam['id']}/results", headers=auth("chairman")).json()["stats"]
    assert stats["prep_cost_usd"] == pytest.approx(prep) and stats["valuation_cost_usd"] == pytest.approx(sheets_cost + (1000 * 1.0 + 200 * 2.0) / 1e6)
    # an additional sees only their own sheet's cost, never the exam's prep cost or a colleague's
    own = client.get(f"/api/exams/{exam['id']}/results", headers=auth("anupama")).json()["stats"]
    assert own["prep_tokens"] == 0 and own["tokens"] == 5 * 1200     # her 4 calls + the chief's re-mark, recorded on the sheet it touched

    # nobody's key appears anywhere in what the API returns
    blob = "".join(client.get(p, headers=auth(w)).text for w in ("rajan", "anupama", "chairman")
                   for p in (f"/api/sheets/{ids['anupama']}", f"/api/exams/{exam['id']}", "/api/ai/settings", "/api/system", "/api/overview/results" if w == "chairman" else "/api/dashboard"))
    assert not any(k in blob for k in keys.values())


def test_no_key_falls_back_to_the_camp_default_then_to_offline(client, auth, os_subject_id, clean_ai, monkeypatch):
    seen = []
    monkeypatch.setattr(ai, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(make_handler(seen))))
    exam = approved_exam(client, auth, os_subject_id, chief="rajan")             # offline: nobody has a key yet
    assert not seen
    r = client.post(f"/api/exams/{exam['id']}/sheets", data={"roll_no": "FB-1", "typed_text": read_sample("answers_ria_good.txt")}, headers=auth("anupama"))
    assert client.get(f"/api/sheets/{r.json()['id']}", headers=auth("anupama")).json()["engine"] == "offline-baseline"
    client.put("/api/ai/settings/camp", json={"provider": "openai", "model": "gpt-camp", "api_key": "sk-camp-key-000001"}, headers=auth("admin"))
    r = client.post(f"/api/exams/{exam['id']}/sheets", data={"roll_no": "FB-2", "typed_text": read_sample("answers_ria_good.txt")}, headers=auth("joseph"))
    sheet = client.get(f"/api/sheets/{r.json()['id']}", headers=auth("joseph")).json()
    assert sheet["engine"] == "chatgpt (gpt-camp)" and {h for h, _ in seen} == {"Bearer sk-camp-key-000001"}
    # a sheet keeps the name of the engine that marked it, so switching later is visible, not silent
    assert client.get(f"/api/sheets/{client.get(f'/api/exams/{exam['id']}/sheets', headers=auth('anupama')).json()[0]['id']}", headers=auth("anupama")).json()["engine"] == "offline-baseline"


# ---- checking a key ----------------------------------------------------------------------------

def test_check_key_lists_models_and_uses_the_saved_key(client, auth, clean_ai, monkeypatch):
    calls = []
    monkeypatch.setattr(ai, "list_models", lambda provider, key, base="": (calls.append((provider, key, base)), ["m-a", "m-b"])[1])
    r = client.post("/api/ai/check", json={"provider": "gemini", "api_key": KEY}, headers=auth("anupama"))
    assert r.status_code == 200 and r.json() == {"ok": True, "models": ["m-a", "m-b"]} and calls[-1] == ("gemini", KEY, "")
    assert client.post("/api/ai/check", json={"provider": "gemini"}, headers=auth("anupama")).status_code == 422          # nothing saved, nothing typed
    put_me(client, "anupama", auth)
    client.post("/api/ai/check", json={"provider": "gemini"}, headers=auth("anupama"))
    assert calls[-1][1] == KEY                                                                                               # saved key reused
    assert client.post("/api/ai/check", json={"provider": "custom", "base_url": "http://x"}, headers=auth("anupama")).status_code == 422
    assert client.post("/api/ai/check", json={"scope": "camp", "provider": "custom", "base_url": "http://localhost:1/v1"}, headers=auth("anupama")).status_code == 403
    assert client.post("/api/ai/check", json={"scope": "camp", "provider": "custom", "base_url": "http://localhost:1/v1"}, headers=auth("admin")).status_code == 200
    monkeypatch.setattr(ai, "list_models", lambda *a, **k: (_ for _ in ()).throw(ProviderError("The AI service rejected this key.")))
    bad = client.post("/api/ai/check", json={"provider": "gemini", "api_key": KEY}, headers=auth("anupama"))
    assert bad.status_code == 422 and "rejected" in bad.json()["detail"]


def test_list_models_over_http(monkeypatch):
    seen = {}

    def handler(req):
        seen["url"], seen["auth"] = str(req.url), req.headers.get("authorization")
        return httpx.Response(200, json={"data": [{"id": "models/gemini-b"}, {"id": "gemini-a"}, {"id": "models/gemini-b"}]})

    monkeypatch.setattr(ai, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    assert ai.list_models("gemini", "K-1234567") == ["gemini-a", "gemini-b"]               # prefix stripped, de-duplicated, sorted
    assert seen["url"].endswith("/v1beta/openai/models") and seen["auth"] == "Bearer K-1234567"
    assert ai.list_models("openai", "K-1234567") == ["gemini-a", "gemini-b"] and seen["url"] == "https://api.openai.com/v1/models"
    monkeypatch.setattr(ai, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401))))
    with pytest.raises(ProviderError, match="rejected"):
        ai.list_models("openai", "K-1234567")
    monkeypatch.setattr(ai, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("x")))))
    with pytest.raises(ProviderError, match="Could not reach"):
        ai.list_models("openai", "K-1234567")


# ---- models that are picky about parameters -----------------------------------------------------

def test_newer_openai_models_get_max_completion_tokens_and_no_temperature():
    from app.ai.openai_compat import OpenAICompatProvider

    bodies = []

    def handler(req):
        b = json.loads(req.content)
        bodies.append(b)
        if "max_tokens" in b:
            return httpx.Response(400, text="Unsupported parameter: 'max_tokens' is not supported with this model. Use 'max_completion_tokens' instead.")
        if "temperature" in b:
            return httpx.Response(400, text="Unsupported value: 'temperature' does not support 0 with this model.")
        good = {"criteria": [{"id": "c1", "awarded": 1, "status": "full", "evidence": "x", "reasoning": "r", "confidence": 0.9},
                             {"id": "c2", "awarded": 1, "status": "full", "evidence": "x", "reasoning": "r", "confidence": 0.9}], "comment": ""}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(good)}, "finish_reason": "stop"}], "usage": {}})

    p = OpenAICompatProvider("https://api.openai.com/v1", "k", "gpt-new", client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda s: None)
    assert len(p.grade(Q, CRITERIA, "x").criteria) == 2
    last = bodies[-1]
    assert "max_tokens" not in last and "max_completion_tokens" in last and "temperature" not in last


def test_older_claude_models_skip_effort_and_structured_output():
    old = FakeClient({"criteria": [], "comment": ""})
    ClaudeProvider(client=old, model="claude-haiku-4-5").grade(Q, CRITERIA, "x")
    assert "effort" not in old.calls[0]["output_config"]

    class Picky(FakeClient):
        def _create(self, **kw):
            if "output_config" in kw:
                raise anthropic.BadRequestError("no structured output", response=httpx.Response(400, request=httpx.Request("POST", "http://x")), body=None)
            return super()._create(**kw)

    p = Picky({"criteria": [{"id": "c1", "awarded": 1, "status": "full", "evidence": "e", "reasoning": "r", "confidence": 0.9}], "comment": ""})
    p.messages.create = p._create
    ClaudeProvider(client=p, model="claude-3-5-haiku-latest").grade(Q, CRITERIA, "x")
    retry = p.calls[-1]
    assert "output_config" not in retry and "JSON Schema" in retry["system"]            # asked for JSON in the prompt instead
