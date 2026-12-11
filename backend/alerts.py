"""Persistent, in-app alerts. Payloads intentionally contain only operational metadata."""

import logging
import time

from sqlalchemy import select

from .db import Session
from .models import AdminAlert, uid

log = logging.getLogger("admin.alerts")
ALLOWED_DETAILS = {
    "comment_id",
    "job_id",
    "case_id",
    "provider",
    "fallback_provider",
    "error",
    "http_status",
    "attempts",
    "kinds",
}
SEVERITY = {"INFO": 0, "WARNING": 1, "CRITICAL": 2}


def notify_admin(key, severity, title, message, hint=None, details=None):
    """Store an alert without letting alert storage interrupt its originating job."""
    try:
        now = time.time()
        safe_details = {
            key: value
            for key, value in (details or {}).items()
            if key in ALLOWED_DETAILS and isinstance(value, (str, int, float, bool, type(None)))
        }
        with Session() as db:
            alert = db.scalar(
                select(AdminAlert)
                .where(AdminAlert.key == key, AdminAlert.resolved_at.is_(None))
                .order_by(AdminAlert.created.desc())
                .limit(1)
            )
            if alert:
                alert.count += 1
                alert.last_seen = now
                alert.details = safe_details or alert.details
                if SEVERITY[severity] > SEVERITY[alert.severity]:
                    alert.severity = severity
                    alert.acknowledged_at = alert.acknowledged_by = None
                elif alert.acknowledged_at and now - alert.acknowledged_at > 1800:
                    alert.acknowledged_at = alert.acknowledged_by = None
            else:
                db.add(
                    AdminAlert(
                        id=uid(),
                        key=key,
                        severity=severity,
                        title=title,
                        message=message,
                        hint=hint,
                        details=safe_details,
                        count=1,
                        created=now,
                        last_seen=now,
                    )
                )
            db.commit()
    except Exception:  # noqa: BLE001
        log.exception("ALERT_STORE_FAILED key=%s", key)


def job_failed(job_id, case_id, error, attempts):
    notify_admin(
        "JOB_FAILED_ALL_PROVIDERS",
        "CRITICAL",
        "Không tạo được brief",
        "Brief không khả dụng sau các lần thử. Moderator cần xem xét case thủ công.",
        "Kiểm tra trạng thái nhà cung cấp model và thử tạo brief lại.",
        {"job_id": job_id, "case_id": case_id, "error": error, "attempts": attempts},
    )


def fallback_used(primary, fallback):
    notify_admin(
        "FALLBACK_USED",
        "WARNING",
        "Đang dùng model dự phòng",
        "Model chính gặp lỗi; hệ thống đã chuyển sang model dự phòng.",
        "Kiểm tra tình trạng và hạn mức của model chính.",
        {"provider": primary, "fallback_provider": fallback},
    )


def credentials_problem(provider, status):
    notify_admin(
        f"CREDENTIALS_FAILED:{provider}",
        "CRITICAL",
        f"{provider} từ chối thông tin xác thực",
        "API key có thể sai, hết hạn hoặc bị thu hồi.",
        f"Kiểm tra API key của {provider} trong cấu hình.",
        {"provider": provider, "http_status": status},
    )


def fallback_not_configured():
    notify_admin(
        "FALLBACK_NOT_CONFIGURED",
        "CRITICAL",
        "Chưa cấu hình model dự phòng",
        "Nhà cung cấp model chính đang hoạt động nhưng chưa có cấu hình dự phòng hợp lệ.",
        "Cấu hình nhà cung cấp, model và API key dự phòng.",
    )


def guardrails_unavailable():
    notify_admin(
        "GUARDRAILS_UNAVAILABLE",
        "CRITICAL",
        "Không truy cập được dịch vụ giới hạn tải",
        "Bộ giới hạn tài nguyên không phản hồi; các job phân tích có thể phải thử lại.",
        "Kiểm tra Redis hoặc dịch vụ guardrails.",
    )
