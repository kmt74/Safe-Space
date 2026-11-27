import pytest
from conftest import comment, login
from sqlalchemy import func, select

from backend import api, services
from backend.db import Session
from backend.models import Audit, BriefJob, Comment, Decision, Notification, ReviewCase


@pytest.mark.parametrize("reply", [False, True])
def test_moderator_hides_published_content_without_ml_and_author_can_appeal(
    client, monkeypatch, reply
):
    author = login(client)
    # A published fixture with no prediction/case: moderation cannot depend on ML detection.
    with Session() as db:
        parent = Comment(
            author_id=author["id"],
            text="A friendly conversation.",
            status="PUBLISHED",
            idempotency_key="direct-parent",
        )
        db.add(parent)
        db.flush()
        item = Comment(
            author_id=author["id"],
            text="A contribution needing human review.",
            idempotency_key="direct-item",
            status="PUBLISHED",
            parent_id=parent.id if reply else None,
        )
        db.add(item)
        db.commit()
        item_id = item.id

    def no_inference(*args, **kwargs):
        raise AssertionError("Direct moderation must not call ML")

    monkeypatch.setattr(services, "analyze", no_inference)
    monkeypatch.setattr(api, "analyze", no_inference)
    login(client, "mod@test.local")
    response = client.post(
        f"/api/comments/{item_id}/moderate",
        json={"reason": "Human reviewed reason, edited by mod."},
    )
    assert response.status_code == 200, response.text
    case = response.json()
    assert case["status"] == "CLOSED" and case["comment"]["status"] == "HIDDEN"
    assert case["reason"] == "MODERATOR_DIRECT"
    assert case["brief"] is None
    assert case["comment"]["prediction"] is None
    assert case["comment"]["decisions"][0]["reason"] == "Human reviewed reason, edited by mod."
    assert client.get(f"/api/comments/public/{item_id}").status_code == 404
    assert (
        client.post(
            f"/api/comments/{item_id}/moderate", json={"reason": "Double click."}
        ).status_code
        == 409
    )
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Decision)) == 1
        assert db.scalar(select(func.count()).select_from(BriefJob)) == 0
        assert db.scalar(select(Notification).where(Notification.comment_id == item_id))
        assert db.scalar(select(Audit).where(Audit.event == "MODERATOR_DECISION"))
    login(client)
    assert (
        client.post(
            f"/api/comments/{item_id}/appeal", json={"reason": "Please review the context."}
        ).status_code
        == 200
    )
    login(client, "mod@test.local")
    case = client.get("/api/cases/" + case["id"]).json()
    restored = client.post(
        "/api/cases/" + case["id"] + "/decision",
        json={
            "action": "OVERTURNED",
            "reason": "The context supports restoration.",
            "expected_version": case["version"],
        },
    )
    assert restored.status_code == 200, restored.text
    assert client.get(f"/api/comments/public/{item_id}").status_code == 200


def test_direct_hide_requires_moderator_and_rejects_deleted_or_self_content(client):
    assert (
        client.post("/api/comments/missing/moderate", json={"reason": "Reason here."}).status_code
        == 401
    )
    login(client)
    item = comment(client, "Thank you for the thoughtful explanation.")
    endpoint = f"/api/comments/{item['id']}/moderate"
    assert client.post(endpoint, json={"reason": "Reason here."}).status_code == 403
    client.delete("/api/comments/" + item["id"])
    login(client, "mod@test.local")
    assert client.post(endpoint, json={"reason": "Reason here."}).status_code == 409
    own = comment(client, "Thank you for this helpful explanation.", "moderator-own")
    assert (
        client.post(
            f"/api/comments/{own['id']}/moderate", json={"reason": "Reason here."}
        ).status_code
        == 403
    )
    assert (
        client.post("/api/comments/missing/moderate", json={"reason": "Reason here."}).status_code
        == 404
    )
    assert client.post(endpoint, json={"reason": "bad"}).status_code == 422
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Decision)) == 0
        assert db.scalar(select(func.count()).select_from(ReviewCase)) == 0
