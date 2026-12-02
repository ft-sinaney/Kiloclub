"""Safe to share: seeding with your own password, warnings about defaults, and slowing down password guessing."""
import logging
import os
import subprocess
import sys
import tempfile
import time

from app import main
from app.routers import auth as auth_router
from tests.conftest import DEMO_PASSWORD


def test_repeated_wrong_passwords_lock_the_account_for_a_while(client, monkeypatch):
    auth_router._fails.clear()
    bad = {"email": "hari@cograde.test", "password": "wrong-password"}
    codes = [client.post("/api/auth/login", json=bad).status_code for _ in range(7)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429, 429]
    # even the right password is refused while locked
    assert client.post("/api/auth/login", json={"email": "hari@cograde.test", "password": DEMO_PASSWORD}).status_code == 429
    # other accounts are unaffected
    assert client.post("/api/auth/login", json={"email": "divya@cograde.test", "password": DEMO_PASSWORD}).status_code == 200
    # the lock ends after the window
    real = time.time
    monkeypatch.setattr(auth_router.time, "time", lambda: real() + auth_router.WINDOW + 5)
    assert client.post("/api/auth/login", json={"email": "hari@cograde.test", "password": DEMO_PASSWORD}).status_code == 200
    monkeypatch.undo()
    auth_router._fails.clear()


def test_a_successful_sign_in_clears_earlier_mistakes(client):
    auth_router._fails.clear()
    for _ in range(3):
        client.post("/api/auth/login", json={"email": "nisha@cograde.test", "password": "nope-nope"})
    assert client.post("/api/auth/login", json={"email": "nisha@cograde.test", "password": DEMO_PASSWORD}).status_code == 200
    for _ in range(4):
        assert client.post("/api/auth/login", json={"email": "nisha@cograde.test", "password": "nope-nope"}).status_code == 401
    auth_router._fails.clear()


def test_startup_warns_about_the_default_password_and_secrets(caplog):
    with caplog.at_level(logging.WARNING):
        warnings = main.startup_warnings()
    joined = " ".join(warnings)
    assert "default password" in joined and "COGRADE_JWT_SECRET" in joined and "COGRADE_SECRET_KEY" in joined


def test_seed_accepts_your_own_password_and_the_default_is_flagged():
    env = {**os.environ, "COGRADE_DATA_DIR": tempfile.mkdtemp(prefix="cograde-seed-"), "COGRADE_AI": "local"}
    env.pop("COGRADE_DATABASE_URL", None)
    cwd = os.path.dirname(os.path.dirname(__file__))
    run = lambda *a: subprocess.run([sys.executable, "-m", "app.seed", "--reset", *a], env=env, capture_output=True, text=True, cwd=cwd)
    custom = run("--password", "a-long-private-password")
    assert custom.returncode == 0 and "the password you gave" in custom.stdout and "a-long-private-password" not in custom.stdout
    check = subprocess.run([sys.executable, "-c", "from app.main import startup_warnings; print('|'.join(startup_warnings()))"], env=env, capture_output=True, text=True, cwd=cwd)
    assert "default password" not in check.stdout                                    # no longer the public default
    assert run("--password", "short").returncode != 0                               # too short is refused
    default = run()
    assert "public default" in default.stdout and "--password" in default.stdout    # the default tells you what to do before going online
