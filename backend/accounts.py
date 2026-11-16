"""Account lifecycle: verified public signup, recovery, password and sessions."""

import re
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from .account_mail import email_enabled, queue_email
from .auth import current_user, password_hash, token_hash, verify_password
from .config import settings
from .db import get_db
from .models import AccountToken, Audit, LoginSession, User
from .schemas import (
    AccountEmailRequest,
    AccountTokenRequest,
    ChangePassword,
    Login,
    Register,
    ResetPassword,
)

router = APIRouter(prefix="/api/auth", tags=["accounts"])
GENERIC_EMAIL = {
    "message": "Nếu tài khoản phù hợp, email hướng dẫn sẽ được gửi. Vui lòng kiểm tra cả thư rác và chờ ít nhất một phút trước khi gửi lại."
}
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
        "email_verified": user.email_verified,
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


def invalidate_tokens(db, user_id):
    db.execute(
        update(AccountToken)
        .where(AccountToken.user_id == user_id, AccountToken.used_at.is_(None))
        .values(used_at=time.time())
    )


def account_event(db, user, event):
    # Record the operation, never email links, passwords, session hashes or SMTP data.
    db.add(Audit(actor_id=user.id, event=event, object_id=user.id, details={}))


@router.post("/register", status_code=201)
def register(data: Register, request: Request, response: Response, db=Depends(get_db)):
    if not settings.registration_enabled:
        raise HTTPException(403, "Đăng ký công khai hiện đang tắt.")
    email = normalize_email(data.email)
    encoded = password_hash(data.password)  # Same expensive operation for existing/new accounts.
    existing = db.scalar(select(User).where(User.email == email))
    if existing:
        if not settings.email_verification_required:
            raise HTTPException(409, "Email đã được sử dụng.")
        user = lock_user(db, existing.id)
        if not user.email_verified:
            queue_email(db, user, "verify")
        db.commit()
        return {**GENERIC_EMAIL, "verification_required": True}
    user = User(
        email=email,
        name=data.name,
        password_hash=encoded,
        role="author",
        email_verified=not settings.email_verification_required,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if settings.email_verification_required:
            return {**GENERIC_EMAIL, "verification_required": True}
        raise HTTPException(409, "Email đã được sử dụng.")
    if settings.email_verification_required:
        queue_email(db, user, "verify")
        db.commit()
        return {**GENERIC_EMAIL, "verification_required": True}
    return login_cookie(response, db, user, request)


@router.post("/login")
def login(data: Login, request: Request, response: Response, db=Depends(get_db)):
    email = normalize_email(data.email)
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(data.password, user.password_hash if user else DUMMY_HASH) or not user:
        raise HTTPException(401, "Email hoặc mật khẩu không đúng.")
    # Serialize creation of sessions with reset/change/revoke-all transactions.
    user = lock_user(db, user.id)
    if not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "Email hoặc mật khẩu không đúng.")
    if not user.email_verified:
        raise HTTPException(
            403,
            "Email chưa được xác minh. Vui lòng kiểm tra hộp thư hoặc gửi lại liên kết xác minh.",
        )
    if not user.password_hash.startswith("pbkdf2_sha256$"):
        user.password_hash = password_hash(data.password)
    return login_cookie(response, db, user, request)


@router.post("/logout")
def logout(request: Request, response: Response, db=Depends(get_db)):
    db.execute(
        delete(LoginSession).where(
            LoginSession.token_hash == token_hash(request.cookies.get("ss_session", ""))
        )
    )
    db.commit()
    clear_cookie(response)
    return {"ok": True}


@router.get("/me")
def me(user=Depends(current_user)):
    return public_user(user)


def request_email(data, purpose, db):
    if not email_enabled():
        raise HTTPException(503, "Gửi email chưa khả dụng. Vui lòng liên hệ quản trị viên.")
    email = normalize_email(data.email)
    user = db.scalar(select(User).where(User.email == email))
    if user:
        user = lock_user(db, user.id)
        if purpose == "reset" or not user.email_verified:
            queue_email(db, user, purpose)
        db.commit()
    return GENERIC_EMAIL


@router.post("/forgot-password", status_code=202)
def forgot_password(data: AccountEmailRequest, db=Depends(get_db)):
    return request_email(data, "reset", db)


@router.post("/resend-verification", status_code=202)
def resend_verification(data: AccountEmailRequest, db=Depends(get_db)):
    return request_email(data, "verify", db)


