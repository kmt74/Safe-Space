"""Verify REC-06: Checkout old commit 7baec88 and run smoke/API on revision 003 DB."""
import os
import subprocess
import sys
import time
import httpx

OLD_DIR = r"D:\PTUDHM\old-7baec88"
PYTHON_EXE = sys.executable

env = os.environ.copy()
env["PYTHONPATH"] = "."
env["DATABASE_URL"] = "sqlite:///./data/safespace.db"

# Start uvicorn server in old worktree
proc = subprocess.Popen(
    [PYTHON_EXE, "-m", "uvicorn", "backend.api:app", "--port", "8010", "--log-level", "warning"],
    cwd=OLD_DIR,
    env=env,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
)

try:
    time.sleep(3)
    # Check health
    with httpx.Client(base_url="http://127.0.0.1:8010", timeout=10) as client:
        r = client.get("/api/health")
        print("API /api/health status:", r.status_code, r.json())
        assert r.status_code == 200, f"Expected 200, got {r.status_code}"

        # Test login
        r_login = client.post(
            "/api/auth/login",
            json={"email": "author@safespace.local", "password": "LocalDemo-ChangeMe42!"},
        )
        print("Login status:", r_login.status_code, "Set-Cookie:", "session" in r_login.headers.get("set-cookie", ""))
        assert r_login.status_code == 200, f"Login failed: {r_login.status_code} {r_login.text}"

        # Submit comment
        cookies = dict(r_login.cookies)
        r_post = client.post(
            "/api/comments",
            json={"text": "Smoke test on rollback commit 7baec88."},
            cookies=cookies,
            headers={"Idempotency-Key": "smoke-old-7baec88-1"},
        )
        print("Post comment status:", r_post.status_code, r_post.json())
        assert r_post.status_code == 201, f"Post comment failed: {r_post.status_code}"

        comment = r_post.json()
        print("REC-06 smoke on old commit 7baec88 with DB revision 003: SUCCESSFUL!")
finally:
    proc.terminate()
    proc.wait()
