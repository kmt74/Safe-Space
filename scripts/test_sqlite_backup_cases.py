"""Verify SQLite backup and restore edge cases (REC-03)."""
import subprocess
import sys
import time
import sqlite3
from pathlib import Path

db = Path('logs/evaluation/be-final/upgrade.db')
backup1 = Path('logs/evaluation/be-final/backup1.db')
restore1 = Path('logs/evaluation/be-final/restore1.db')

for f in (backup1, restore1):
    if f.exists():
        f.unlink()

# 1. Normal backup & restore
print('--- Case 1: Normal Backup & Restore ---')
res_backup = subprocess.run(
    [sys.executable, 'scripts/sqlite_backup.py', 'backup', '--source', str(db), '--output', str(backup1)],
    capture_output=True, text=True, check=True
)
print('Backup result:', res_backup.stdout.strip())

res_restore = subprocess.run(
    [sys.executable, 'scripts/sqlite_backup.py', 'restore', '--source', str(backup1), '--output', str(restore1)],
    capture_output=True, text=True, check=True
)
print('Restore result:', res_restore.stdout.strip())

# 2. Reject existing --output
print('--- Case 2: Reject existing output ---')
res_exist = subprocess.run(
    [sys.executable, 'scripts/sqlite_backup.py', 'restore', '--source', str(backup1), '--output', str(restore1)],
    capture_output=True, text=True
)
print('Exit code on existing file:', res_exist.returncode)
print('Error output:', res_exist.stderr.strip()[:100])
assert res_exist.returncode != 0, "Should have failed when output file exists"

# 3. Corrupted 1 byte
print('--- Case 3: Reject corrupted backup (1 byte modified) ---')
corrupted = Path('logs/evaluation/be-final/corrupted_backup.db')
data = bytearray(backup1.read_bytes())
# Corrupt a byte in the database content
data[100] = (data[100] + 1) % 256
corrupted.write_bytes(data)

restore_corrupted = Path('logs/evaluation/be-final/restore_corrupted.db')
if restore_corrupted.exists():
    restore_corrupted.unlink()
res_corr = subprocess.run(
    [sys.executable, 'scripts/sqlite_backup.py', 'restore', '--source', str(corrupted), '--output', str(restore_corrupted)],
    capture_output=True, text=True
)
print('Exit code on corrupted backup:', res_corr.returncode)
print('Error output on corruption:', res_corr.stderr.strip()[:100])
assert res_corr.returncode != 0, "Should have failed on corrupted backup"

# 4. RPO demonstration (data added after backup)
print('--- Case 4: RPO test (data added after backup) ---')
conn = sqlite3.connect(str(db))
cur = conn.cursor()
cur.execute(
    "INSERT INTO comments (id, author_id, text, status, content_version, idempotency_key, created) "
    "VALUES ('cmt-rpo', 'usr-1', 'Post-backup comment', 'PUBLISHED', 1, 'key-rpo', ?)",
    (time.time(),)
)
conn.commit()
conn.close()

conn_restore = sqlite3.connect(str(restore1))
cur_r = conn_restore.cursor()
cur_r.execute("SELECT count(*) FROM comments WHERE id = 'cmt-rpo'")
count_rpo = cur_r.fetchone()[0]
conn_restore.close()
print('Post-backup comment in restored DB count:', count_rpo)
assert count_rpo == 0, 'Restored database must not have post-backup writes'
print('RPO invariant confirmed: transactions after backup time T are not in snapshot T')

print('REC-03 SQLite ALL 4 CASES PASS!')
