"""Verify incremental database migration across 001 -> 002 -> 003."""
import os
import shutil
import sqlite3
import time
from pathlib import Path
from alembic.config import Config
from alembic import command

db_path = Path("logs/evaluation/be-final/upgrade.db")
if db_path.exists():
    db_path.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{db_path.resolve()}"
alembic_cfg = Config("alembic.ini")

print("--- Step 1: Upgrade to 001 ---")
command.upgrade(alembic_cfg, "001")

now = time.time()
conn = sqlite3.connect(str(db_path))
cur = conn.cursor()
cur.execute("""
INSERT INTO policies (id, name, clauses, created)
VALUES (1, 'Community guidelines v1', '[]', ?)
""", (now,))
cur.execute("""
INSERT INTO users (id, name, email, role, password_hash)
VALUES ('usr-1', 'Author Test', 'author@test.local', 'author', 'hash1'),
       ('usr-2', 'Moderator Test', 'mod@test.local', 'moderator', 'hash2')
""")
cur.execute("""
INSERT INTO comments (id, author_id, text, status, content_version, idempotency_key, created)
VALUES ('cmt-1', 'usr-1', 'This is a test comment.', 'HELD', 1, 'key-1', ?)
""", (now,))
cur.execute("""
INSERT INTO review_cases (id, comment_id, status, kind, reason, priority, version, context_version, policy_version, created)
VALUES ('case-1', 'cmt-1', 'OPEN', 'AUTOMATED', 'Toxicity test', 1, 1, 'ctx-1', 1, ?)
""", (now,))
cur.execute("""
INSERT INTO decisions (id, case_id, actor_id, action, reason, versions, created)
VALUES ('dec-1', 'case-1', 'usr-2', 'HIDE', 'Violates policy', '{}', ?)
""", (now,))
conn.commit()

def get_counts(c):
    c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'alembic%'")
    tables = [r[0] for r in c.fetchall()]
    counts = {}
    for t in sorted(tables):
        c.execute(f"SELECT count(*) FROM {t}")
        counts[t] = c.fetchone()[0]
    return counts

counts_001 = get_counts(cur)
print("Counts at 001:", counts_001)
conn.close()

shutil.copy(str(db_path), "logs/evaluation/be-final/upgrade_001.db")

print("--- Step 2: Upgrade to 002 ---")
command.upgrade(alembic_cfg, "002")
conn = sqlite3.connect(str(db_path))
cur = conn.cursor()
cur.execute("INSERT INTO comment_likes (id, user_id, comment_id, created) VALUES ('like-1', 'usr-1', 'cmt-1', ?)", (now,))
conn.commit()
counts_002 = get_counts(cur)
print("Counts at 002:", counts_002)
conn.close()

shutil.copy(str(db_path), "logs/evaluation/be-final/upgrade_002.db")

print("--- Step 3: Upgrade to head (003) ---")
command.upgrade(alembic_cfg, "head")
conn = sqlite3.connect(str(db_path))
cur = conn.cursor()
counts_003 = get_counts(cur)
print("Counts at 003:", counts_003)

cur.execute("SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'ix_%'")
indexes = [r[0] for r in cur.fetchall()]
print("Created indexes at 003:", sorted(indexes))

# Verify data intact
cur.execute("SELECT email FROM users ORDER BY id")
users = [r[0] for r in cur.fetchall()]
assert users == ['author@test.local', 'mod@test.local'], f"Users mismatch: {users}"

cur.execute("SELECT action FROM decisions WHERE case_id = 'case-1'")
dec = cur.fetchone()[0]
assert dec == 'HIDE', f"Decision mismatch: {dec}"

cur.execute("SELECT count(*) FROM comment_likes WHERE comment_id = 'cmt-1'")
like_count = cur.fetchone()[0]
assert like_count == 1, f"Like count mismatch: {like_count}"

conn.close()
print("REC-02 PASS: Data preserved across 001 -> 002 -> 003 upgrades!")
