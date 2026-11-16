"""Durable account email delivery. No raw link tokens are stored or logged.

Tokens are HMACs of random nonces using a server-only secret. The DB stores a
nonce and token hash; reading the DB alone cannot reconstruct the emailed link.
SMTP can deliver twice if the process dies after sending: the link stays single-use.
"""

import base64
import hashlib
import hmac
import logging
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import parseaddr
from urllib.parse import urlsplit

from sqlalchemy import select, update

from .auth import token_hash
from .config import settings
from .db import Session
from .models import AccountEmail, AccountToken, User, uid

log = logging.getLogger(__name__)


def email_enabled():
    return settings.mail_backend == "smtp"


def validate_settings():
    if settings.mail_backend not in ("disabled", "smtp"):
        raise RuntimeError("MAIL_BACKEND must be disabled or smtp")
    if settings.email_verification_required and not email_enabled():
        raise RuntimeError("Email verification requires SMTP delivery")
    if (
        settings.app_env == "production"
        and settings.registration_enabled
        and not settings.email_verification_required
    ):
        raise RuntimeError("Public production registration requires email verification")
    if not email_enabled():
        return
    url = urlsplit(settings.public_app_url)
    if (
        url.scheme not in ("http", "https")
        or not url.hostname
        or url.username
        or url.password
        or url.query
        or url.fragment
        or url.path not in ("", "/")
    ):
        raise RuntimeError("PUBLIC_APP_URL must be a fixed HTTP(S) origin")
    if (
        len(settings.account_token_secret) < 32
        or settings.account_token_secret.startswith(("replace-", "your-"))
        or not settings.smtp_host
        or not 1 <= settings.smtp_port <= 65535
        or settings.smtp_security not in ("starttls", "tls", "none")
        or "@" not in parseaddr(settings.smtp_from)[1]
        or "\n" in settings.smtp_from
        or "\r" in settings.smtp_from
        or not 0 < settings.smtp_timeout_seconds <= 30
        or not 60 <= settings.reset_token_seconds <= 3600
        or not 60 <= settings.verification_token_seconds <= 172800
        or settings.account_email_cooldown_seconds < 30
    ):
        raise RuntimeError("Invalid account token/SMTP settings; see config/.env.example")
    if settings.app_env == "production" and (
        url.scheme != "https" or settings.smtp_security == "none"
    ):
        raise RuntimeError("Production account email requires HTTPS links and SMTP TLS")
    if settings.app_env == "production" and settings.public_app_url.rstrip("/") not in [
        x.strip().rstrip("/") for x in settings.allowed_origins.split(",")
    ]:
        raise RuntimeError("PUBLIC_APP_URL must match an allowed application origin")


def raw_token(nonce, purpose, user_id):
    digest = hmac.new(
        settings.account_token_secret.encode(),
        f"{purpose}:{user_id}:{nonce}".encode(),
        hashlib.sha256,
    ).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def queue_email(db, user, purpose):
    """Caller holds the account row lock; creation and cooldown are transactional."""
    now = time.time()
    latest = db.scalar(
        select(AccountToken.created)
        .where(AccountToken.user_id == user.id)
        .order_by(AccountToken.created.desc())
        .limit(1)
    )
    if latest is not None and latest > now - settings.account_email_cooldown_seconds:
        return False
    # Keep an already delivered link valid when a resend is requested. Successful
    # verify/reset invalidates all links, so delayed email delivery cannot lock out a user.
    nonce = secrets.token_urlsafe(32)
    hashed = token_hash(raw_token(nonce, purpose, user.id))
    lifetime = (
        settings.verification_token_seconds if purpose == "verify" else settings.reset_token_seconds
    )
    db.add(
        AccountToken(
            token_hash=hashed,
            user_id=user.id,
            purpose=purpose,
            nonce=nonce,
            created=now,
            expires=now + lifetime,
        )
    )
    db.flush()
    db.add(AccountEmail(token_hash=hashed))
    return True


