"""Regression tests for registration and login, without email dependencies."""

import hashlib

import pytest
from conftest import login
from sqlalchemy import select

from backend.api import app
from backend.auth import verify_password
from backend.config import settings
from backend.db import Session
from backend.models import AccountEmail, AccountToken, User


def signup(client, **extra):
    data = dict(email="new@example.test", name="New Author", password="OriginalPassword42!")
    data.update(extra)
    return client.post("/api/auth/register", json=data)


def test_signup_immediately_authenticates_author_without_email(client):
    response = signup(client, role="admin")
    assert response.status_code == 201
    assert response.json()["role"] == "author"
    assert "verification_required" not in response.json()
    assert "ss_session" in response.cookies
    assert "HttpOnly" in response.headers["set-cookie"]
    assert client.get("/api/auth/me").json()["email"] == "new@example.test"
    with Session() as db:
        user = db.scalar(select(User).where(User.email == "new@example.test"))
        assert user.password_hash != "OriginalPassword42!"
        assert verify_password("OriginalPassword42!", user.password_hash)
        assert db.scalar(select(AccountToken)) is None
        assert db.scalar(select(AccountEmail)) is None
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    assert (
        client.post(
            "/api/auth/login", json={"email": "NEW@example.test", "password": "OriginalPassword42!"}
        ).status_code
        == 200
    )


def test_duplicate_signup_cannot_change_existing_password_or_role(client):
    assert signup(client).status_code == 201
    duplicate = signup(
        client, email="NEW@example.test", password="DifferentPassword42!", role="admin"
    )
    assert duplicate.status_code == 409
    client.post("/api/auth/logout")
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "new@example.test", "password": "DifferentPassword42!"},
        ).status_code
        == 401
    )
    result = client.post(
        "/api/auth/login", json={"email": "new@example.test", "password": "OriginalPassword42!"}
    )
    assert result.status_code == 200 and result.json()["role"] == "author"


def test_existing_unverified_account_can_login(client):
    with Session() as db:
        user = db.scalar(select(User).where(User.email == "author@test.local"))
        user.email_verified = False
        db.commit()
    assert login(client)["role"] == "author"
    assert client.get("/api/auth/me").status_code == 200
    assert client.get("/api/comments/mine").status_code == 200
    response = client.post(
        "/api/comments",
        json={"text": "Thank you for sharing this thoughtful perspective."},
        headers={"Idempotency-Key": "legacy-unverified-comment"},
    )
    assert response.status_code == 201
    comment_id = response.json()["id"]
    assert client.post(f"/api/comments/{comment_id}/like").status_code == 200
    comment = next(row for row in client.get("/api/comments").json() if row["id"] == comment_id)
    assert comment["liked_by_me"] is True


def test_bad_credentials_do_not_authenticate_or_disclose_account(client):
    known = client.post("/api/auth/login", json={"email": "author@test.local", "password": "wrong"})
    absent = client.post(
        "/api/auth/login", json={"email": "absent@test.local", "password": "wrong"}
    )
    assert known.status_code == absent.status_code == 401
    assert known.json() == absent.json()
    assert client.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize(
    "email", ["a\r\nBcc:b@x.test", "a..b@example.test", "a@", ".a@example.test"]
)
def test_malformed_email_rejected(client, email):
    assert signup(client, email=email).status_code == 422


def test_registration_can_be_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "registration_enabled", False)
    assert signup(client).status_code == 403
    assert login(client)["role"] == "author"


def test_removed_account_flows_are_not_exposed(client):
    paths = app.openapi()["paths"]
    assert not any(
        path in paths
        for path in [
            "/api/auth/verify-email",
            "/api/auth/resend-verification",
            "/api/auth/forgot-password",
            "/api/auth/reset-password",
            "/api/auth/change-password",
            "/api/auth/sessions",
        ]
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
