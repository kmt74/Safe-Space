"""Create real accounts or rotate passwords through an interactive server-side CLI."""

import argparse
import getpass
import time

from sqlalchemy import delete, select, update

from .auth import password_hash
from .db import Session
from .models import AccountToken, LoginSession, User


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["create", "password"])
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", default="")
    parser.add_argument("--role", choices=["author", "moderator", "admin"], default="author")
    args = parser.parse_args()
    email = args.email.strip().lower()
    if "@" not in email or len(email) > 180:
        parser.error("Invalid email")
    if args.action == "create" and not 2 <= len(args.name.strip()) <= 80:
        parser.error("Create requires --name with 2–80 characters")
    password = getpass.getpass("New password (10–128 characters): ")
    if not 10 <= len(password) <= 128 or getpass.getpass("Confirm password: ") != password:
        raise SystemExit("Invalid password or confirmation mismatch; nothing changed.")
    with Session() as db:
        user = db.scalar(select(User).where(User.email == email))
        if args.action == "create":
            if user:
                raise SystemExit("Account exists; no password/role changed.")
            db.add(
                User(
                    email=email,
                    name=args.name.strip(),
                    role=args.role,
                    password_hash=password_hash(password),
                )
            )
        else:
            if not user:
                raise SystemExit("Account does not exist; nothing changed.")
            user.password_hash = password_hash(password)
            db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
            db.execute(
                update(AccountToken)
                .where(AccountToken.user_id == user.id, AccountToken.used_at.is_(None))
                .values(used_at=time.time())
            )
        db.commit()
    print(
        "Account created."
        if args.action == "create"
        else "Password changed and existing sessions revoked."
    )


if __name__ == "__main__":
    main()
