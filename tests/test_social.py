"""Social actions persist per account, survive retries and obey moderation visibility."""

from conftest import comment, login
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.api import app
from backend.db import Session
from backend.models import Comment, CommentLike, CommentRepost, CommentSave, User


def test_actions_are_idempotent_persistent_and_independent(client):
    login(client)
    post = comment(client, "Thank you for sharing your thoughtful ideas.")
    for action, field, model in [
        ("like", "liked_by_me", CommentLike),
        ("save", "saved_by_me", CommentSave),
        ("repost", "reposted_by_me", CommentRepost),
    ]:
        for _ in range(2):
            response = client.put(f"/api/comments/{post['id']}/{action}")
            assert response.status_code == 200 and response.json()[field]
        with Session() as db:
            assert db.scalar(select(func.count()).select_from(model)) == 1
    fresh = client.get(f"/api/comments/public/{post['id']}").json()
    assert fresh["likes_count"] == fresh["reposts_count"] == 1
    assert fresh["saved_by_me"] is True
    assert client.delete(f"/api/comments/{post['id']}/like").json()["liked_by_me"] is False
    assert client.get("/api/comments/favorites").json() == []
    assert client.get("/api/comments/saved").json()[0]["id"] == post["id"]
    assert client.get("/api/comments/reposts").json()[0]["id"] == post["id"]
    for action, field in [("save", "saved_by_me"), ("repost", "reposted_by_me")]:
        for _ in range(2):
            assert client.delete(f"/api/comments/{post['id']}/{action}").json()[field] is False
    assert client.get("/api/comments/saved").json() == []
    assert client.get("/api/comments/reposts").json() == []


def test_saved_posts_are_private_and_another_user_cannot_remove_reactions(client):
    login(client)
    post = comment(client, "A pleasant conversation with our community.")
    client.put(f"/api/comments/{post['id']}/save")
    client.put(f"/api/comments/{post['id']}/repost")
    with TestClient(app) as other:
        login(other, "other@test.local")
        assert other.get("/api/comments/saved").json() == []
        assert other.get("/api/comments/reposts").json() == []
        view = other.get(f"/api/comments/public/{post['id']}").json()
        assert not view["saved_by_me"] and not view["reposted_by_me"]
        other.delete(f"/api/comments/{post['id']}/save")
        other.delete(f"/api/comments/{post['id']}/repost")
    assert len(client.get("/api/comments/saved").json()) == 1
    assert len(client.get("/api/comments/reposts").json()) == 1


def test_repost_creates_public_timeline_activity_without_copying_comment(client):
    login(client)
    post = comment(client, "Welcome to a thoughtful and friendly community.")
    client.put(f"/api/comments/{post['id']}/repost")
    feed = client.get("/api/comments").json()
    assert [row["id"] for row in feed] == [post["id"]]
    assert feed[0]["reposted_by"] == "author"
    assert feed[0]["feed_key"] == post["id"]
    assert client.get("/api/comments?offset=1").json() == []
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Comment)) == 1
        other = db.scalar(select(User).where(User.email == "other@test.local"))
        other.name = "Other author"
        db.commit()
    with TestClient(app) as other:
        login(other, "other@test.local")
        other.put(f"/api/comments/{post['id']}/repost")
        grouped = other.get("/api/comments").json()
        assert len(grouped) == 1
        assert grouped[0]["reposts_count"] == 2 and grouped[0]["reposted_by"] == "Other author"
        other.delete(f"/api/comments/{post['id']}/repost")
    assert client.get("/api/comments").json()[0]["reposted_by"] == "author"
    client.delete(f"/api/comments/{post['id']}/repost")
    assert len(client.get("/api/comments").json()) == 1
    assert client.get("/api/comments").json()[0]["reposted_by"] is None


def test_hidden_content_disappears_from_saved_reposts_feed_and_share_links(client):
    login(client)
    post = comment(client, "A calm discussion about our common interests.")
    client.put(f"/api/comments/{post['id']}/save")
    client.put(f"/api/comments/{post['id']}/repost")
    with Session() as db:
        db.get(Comment, post["id"]).status = "HIDDEN"
        db.commit()
    for path in ["/api/comments", "/api/comments/saved", "/api/comments/reposts"]:
        assert client.get(path).json() == []
    assert client.get(f"/api/comments/public/{post['id']}").status_code == 404
    for action in ["like", "save", "repost"]:
        assert client.put(f"/api/comments/{post['id']}/{action}").status_code == 404


def test_social_actions_require_login_and_search_only_shows_published_posts(client):
    for action in ["like", "save", "repost"]:
        assert client.put(f"/api/comments/unknown/{action}").status_code == 401
    assert client.get("/api/comments/saved").status_code == 401
    login(client)
    post = comment(client, "This community has many thoughtful people.")
    assert client.get("/api/comments?q=thoughtful").json()[0]["id"] == post["id"]
    assert client.get("/api/comments?q=missing").json() == []
    assert client.get("/api/comments?q=%25").json() == []
