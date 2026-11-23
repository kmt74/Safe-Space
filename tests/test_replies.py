"""Real threaded replies, moderation boundaries and retry semantics."""

from conftest import comment, login

from backend.db import Session
from backend.models import Comment


def reply(client, parent, text, key):
    return client.post(
        "/api/comments", json={"text": text, "parent_id": parent}, headers={"Idempotency-Key": key}
    )


def test_nested_conversation_persists_and_does_not_duplicate_posts_in_feed(client):
    login(client)
    root = comment(client, "A thoughtful conversation about science.")
    first = reply(client, root["id"], "Thank you for sharing your ideas.", "first-reply-key").json()
    second = reply(
        client, first["id"], "I appreciate your kind response.", "second-reply-key"
    ).json()
    assert first["status"] == second["status"] == "PUBLISHED"
    assert client.get("/api/comments").json()[0]["id"] == root["id"]
    assert len(client.get("/api/comments").json()) == 1
    thread = client.get("/api/comments/conversation/" + root["id"]).json()
    assert thread["post"]["replies_count"] == 1
    assert [r["id"] for r in thread["replies"]] == [first["id"]]
    nested = client.get("/api/comments/conversation/" + first["id"]).json()
    assert nested["ancestors"][0]["id"] == root["id"]
    assert nested["replies"][0]["id"] == second["id"]
    assert nested["post"]["replies_count"] == 1
    assert reply(client, root["id"], first["text"], "first-reply-key").json()["id"] == first["id"]
    assert reply(client, first["id"], first["text"], "first-reply-key").status_code == 409
    assert client.put("/api/comments/" + second["id"] + "/like").json()["likes_count"] == 1


def test_replies_are_moderated_and_hidden_ancestors_block_every_public_surface(client):
    login(client)
    root = comment(client, "Welcome to our friendly conversation.")
    child = reply(client, root["id"], "A calm and thoughtful reply.", "visible-reply-key").json()
    grandchild = reply(
        client, child["id"], "A helpful response to your message.", "grandchild-reply-key"
    ).json()
    held = reply(client, root["id"], "You are an idiot.", "held-reply-key").json()
    assert held["status"] == "HELD"
    thread = client.get("/api/comments/conversation/" + root["id"]).json()
    assert thread["post"]["replies_count"] == 1
    assert len(thread["replies"]) == 1
    assert (
        reply(client, held["id"], "Thank you for your message.", "blocked-reply-key").status_code
        == 404
    )
    client.put("/api/comments/" + child["id"] + "/save")
    client.put("/api/comments/" + child["id"] + "/repost")
    client.put("/api/comments/" + grandchild["id"] + "/save")
    client.put("/api/comments/" + grandchild["id"] + "/repost")
    with Session() as db:
        db.get(Comment, root["id"]).status = "HIDDEN"
        db.commit()
    for path in ["/api/comments", "/api/comments/saved", "/api/comments/reposts"]:
        assert client.get(path).json() == []
    for path in ["public", "conversation"]:
        assert client.get(f"/api/comments/{path}/{child['id']}").status_code == 404
        assert client.get(f"/api/comments/{path}/{grandchild['id']}").status_code == 404
    assert client.put("/api/comments/" + child["id"] + "/like").status_code == 404
    assert (
        reply(client, child["id"], "A new reply to this message.", "ancestor-block-key").status_code
        == 404
    )
    assert any(r["id"] == held["id"] for r in client.get("/api/comments/mine").json())


def test_reply_auth_validation_and_pagination(client):
    assert reply(client, "missing", "A thoughtful response.", "reply-auth-test").status_code == 401
    login(client)
    assert (
        reply(client, "missing", "A thoughtful response.", "reply-missing-test").status_code == 404
    )
    root = comment(client, "A friendly discussion of new ideas.")
    assert reply(client, root["id"], "   ", "reply-blank-test").status_code == 422
    for index in range(3):
        assert (
            reply(
                client,
                root["id"],
                f"A friendly response to your ideas. Reference {index}.",
                f"page-reply-{index}",
            ).status_code
            == 201
        )
    data = client.get("/api/comments/conversation/" + root["id"] + "?offset=2").json()
    assert data["post"]["replies_count"] == 3 and len(data["replies"]) == 1
