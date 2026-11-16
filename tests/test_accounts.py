"""Account lifecycle and adversarial regression tests, isolated from real mail/DBs."""

import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import login
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from backend import account_mail
from backend.api import app
from backend.auth import token_hash
from backend.config import settings
from backend.db import Session
from backend.models import AccountEmail, AccountToken, User


@pytest.fixture
def mail(monkeypatch):
    for key, value in dict(
        mail_backend="smtp",
        smtp_host="127.0.0.1",
        smtp_port=1025,
        smtp_security="none",
        account_token_secret="test-only-" + "a" * 48,
        public_app_url="http://localhost:5173",
        email_verification_required=True,
    ).items():
        monkeypatch.setattr(settings, key, value)
    sent = []
    monkeypatch.setattr(
        account_mail,
        "send_message",
        lambda recipient, purpose, token: sent.append((recipient, purpose, token)),
    )
    return sent


def signup(client, **extra):
    return client.post(
        "/api/auth/register",
        json=dict(
            email="new@example.test", name="New Author", password="OriginalPassword42!", **extra
        ),
    )


def deliver(mail):
    account_mail.deliver_pending()
    assert mail
    return mail[-1][2]


def expire_cooldown():
    with Session() as db:
        db.execute(update(AccountToken).values(created=time.time() - 120))
        db.commit()


def test_signup_verify_login_single_use_and_secret_not_stored(mail, client):
    r = signup(client, role="admin")
    assert r.status_code == 201 and r.json()["verification_required"] is True
    assert "ss_session" not in r.cookies and "token" not in r.text
    assert client.get("/api/auth/me").status_code == 401
    assert (
        client.post(
            "/api/auth/login", json={"email": "new@example.test", "password": "OriginalPassword42!"}
        ).status_code
        == 403
    )
    raw = deliver(mail)
    with Session() as db:
        user = db.scalar(select(User).where(User.email == "new@example.test"))
        assert user.role == "author" and not user.email_verified
        token = db.get(AccountToken, token_hash(raw))
        assert token and raw not in json.dumps({"hash": token.token_hash, "nonce": token.nonce})
        assert len(list(db.scalars(select(AccountEmail)))) == 1
    assert client.post("/api/auth/verify-email", json={"token": raw}).status_code == 200
    assert (
        client.get("/api/auth/me").status_code == 401
    )  # Verification never authenticates a session.
    assert client.post("/api/auth/verify-email", json={"token": raw}).status_code == 400
    assert (
        client.post(
            "/api/auth/login", json={"email": "NEW@example.test", "password": "OriginalPassword42!"}
        ).json()["role"]
        == "author"
    )


def test_resend_and_registration_do_not_disclose_existing_accounts(mail, client):
    existing = signup(client)
    unknown = client.post(
        "/api/auth/register",
        json={
            "email": "another@example.test",
            "name": "Another",
            "password": "OriginalPassword42!",
        },
    )
    duplicate = signup(client)
    assert existing.json() == duplicate.json() == unknown.json()
    known = client.post("/api/auth/resend-verification", json={"email": "new@example.test"})
    absent = client.post("/api/auth/resend-verification", json={"email": "absent@example.test"})
    assert known.status_code == absent.status_code == 202 and known.json() == absent.json()
    with Session() as db:
        assert (
            len(list(db.scalars(select(AccountToken)))) == 2
        )  # Cooldown prevented duplicate mail.


def test_reset_revokes_sessions_tokens_and_requires_login(mail, client):
    login(client)
    with TestClient(app) as second:
        login(second)
        known = client.post("/api/auth/forgot-password", json={"email": "author@test.local"})
        absent = client.post("/api/auth/forgot-password", json={"email": "absent@test.local"})
        assert known.status_code == absent.status_code == 202 and known.json() == absent.json()
        raw = deliver(mail)
        assert client.post("/api/auth/verify-email", json={"token": raw}).status_code == 400
        r = client.post(
            "/api/auth/reset-password", json={"token": raw, "new_password": "ChangedPassword42!"}
        )
        assert r.status_code == 200
        assert (
            client.get("/api/auth/me").status_code == second.get("/api/auth/me").status_code == 401
        )
        assert (
            client.post(
                "/api/auth/reset-password", json={"token": raw, "new_password": "HackedPassword42!"}
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/auth/login", json={"email": "author@test.local", "password": "TestingPass42!"}
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/auth/login",
                json={"email": "author@test.local", "password": "ChangedPassword42!"},
            ).status_code
            == 200
        )


