"""Seed synthetic identities/sessions into the dedicated load-test database only."""

import argparse
import json
import secrets
import time

from sqlalchemy import func, select

from backend.auth import password_hash, token_hash
from backend.config import settings
from backend.db import Session
from backend.models import Comment, LoginSession, Policy, ReviewCase, User, uid


def seed(users, comments):
    if not settings.database_url.endswith("@postgres:5432/safespace_load"):
        raise RuntimeError("Load seeding requires the isolated safespace_load database")
    if not 1 <= users <= 1000 or not 100 <= comments <= 20000:
        raise ValueError("Unsupported fixture size")
    password = secrets.token_urlsafe(24)
    encoded = password_hash(password)
    now = time.time()
    accounts, roots, case_ids, pending_cases = [], [], [], []
    with Session() as db:
        if db.scalar(select(func.count()).select_from(User)):
            raise RuntimeError("Load seed refuses to overwrite an existing population")
        policy = db.scalar(select(Policy).order_by(Policy.id.desc()).limit(1))
        for i in range(users):
            user = User(
                id=uid(),
                email=f"load-{i:04d}@example.test",
                name=f"Synthetic visitor {i:04d}",
                password_hash=encoded,
                role="moderator" if i % 20 == 0 else "author",
            )
            db.add(user)
            db.flush([user])
            raw = secrets.token_urlsafe(40)
            db.add(
                LoginSession(
                    token_hash=token_hash(raw),
                    user_id=user.id,
                    expires=now + 86400,
                    device="isolated-capacity-fixture",
                )
            )
            accounts.append({"id": user.id, "email": user.email, "role": user.role, "token": raw})
        db.flush()
        for i in range(comments):
            cid = uid()
            held = i % 10 == 0
            parent = roots[i % len(roots)] if i % 5 == 1 and roots else None
            db.add(
                Comment(
                    id=cid,
                    author_id=accounts[i % users]["id"],
                    parent_id=parent,
                    text=f"Synthetic discussion {i}: thank you for explaining this topic clearly.",
                    status="HELD" if held else "PUBLISHED",
                    idempotency_key=f"load-fixture-{i}",
                    created=now - comments + i,
                )
            )
            if not held and parent is None:
                roots.append(cid)
            if held:
                case_id = uid()
                pending_cases.append(
                    ReviewCase(
                        id=case_id,
                        comment_id=cid,
                        reason="LOAD_FIXTURE",
                        policy_version=policy.id,
                        priority=1 + i % 3,
                    )
                )
                case_ids.append(case_id)
        db.flush()
        db.add_all(pending_cases)
        db.commit()
    return {
        "accounts": accounts,
        "password": password,
        "roots": roots,
        "case_ids": case_ids,
        "seed_comments": comments,
        "seed_cases": len(case_ids),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--users", type=int, default=400)
    parser.add_argument("--comments", type=int, default=1500)
    args = parser.parse_args()
    print(json.dumps(seed(args.users, args.comments)))
