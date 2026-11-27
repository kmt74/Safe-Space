"""Loopback API with a fresh DB for registration/login browser tests."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    import uvicorn
    from alembic import command
    from alembic.config import Config

    from backend.seed import seed

    command.upgrade(Config("config/alembic.ini"), "head")
    seed()
    from backend import services
    from backend.auth import password_hash
    from backend.db import Session
    from backend.models import Comment, User
    from backend.releases import fingerprint
    from backend.schemas import LABELS

    class BrowserML:
        """Deterministic ML boundary for browser tests; API and SQLite stay real."""

        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, url, json, **kwargs):
            import httpx

            config = services.release_config()
            scores = {label: 0.03 for label in LABELS}
            if "idiot" in json["text"].lower():
                scores["insult"] = 0.9
            return httpx.Response(
                200,
                json={
                    "scores": scores,
                    "model_version": config["model_version"],
                    "threshold_version": config["threshold_version"],
                    "release_id": fingerprint(config),
                    "content_version": json["content_version"],
                    "inference_ms": 1.0,
                    "mode": "demo",
                },
                request=httpx.Request("POST", url),
            )

    services.httpx.Client = BrowserML

    with Session() as db:
        author = User(
            name="Social Fixture",
            email="social-fixture@example.test",
            password_hash=password_hash("FixturePassword42!"),
            role="author",
        )
        db.add(author)
        db.add(
            User(
                name="Fixture Moderator",
                email="moderation-fixture@example.test",
                password_hash=password_hash("FixtureModerator42!"),
                role="moderator",
            )
        )
        db.flush()
        db.add(
            Comment(
                author_id=author.id,
                text="A thoughtful conversation starts with listening to each other.",
                status="PUBLISHED",
                idempotency_key="social-browser-fixture",
            )
        )
        db.commit()
    from backend.api import app, limits

    @app.post("/api/__test__/reset-rate-limits", include_in_schema=False)
    async def reset_browser_rate_limits():
        # Each browser case represents a fresh visitor; keep production caps intact.
        limits.clear()
        return {"ok": True}

    uvicorn.run(
        "backend.api:app",
        host="127.0.0.1",
        port=int(os.environ["ACCOUNT_TEST_API_PORT"]),
        log_level="warning",
    )


if __name__ == "__main__":
    main()