def test_expired_and_wrong_purpose_tokens_cannot_change_password(mail, client):
    signup(client)
    raw = deliver(mail)
    assert (
        client.post(
            "/api/auth/reset-password", json={"token": raw, "new_password": "ChangedPassword42!"}
        ).status_code
        == 400
    )
    with Session() as db:
        db.execute(update(AccountToken).values(expires=time.time() - 1))
        db.commit()
    assert client.post("/api/auth/verify-email", json={"token": raw}).status_code == 400
    assert client.post("/api/auth/verify-email", json={"token": "x" * 43}).status_code == 400


def test_change_password_requires_current_password_and_revokes_pending_reset(mail, client):
    login(client)
    client.post("/api/auth/forgot-password", json={"email": "author@test.local"})
    raw = deliver(mail)
    assert (
        client.post(
            "/api/auth/change-password",
            json={"current_password": "wrong", "new_password": "ChangedPassword42!"},
        ).status_code
        == 400
    )
    assert client.get("/api/auth/me").status_code == 200
    assert (
        client.post(
            "/api/auth/change-password",
            json={"current_password": "TestingPass42!", "new_password": "ChangedPassword42!"},
        ).status_code
        == 200
    )
    assert client.get("/api/auth/me").status_code == 401
    assert (
        client.post(
            "/api/auth/reset-password", json={"token": raw, "new_password": "RecoveredPassword42!"}
        ).status_code
        == 400
    )


def test_session_management_is_private_and_can_revoke_current_and_others(client):
    login(client)
    with TestClient(app) as other, TestClient(app) as stranger:
        login(other)
        login(stranger, "other@test.local")
        sessions = client.get("/api/auth/sessions").json()
        assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
        assert all("token_hash" not in s and len(s["id"]) == 36 for s in sessions)
        target = next(s["id"] for s in sessions if not s["current"])
        assert stranger.post(f"/api/auth/sessions/{target}/revoke").status_code == 404
        assert other.get("/api/auth/me").status_code == 200
        assert client.post("/api/auth/sessions/revoke-others").status_code == 200
        assert other.get("/api/auth/me").status_code == 401
        current = client.get("/api/auth/sessions").json()[0]["id"]
        assert client.post(f"/api/auth/sessions/{current}/revoke").json()["current_revoked"] is True
        assert client.get("/api/auth/me").status_code == 401
    login(client)
    assert client.post("/api/auth/sessions/revoke-all").status_code == 200
    assert client.get("/api/auth/sessions").status_code == 401


def test_reset_single_winner_under_concurrency(mail, client):
    client.post("/api/auth/forgot-password", json={"email": "author@test.local"})
    raw = deliver(mail)
    barrier = threading.Barrier(2)

    def reset(password):
        with TestClient(app) as c:
            barrier.wait(timeout=10)
            return c.post(
                "/api/auth/reset-password", json={"token": raw, "new_password": password}
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(reset, ["FirstPassword42!", "SecondPassword42!"]))
    assert sorted(results) == [200, 400]


def test_smtp_failure_retries_without_logging_addresses_or_tokens(
    mail, client, monkeypatch, caplog
):
    signup(client)

    def failing(*args):
        raise RuntimeError("password/token/address should never appear in logs")

    monkeypatch.setattr(account_mail, "send_message", failing)
    account_mail.deliver_pending()
    with Session() as db:
        job = db.scalar(select(AccountEmail))
        assert job.status == "PENDING" and job.attempts == 1 and job.error == "SMTP_DELIVERY_FAILED"
        assert job.lease is None and job.next_attempt > time.time()
        db.execute(update(AccountEmail).values(next_attempt=0))
        db.commit()
    assert "new@example.test" not in caplog.text and "password/token/address" not in caplog.text
    monkeypatch.setattr(account_mail, "send_message", lambda *args: mail.append(args))
    account_mail.deliver_pending()
    assert len(mail) == 1
    with Session() as db:
        assert db.scalar(select(AccountEmail)).status == "SENT"
    account_mail.deliver_pending()
    assert len(mail) == 1


def test_resend_keeps_old_link_valid_and_cancels_stale_email(mail, client):
    signup(client)
    raw = deliver(mail)
    expire_cooldown()
    client.post("/api/auth/resend-verification", json={"email": "new@example.test"})
    assert client.post("/api/auth/verify-email", json={"token": raw}).status_code == 200
    account_mail.deliver_pending()
    assert len(mail) == 1  # New email was superseded by successful verification.
    with Session() as db:
        assert db.scalar(select(AccountEmail).where(AccountEmail.status == "CANCELLED"))


