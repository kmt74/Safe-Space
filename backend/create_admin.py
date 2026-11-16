import getpass

from sqlalchemy import select

from .auth import password_hash
from .db import Session
from .models import User

if __name__ == "__main__":
    email = input("Admin email: ").strip().lower()
    name = input("Display name: ").strip()
    password = getpass.getpass("Password (10+ chars): ")
    if "@" not in email or len(password) < 10 or not name:
        raise SystemExit("Invalid input")
    with Session() as db:
        if db.scalar(select(User).where(User.email == email)):
            raise SystemExit("Account already exists; no role changed.")
        db.add(User(email=email, name=name, role="admin", password_hash=password_hash(password)))
        db.commit()
