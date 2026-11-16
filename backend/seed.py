from sqlalchemy import select

from .auth import password_hash
from .config import settings
from .db import Session
from .models import Comment, Policy, User
from .services import analyze

CLAUSES = [
    {
        "id": "P01",
        "title": "Respectful discussion",
        "text": "Do not direct abuse, insults or degrading language at another person. Consider quotation and discussion context.",
        "labels": ["toxic", "insult"],
    },
    {
        "id": "P02",
        "title": "No threats",
        "text": "Do not threaten physical harm or encourage violence against a person or group.",
        "labels": ["threat", "severe_toxic"],
    },
    {
        "id": "P03",
        "title": "No identity attacks",
        "text": "Do not attack or dehumanize people based on identity or membership in a protected group. Mere mention is not a violation.",
        "labels": ["identity_hate"],
    },
    {
        "id": "P04",
        "title": "Obscene abuse",
        "text": "Do not use obscene or sexually explicit language to harass others. Consider educational or quoted usage.",
        "labels": ["obscene"],
    },
]


def seed():
    with Session() as db:
        if not db.scalar(select(Policy.id)):
            db.add(Policy(name="Community guidelines v1", clauses=CLAUSES))
            db.commit()
        if not settings.demo_seed:
            return
        if settings.app_env == "production":
            raise RuntimeError("Do not seed demo accounts in production")
        for name, email, role in [
            ("Minh Anh", "author@safespace.local", "author"),
            ("Linh Moderator", "moderator@safespace.local", "moderator"),
            ("Quản trị viên", "admin@safespace.local", "admin"),
        ]:
            if not db.scalar(select(User).where(User.email == email)):
                db.add(
                    User(
                        name=name,
                        email=email,
                        role=role,
                        password_hash=password_hash(settings.demo_password),
                    )
                )
        db.commit()
        author = db.scalar(select(User).where(User.email == "author@safespace.local"))
        ids = []
        for i, text in enumerate(
            [
                "Welcome everyone! Let us keep this community thoughtful and kind.",
                "I disagree with this idea, but thank you for explaining your perspective.",
                "You are an idiot and your ideas are stupid.",
                "I will kill you if you post here again.",
            ]
        ):
            if not db.scalar(select(Comment).where(Comment.idempotency_key == f"seed-demo-{i}")):
                c = Comment(author_id=author.id, text=text, idempotency_key=f"seed-demo-{i}")
                db.add(c)
                db.flush()
                ids.append(c.id)
        db.commit()
    for cid in ids:
        analyze(cid)


if __name__ == "__main__":
    seed()