def send_message(recipient, purpose, token):
    message = EmailMessage()
    verify = purpose == "verify"
    message["Subject"] = "Xác minh email SafeSpace" if verify else "Đặt lại mật khẩu SafeSpace"
    message["From"] = settings.smtp_from
    message["To"] = recipient
    minutes = (
        settings.verification_token_seconds if verify else settings.reset_token_seconds
    ) // 60
    link = (
        settings.public_app_url.rstrip("/")
        + ("/#verify-email=" if verify else "/#reset-password=")
        + token
    )
    message.set_content(
        ("Xác minh địa chỉ email của bạn" if verify else "Đặt lại mật khẩu của bạn")
        + f" bằng liên kết sau (có hiệu lực {minutes} phút, chỉ dùng một lần):\n\n{link}\n\n"
        + "Nếu bạn không yêu cầu thao tác này, hãy bỏ qua email. Không chia sẻ liên kết này."
    )
    context = ssl.create_default_context()
    smtp_class = smtplib.SMTP_SSL if settings.smtp_security == "tls" else smtplib.SMTP
    kwargs = {"context": context} if settings.smtp_security == "tls" else {}
    with smtp_class(
        settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_seconds, **kwargs
    ) as server:
        if settings.smtp_security == "starttls":
            server.starttls(context=context)
        if settings.smtp_username:
            server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(message)


def deliver_pending(limit=10):
    """Bounded retries/leases, independent of Redis and the LLM worker."""
    if not email_enabled():
        return
    now = time.time()
    with Session() as db:
        db.execute(
            update(AccountEmail)
            .where(
                AccountEmail.status == "PENDING",
                AccountEmail.attempts >= 5,
                AccountEmail.lease_until < now,
            )
            .values(status="FAILED", error="DELIVERY_LEASE_EXPIRED", lease=None, lease_until=0)
        )
        db.commit()
        ids = list(
            db.scalars(
                select(AccountEmail.id)
                .where(
                    AccountEmail.status == "PENDING",
                    AccountEmail.next_attempt <= now,
                    AccountEmail.lease_until < now,
                    AccountEmail.attempts < 5,
                )
                .order_by(AccountEmail.next_attempt)
                .limit(limit)
            )
        )
    for email_id in ids:
        lease = uid()
        with Session() as db:
            claimed = db.execute(
                update(AccountEmail)
                .where(
                    AccountEmail.id == email_id,
                    AccountEmail.status == "PENDING",
                    AccountEmail.lease_until < now,
                    AccountEmail.next_attempt <= now,
                    AccountEmail.attempts < 5,
                )
                .values(lease=lease, lease_until=now + 180, attempts=AccountEmail.attempts + 1)
            ).rowcount
            db.commit()

            if not claimed:
                continue
            job = db.get(AccountEmail, email_id)
            token = db.get(AccountToken, job.token_hash)
            user = db.get(User, token.user_id)
            cancelled = token.used_at is not None or token.expires <= time.time()
            recipient, purpose = user.email, token.purpose
            raw = raw_token(token.nonce, purpose, user.id)
            secret_matches = hmac.compare_digest(token_hash(raw), token.token_hash)
        error = None
        if not cancelled and secret_matches:
            try:
                send_message(recipient, purpose, raw)
            except Exception:
                # SMTP exceptions can contain recipient addresses or credentials.
                error = "SMTP_DELIVERY_FAILED"
                log.warning("Account email delivery failed; bounded retry scheduled")
        elif not secret_matches:
            error = "TOKEN_SECRET_CHANGED"
        with Session() as db:
            job = db.get(AccountEmail, email_id)
            status = (
                "CANCELLED"
                if cancelled
                else (
                    "SENT"
                    if not error
                    else "FAILED"
                    if job.attempts >= 5 or error == "TOKEN_SECRET_CHANGED"
                    else "PENDING"
                )
            )
            db.execute(
                update(AccountEmail)
                .where(AccountEmail.id == email_id, AccountEmail.lease == lease)
                .values(
                    status=status,
                    error=error,
                    lease=None,
                    lease_until=0,
                    next_attempt=time.time() + min(900, 30 * 2**job.attempts),
                )
            )
            db.commit()


if __name__ == "__main__":
    validate_settings()
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            deliver_pending(limit=2)
        except Exception:
            # Database/driver messages may contain connection credentials.
            log.warning("Account email queue unavailable; retrying shortly")
        time.sleep(2)
