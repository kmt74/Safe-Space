import hashlib
import hmac
import secrets
import time

from fastapi import Depends, HTTPException, Request

from .config import settings
from .db import get_db
from .guardrails import GuardUnavailable, ResourceBusy, take
from .models import LoginSession, User
from .telemetry import emit, span


def password_hash(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 600000).hex()
    return "pbkdf2_sha256$600000$" + salt + "$" + digest


def verify_password(password, encoded):
    try:
        if encoded.startswith("pbkdf2_sha256$"):
            _, rounds, salt, digest = encoded.split("$")
            iterations = int(rounds)
            if not 600000 <= iterations <= 2000000:
                return False
        else:
            salt, digest = encoded.split(":")
            iterations = 260000  # Backward-compatible legacy hashes.
        return hmac.compare_digest(
            digest,
            hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations).hex(),
        )
    except (ValueError, AttributeError, TypeError):
        return False


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def current_user(request: Request, db=Depends(get_db)):
    with span("auth"):
        session = db.get(LoginSession, token_hash(request.cookies.get("ss_session", "")))
        if not session or session.expires < time.time():
            raise HTTPException(401, "Vui lòng đăng nhập.")
        user = db.get(User, session.user_id)
        if not user:
            raise HTTPException(401, "Vui lòng đăng nhập.")
    if request.method in ("POST", "PUT", "DELETE", "PATCH"):
        # Route templates bound cardinality; multiple sessions cannot reset an account quota.
        route = getattr(request.scope.get("route"), "path", "unknown")
        try:
            take("write:account:" + user.id + ":" + route, settings.write_account_per_minute, 60)
        except ResourceBusy as exc:
            emit("limiter", outcome="rejected", reason="account_limit", route=route)
            raise HTTPException(
                429,
                "Tài khoản thao tác quá nhanh. Vui lòng thử lại sau.",
                headers={"Retry-After": str(exc.retry_after)},
            ) from None
        except GuardUnavailable:
            emit("limiter", outcome="unavailable", reason="guard_unavailable", route=route)
            raise HTTPException(
                503, "Bộ giới hạn tài nguyên đang gián đoạn. Vui lòng thử lại."
            ) from None
    return user


def moderator(user=Depends(current_user)):
    if user.role not in ("moderator", "admin"):
        raise HTTPException(403, "Chỉ moderator hoặc admin được truy cập.")
    return user


def admin(user=Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(403, "Chỉ admin được truy cập.")
    return user


def current_user_optional(request: Request, db=Depends(get_db)):
    tok = request.cookies.get("ss_session")
    if not tok:
        return None
    session = db.get(LoginSession, token_hash(tok))
    if not session or session.expires < time.time():
        return None
    user = db.get(User, session.user_id)
    return user