def test_mailer_recovers_expired_lease_and_terminal_crash(mail, client):
    signup(client)
    with Session() as db:
        db.execute(
            update(AccountEmail).values(
                attempts=1, lease="dead-worker", lease_until=time.time() - 1
            )
        )
        db.commit()
    deliver(mail)
    assert len(mail) == 1
    expire_cooldown()
    client.post("/api/auth/resend-verification", json={"email": "new@example.test"})
    with Session() as db:
        db.execute(
            update(AccountEmail)
            .where(AccountEmail.status == "PENDING")
            .values(attempts=5, lease="dead-worker", lease_until=time.time() - 1)
        )
        db.commit()
    account_mail.deliver_pending()
    with Session() as db:
        assert (
            db.scalar(select(AccountEmail).where(AccountEmail.status == "FAILED")).error
            == "DELIVERY_LEASE_EXPIRED"
        )
    assert len(mail) == 1


def test_token_secret_rotation_fails_closed_for_queued_mail(mail, client, monkeypatch):
    signup(client)
    monkeypatch.setattr(settings, "account_token_secret", "different-server-secret-" + "b" * 40)
    account_mail.deliver_pending()
    assert mail == []
    with Session() as db:
        assert db.scalar(select(AccountEmail)).error == "TOKEN_SECRET_CHANGED"


@pytest.mark.parametrize(
    "field,value",
    [
        ("smtp_security", "none"),
        ("public_app_url", "http://example.test"),
        ("account_token_secret", "short"),
    ],
)
def test_production_mail_rejects_unsafe_configuration(mail, monkeypatch, field, value):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "public_app_url", "https://example.test")
    monkeypatch.setattr(settings, "allowed_origins", "https://example.test")
    monkeypatch.setattr(settings, "smtp_security", "starttls")
    monkeypatch.setattr(settings, field, value)
    with pytest.raises(RuntimeError):
        account_mail.validate_settings()


def test_pre_registered_email_can_recover_without_adopting_attackers_password(mail, client):
    signup(client)
    expire_cooldown()
    client.post("/api/auth/forgot-password", json={"email": "new@example.test"})
    deliver(mail)
    reset = next(raw for _, purpose, raw in mail if purpose == "reset")
    assert (
        client.post(
            "/api/auth/reset-password", json={"token": reset, "new_password": "OwnerPassword42!"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/auth/login", json={"email": "new@example.test", "password": "OriginalPassword42!"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/login", json={"email": "new@example.test", "password": "OwnerPassword42!"}
        ).status_code
        == 200
    )


@pytest.mark.parametrize(
    "email", ["a\r\nBcc:b@x.test", "a..b@example.test", "a@", ".a@example.test"]
)
def test_malformed_email_rejected(client, email):
    assert (
        client.post(
            "/api/auth/register",
            json={"email": email, "name": "New Author", "password": "OriginalPassword42!"},
        ).status_code
        == 422
    )


def test_mail_disabled_recovery_fails_clearly_for_all_addresses(client):
    for email in ["author@test.local", "absent@test.local"]:
        assert client.post("/api/auth/forgot-password", json={"email": email}).status_code == 503


def test_public_production_settings_require_verified_tls_mail(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "registration_enabled", True)
    monkeypatch.setattr(settings, "email_verification_required", False)
    with pytest.raises(RuntimeError, match="requires email verification"):
        account_mail.validate_settings()


def test_password_cli_invalidates_recovery_links(mail, client, monkeypatch):
    import sys

    from backend import manage_user

    client.post("/api/auth/forgot-password", json={"email": "author@test.local"})
    raw = deliver(mail)
    monkeypatch.setattr(manage_user.getpass, "getpass", lambda _: "AdminRotatedPassword42!")
    monkeypatch.setattr(sys, "argv", ["manage_user", "password", "--email", "author@test.local"])
    manage_user.main()
    assert (
        client.post(
            "/api/auth/reset-password", json={"token": raw, "new_password": "ChangedPassword42!"}
        ).status_code
        == 400
    )


def test_legacy_hash_login_is_upgraded_without_changing_password(client):
    salt = "a" * 32
    legacy = (
        salt + ":" + hashlib.pbkdf2_hmac("sha256", b"TestingPass42!", salt.encode(), 260000).hex()
    )
    with Session() as db:
        user = db.scalar(select(User).where(User.email == "author@test.local"))
        user.password_hash = legacy
        db.commit()
    login(client)
    with Session() as db:
        user = db.scalar(select(User).where(User.email == "author@test.local"))
        assert user.password_hash.startswith("pbkdf2_sha256$600000$")
    login(client)
