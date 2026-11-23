"""Profile reposts and owner deletion across every content entry point."""

from conftest import comment, login
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.api import app
from backend.db import Session
from backend.models import Audit, Comment, ReviewCase
from backend.services import analyze


def test_profile_merges_reposts_with_own_posts_without_exposing_private_metadata(client):
    owner = login(client)
    own = comment(client, "A friendly post from the original author.", "profile-own-post")
    with TestClient(app) as other:
        login(other, "other@test.local")
        shared = comment(other, "Thank you for this thoughtful conversation.", "profile-other-post")
        held = comment(other, "You are an idiot.", "profile-held-post")
        assert other.put(f"/api/comments/{held['id']}/repost").status_code == 404
    client.put(f"/api/comments/{shared['id']}/repost")
    profile = client.get("/api/comments/mine?include_reposts=true").json()
    assert [p["id"] for p in profile] == [shared["id"], own["id"]]
    assert profile[0]["author_id"] != owner["id"] and profile[0]["reposted_by"]
    assert "prediction" not in profile[0] and "decisions" not in profile[0]
    assert len(client.get("/api/comments/mine").json()) == 1
    assert (
        client.get("/api/comments/mine?include_reposts=true&offset=1&limit=1").json()[0]["id"]
        == own["id"]
    )
    assert len(client.get("/api/comments/mine?include_reposts=true&q=thoughtful").json()) == 1
    client.put(f"/api/comments/{own['id']}/repost")
    assert len(client.get("/api/comments/mine?include_reposts=true").json()) == 2
    client.delete(f"/api/comments/{shared['id']}/repost")
    assert len(client.get("/api/comments/mine?include_reposts=true").json()) == 1


def test_only_owner_can_delete_and_deleted_content_disappears_everywhere(client):
    assert client.delete("/api/comments/missing").status_code == 401
    login(client)
    post = comment(client, "A friendly discussion about community.", "delete-original-post")
    for action in ("save", "like", "repost"):
        client.put(f"/api/comments/{post['id']}/{action}")
    with TestClient(app) as other:
        login(other, "other@test.local")
        other.put(f"/api/comments/{post['id']}/repost")
        assert other.delete(f"/api/comments/{post['id']}").status_code == 404
        assert other.get("/api/comments/mine?include_reposts=true").json()
        assert client.delete(f"/api/comments/{post['id']}").status_code == 200
        assert other.get("/api/comments/mine?include_reposts=true").json() == []
    assert client.delete(f"/api/comments/{post['id']}").status_code == 200
    for path in (
        "/api/comments",
        "/api/comments/mine",
        "/api/comments/favorites",
        "/api/comments/saved",
        "/api/comments/reposts",
        "/api/notifications",
    ):
        assert client.get(path).json() == []
    for path in ("", "public/", "conversation/"):
        assert client.get(f"/api/comments/{path}{post['id']}").status_code == 404
    for action in ("like", "save", "repost"):
        assert client.put(f"/api/comments/{post['id']}/{action}").status_code == 404
    retry = client.post(
        "/api/comments",
        json={"text": post["text"]},
        headers={"Idempotency-Key": "delete-original-post"},
    )
    assert retry.status_code == 410
    with Session() as db:
        assert len(list(db.scalars(select(Audit).where(Audit.event == "COMMENT_DELETED")))) == 1


def test_delete_reply_hides_its_branch_and_updates_parent_count(client):
    login(client)
    root = comment(client, "A friendly conversation with the community.", "delete-reply-root")

    def reply(parent, key):
        return client.post(
            "/api/comments",
            json={
                "text": f"Thank you for your helpful response. Reference {key}.",
                "parent_id": parent,
            },
            headers={"Idempotency-Key": key},
        ).json()

    child = reply(root["id"], "delete-first-reply")
    nested = reply(child["id"], "delete-nested-reply")
    sibling = reply(root["id"], "delete-sibling-reply")
    client.delete(f"/api/comments/{child['id']}")
    data = client.get("/api/comments/conversation/" + root["id"]).json()
    assert data["post"]["replies_count"] == 1
    assert [c["id"] for c in data["replies"]] == [sibling["id"]]
    assert client.get("/api/comments/conversation/" + nested["id"]).status_code == 404
    assert client.get("/api/comments/public/" + root["id"]).status_code == 200
    client.delete("/api/comments/" + root["id"])
    assert client.get("/api/comments/public/" + sibling["id"]).status_code == 404


def test_deleted_held_or_pending_content_cannot_be_republished(client):
    login(client)
    held = comment(client, "You are an idiot.", "delete-held-content")
    version = client.get("/api/comments/" + held["id"]).json()
    with Session() as db:
        case = db.scalar(select(ReviewCase).where(ReviewCase.comment_id == held["id"]))
        case_id, case_version = case.id, case.version
    client.delete("/api/comments/" + held["id"])
    with TestClient(app) as moderator:
        login(moderator, "mod@test.local")
        assert moderator.get("/api/cases").json() == []
        assert (
            moderator.post(
                "/api/cases/" + case_id + "/decision",
                json={
                    "action": "APPROVE",
                    "reason": "Approve this content.",
                    "expected_version": case_version,
                },
            ).status_code
            == 409
        )
    with Session() as db:
        assert db.get(Comment, held["id"]).status == "DELETED"
        assert db.get(Comment, held["id"]).deleted_at is not None
        pending = Comment(
            author_id=version["author_id"],
            text="A friendly pending post.",
            status="PENDING_ANALYSIS",
            idempotency_key="delete-pending-content",
        )
        db.add(pending)
        db.commit()
        pending_id = pending.id
    client.delete("/api/comments/" + pending_id)
    analyze(pending_id)
    with Session() as db:
        assert db.get(Comment, pending_id).status == "DELETED"
