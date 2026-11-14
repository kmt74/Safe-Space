"""Test Alembic downgrade 003 -> 002 on a copied database."""
import os
import shutil
import sqlite3
from pathlib import Path
from alembic.config import Config
from alembic import command

src = Path("logs/evaluation/be-final/upgrade.db")
dst = Path("logs/evaluation/be-final/downgrade_test.db")
if dst.exists():
    dst.unlink()
shutil.copy(src, dst)

os.environ["DATABASE_URL"] = f"sqlite:///{dst.resolve()}"
cfg = Config("alembic.ini")

print("--- Downgrade 003 -> 002 ---")
command.downgrade(cfg, "002")

conn = sqlite3.connect(str(dst))
cur = conn.cursor()
cur.execute("SELECT version_num FROM alembic_version")
ver = cur.fetchone()[0]
print("Current revision after downgrade:", ver)
assert ver == "002", f"Expected 002, got {ver}"

cur.execute("SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'ix_%'")
indexes = [r[0] for r in cur.fetchall()]
print("Remaining indexes at 002:", sorted(indexes))

cur.execute("SELECT count(1) FROM comments")
cmt_count = cur.fetchone()[0]
print("Comments count at 002:", cmt_count)
assert cmt_count >= 1

conn.close()
print("Downgrade to 002 successful!")
