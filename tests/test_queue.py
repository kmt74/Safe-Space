from conftest import login

from backend.db import Session
from backend.models import Comment, ReviewCase


def test_queue_time_order_is_global_stable_and_combines_with_filters(client):
    author = login(client)
    with Session() as db:
        for key, priority, created, status in [
            ("a", 3, 100, "OPEN"),
            ("b", 1, 300, "OPEN"),
            ("c", 2, 200, "OPEN"),
            ("d", 2, 200, "OPEN"),
            ("e", 3, 400, "CLOSED"),
            ("f", 3, 50, "CLOSED"),
        ]:
            post = Comment(
                id=f"post-{key}",
                author_id=author["id"],
                text=f"Queue match {key}",
                status="HELD",
                idempotency_key=f"queue-{key}",
            )
            db.add(post)
            db.flush()
            db.add(
                ReviewCase(
                    id=key,
                    comment_id=post.id,
                    priority=priority,
                    created=created,
                    status=status,
                    reason="Queue match",
                    kind="review",
                )
            )
        db.commit()

    assert client.get("/api/cases?sort=newest").status_code == 403
    login(client, "mod@test.local")

    def ids(query):
        response = client.get("/api/cases?" + query)
        assert response.status_code == 200, response.text
        return [item["id"] for item in response.json()]

    assert ids("") == ["a", "c", "d", "b"]
    assert ids("sort=newest") == ["b", "c", "d", "a"]
    assert ids("sort=oldest") == ["a", "c", "d", "b"]
    assert ids("sort=newest&offset=1&limit=2") == ["c", "d"]
    assert ids("sort=oldest&priority=2&q=Queue%20match") == ["c", "d"]
    assert ids("sort=newest&status=closed") == ["e", "f"]
    assert ids("sort=oldest&status=closed") == ["f", "e"]
    assert client.get("/api/cases?sort=invalid").status_code == 422
