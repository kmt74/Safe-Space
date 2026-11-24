"""Registration, login and cookie session authentication."""

import re
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from .auth import current_user, password_hash, token_hash, verify_password
from .config import settings
from .db import get_db
from .models import LoginSession, User
from .responses import OkResponse, UserResponse
from .schemas import Login, Register

router = APIRouter(prefix="/api/auth", tags=["accounts"])
DUMMY_HASH = password_hash("not-a-real-account-password")


def normalize_email(value):
    email = value.strip().lower()
    if not re.fullmatch(
        r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+",
        email,
    ):
        raise HTTPException(422, "Email không hợp lệ.")
    local, _ = email.split("@")
    if local.startswith(".") or local.endswith(".") or ".." in local:
        raise HTTPException(422, "Email không hợp lệ.")
    return email


def lock_user(db, user_id):
    # A write, rather than SELECT FOR UPDATE alone, also serializes SQLite.
    db.execute(update(User).where(User.id == user_id).values(password_hash=User.password_hash))
    user = db.get(User, user_id)
    db.refresh(user)
    return user


def public_user(user):
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
    }


def login_cookie(response, db, user, request):
    raw = secrets.token_urlsafe(40)
    now = time.time()
    db.execute(
        delete(LoginSession).where(LoginSession.user_id == user.id, LoginSession.expires <= now)
    )
    db.add(
        LoginSession(
            token_hash=token_hash(raw),
            user_id=user.id,
            expires=now + 86400,
            device=request.headers.get("user-agent", "")[:200],
        )
    )
    db.commit()
    response.set_cookie(
        "ss_session",
        raw,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=86400,
        path="/api",
    )
    return public_user(user)


def clear_cookie(response):
    response.delete_cookie(
        "ss_session", path="/api", secure=settings.cookie_secure, httponly=True, samesite="lax"
    )


@router.post("/register", status_code=201, response_model=UserResponse)
def register(data: Register, request: Request, response: Response, db=Depends(get_db)):
    if not settings.registration_enabled:
        raise HTTPException(403, "Đăng ký công khai hiện đang tắt.")
    email = normalize_email(data.email)
    encoded = password_hash(data.password)  # Same expensive operation for existing/new accounts.
    existing = db.scalar(select(User).where(User.email == email))
    if existing:
        raise HTTPException(409, "Email đã được sử dụng.")
    user = User(
        email=email,
        name=data.name,
        password_hash=encoded,
        role="author",
        email_verified=True,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Email đã được sử dụng.")
    return login_cookie(response, db, user, request)


@router.post("/login", response_model=UserResponse)
def login(data: Login, request: Request, response: Response, db=Depends(get_db)):
    email = normalize_email(data.email)
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(data.password, user.password_hash if user else DUMMY_HASH) or not user:
        raise HTTPException(401, "Email hoặc mật khẩu không đúng.")
    # Serialize login and legacy password-hash upgrades for this account.
    user = lock_user(db, user.id)
    if not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "Email hoặc mật khẩu không đúng.")
    if not user.password_hash.startswith("pbkdf2_sha256$"):
        user.password_hash = password_hash(data.password)
    return login_cookie(response, db, user, request)


@router.post("/logout", response_model=OkResponse)
def logout(request: Request, response: Response, db=Depends(get_db)):
    db.execute(
        delete(LoginSession).where(
            LoginSession.token_hash == token_hash(request.cookies.get("ss_session", ""))
        )
    )
    db.commit()
    clear_cookie(response)
    return {"ok": True}


@router.get("/me", response_model=UserResponse)
def me(user=Depends(current_user)):
    return public_user(user)