def consume_token(db, raw, purpose):
    hashed = token_hash(raw)
    token = db.get(AccountToken, hashed)
    if not token or token.purpose != purpose:
        raise HTTPException(
            400, "Liên kết không hợp lệ hoặc đã hết hạn. Vui lòng yêu cầu liên kết mới."
        )
    user = lock_user(db, token.user_id)
    now = time.time()
    changed = db.execute(
        update(AccountToken)
        .where(
            AccountToken.token_hash == hashed,
            AccountToken.purpose == purpose,
            AccountToken.used_at.is_(None),
            AccountToken.expires > now,
        )
        .values(used_at=now)
    ).rowcount
    if not changed:
        raise HTTPException(
            400, "Liên kết không hợp lệ hoặc đã hết hạn. Vui lòng yêu cầu liên kết mới."
        )
    return user


@router.post("/verify-email")
def verify_email(data: AccountTokenRequest, db=Depends(get_db)):
    user = consume_token(db, data.token, "verify")
    user.email_verified = True
    account_event(db, user, "ACCOUNT_EMAIL_VERIFIED")
    db.execute(
        update(AccountToken)
        .where(
            AccountToken.user_id == user.id,
            AccountToken.purpose == "verify",
            AccountToken.used_at.is_(None),
        )
        .values(used_at=time.time())
    )
    db.commit()
    # No automatic login, including for a pre-registered address/password.
    return {"message": "Email đã được xác minh. Bạn có thể đăng nhập."}


@router.post("/reset-password")
def reset_password(data: ResetPassword, response: Response, db=Depends(get_db)):
    user = consume_token(db, data.token, "reset")
    user.password_hash = password_hash(data.new_password)
    user.email_verified = True  # The single-use emailed token proves address ownership.
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    invalidate_tokens(db, user.id)
    account_event(db, user, "ACCOUNT_PASSWORD_RESET")
    db.commit()
    clear_cookie(response)
    return {"message": "Đã đặt lại mật khẩu và đăng xuất tất cả thiết bị. Vui lòng đăng nhập lại."}


@router.post("/change-password")
def change_password(
    data: ChangePassword, response: Response, user=Depends(current_user), db=Depends(get_db)
):
    user = lock_user(db, user.id)
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Mật khẩu hiện tại không đúng.")
    if data.new_password == data.current_password:
        raise HTTPException(422, "Mật khẩu mới phải khác mật khẩu hiện tại.")
    user.password_hash = password_hash(data.new_password)
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    invalidate_tokens(db, user.id)
    account_event(db, user, "ACCOUNT_PASSWORD_CHANGED")
    db.commit()
    clear_cookie(response)
    return {"message": "Đã đổi mật khẩu và đăng xuất tất cả thiết bị. Vui lòng đăng nhập lại."}


@router.get("/sessions")
def sessions(request: Request, user=Depends(current_user), db=Depends(get_db)):
    current = token_hash(request.cookies.get("ss_session", ""))
    return [
        {
            "id": s.id,
            "device": s.device or "Thiết bị chưa xác định",
            "created": s.created,
            "expires": s.expires,
            "current": s.token_hash == current,
        }
        for s in db.scalars(
            select(LoginSession)
            .where(LoginSession.user_id == user.id, LoginSession.expires > time.time())
            .order_by(LoginSession.created.desc())
            .limit(50)
        )
    ]


@router.post("/sessions/revoke-others")
def revoke_others(request: Request, user=Depends(current_user), db=Depends(get_db)):
    lock_user(db, user.id)
    current = token_hash(request.cookies.get("ss_session", ""))
    db.execute(
        delete(LoginSession).where(
            LoginSession.user_id == user.id, LoginSession.token_hash != current
        )
    )
    account_event(db, user, "ACCOUNT_OTHER_SESSIONS_REVOKED")
    db.commit()
    return {"message": "Đã đăng xuất các thiết bị khác."}


@router.post("/sessions/revoke-all")
def revoke_all(response: Response, user=Depends(current_user), db=Depends(get_db)):
    lock_user(db, user.id)
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    account_event(db, user, "ACCOUNT_ALL_SESSIONS_REVOKED")
    db.commit()
    clear_cookie(response)
    return {"message": "Đã đăng xuất tất cả thiết bị."}


@router.post("/sessions/{session_id}/revoke")
def revoke_session(
    session_id: str,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db=Depends(get_db),
):
    lock_user(db, user.id)
    session = db.scalar(
        select(LoginSession).where(LoginSession.id == session_id, LoginSession.user_id == user.id)
    )
    if not session:
        raise HTTPException(404, "Không tìm thấy phiên đăng nhập.")
    current = session.token_hash == token_hash(request.cookies.get("ss_session", ""))
    db.delete(session)
    account_event(db, user, "ACCOUNT_SESSION_REVOKED")
    db.commit()
    if current:
        clear_cookie(response)
    return {"message": "Đã đăng xuất thiết bị.", "current_revoked": current}
