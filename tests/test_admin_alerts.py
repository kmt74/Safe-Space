from backend.alerts import notify_admin
from backend.db import Session
from backend.models import AdminAlert


def test_admin_can_view_and_ack_in_app_alert(client):
    notify_admin(
        "TEST_FAILURE",
        "CRITICAL",
        "Cảnh báo kiểm thử",
        "Cần kiểm tra dịch vụ.",
        "Xem cấu hình.",
        {"job_id": "job-1", "case_id": "case-1", "api_key": "must-not-persist"},
    )
    assert client.get("/api/admin/alerts/summary").status_code == 401
    client.post("/api/auth/login", json={"email": "mod@test.local", "password": "TestingPass42!"})
    assert client.get("/api/admin/alerts/summary").status_code == 403

    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "admin@test.local", "password": "TestingPass42!"})
    response = client.get("/api/admin/alerts/summary")
    assert response.status_code == 200
    alert = response.json()["alerts"][0]
    assert alert["severity"] == "CRITICAL"
    assert alert["details"] == {"job_id": "job-1", "case_id": "case-1"}
    assert client.post(f"/api/admin/alerts/{alert['id']}/ack").json() == {"ok": True}
    assert client.get("/api/admin/alerts/summary").json()["critical"] == 0
    with Session() as db:
        stored = db.get(AdminAlert, alert["id"])
        assert stored.acknowledged_at is not None
        assert stored.acknowledged_by is not None


def test_repeated_alerts_are_coalesced(client):
    notify_admin("REPEATED_TEST", "WARNING", "Lỗi", "Đã gặp lỗi.", details={"provider": "gemini"})
    notify_admin("REPEATED_TEST", "WARNING", "Lỗi", "Đã gặp lỗi.", details={"provider": "gemini"})
    client.post("/api/auth/login", json={"email": "admin@test.local", "password": "TestingPass42!"})
    alerts = client.get("/api/admin/alerts/summary").json()["alerts"]
    repeated = [alert for alert in alerts if alert["key"] == "REPEATED_TEST"]
    assert len(repeated) == 1
    assert repeated[0]["count"] == 2
