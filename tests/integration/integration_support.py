import os
import subprocess
import time
import uuid
from pathlib import Path

import httpx


ROOT = Path(__file__).resolve().parents[2]
BASE_URL = os.getenv("SAFESPACE_TEST_API_URL", "http://127.0.0.1:18000").rstrip("/")
ML_CONTROL_URL = "http://127.0.0.1:19001"
LLM_CONTROL_URL = "http://127.0.0.1:19002"
CONTROL_TOKEN = "integration-test-control-token"
MODERATOR_EMAIL = os.getenv("SAFESPACE_TEST_MODERATOR_EMAIL", "moderator@integration.test")
MODERATOR_PASSWORD = os.getenv("SAFESPACE_TEST_MODERATOR_PASSWORD", "Integration-Test-Only42!")


def docker_compose(*args, check=True, timeout=30):
    result = subprocess.run(
        ["docker", "compose", "-f", "deploy/compose/test.yml", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if check and result.returncode:
        raise AssertionError(
            f"docker compose {' '.join(args)} failed ({result.returncode}):\n"
            f"{result.stdout}\n{result.stderr}"
        )
    return result


def run_in_api_container(code):
    result = docker_compose(
        "exec", "-T", "api", "python", "-c", code, timeout=30
    )
    return result.stdout.strip()


def run_sql(statement):
    return run_in_api_container(
        "from backend.db import engine; "
        f"c=engine.connect(); c.exec_driver_sql({statement!r}); c.commit(); c.close()"
    )


def set_fault(url, mode):
    response = httpx.put(
        f"{url}/__control",
        headers={"X-Test-Control-Token": CONTROL_TOKEN},
        json={"mode": mode},
        timeout=5,
    )
    assert response.status_code == 200, response.text
    return response.json()


def read_fault(url):
    response = httpx.get(
        f"{url}/__control",
        headers={"X-Test-Control-Token": CONTROL_TOKEN},
        timeout=5,
    )
    assert response.status_code == 200, response.text
    return response.json()


def make_author():
    client = httpx.Client(base_url=BASE_URL, timeout=20)
    marker = uuid.uuid4().hex
    response = client.post(
        "/api/auth/register",
        json={
            "email": f"author-{marker}@integration.test",
            "password": "Integration-Author-Only42!",
            "name": f"Integration Author {marker[:8]}",
        },
    )
    assert response.status_code == 201, response.text
    return client, marker


def make_moderator():
    return make_user(
        MODERATOR_EMAIL,
        MODERATOR_PASSWORD,
    )[0]


def make_second_moderator():
    return make_user("moderator-2@integration.test", "Integration-Test-Only43!")[0]


def make_admin():
    return make_user("admin@integration.test", "Integration-Test-Admin42!")[0]


def make_moderator_with_identity():
    return make_user(MODERATOR_EMAIL, MODERATOR_PASSWORD)


def make_second_moderator_with_identity():
    return make_user("moderator-2@integration.test", "Integration-Test-Only43!")


def make_admin_with_identity():
    return make_user("admin@integration.test", "Integration-Test-Admin42!")


def make_user(email, password):
    client = httpx.Client(base_url=BASE_URL, timeout=10)
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return client, response.json()


def run_concurrently(*operations):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    barrier = Barrier(len(operations) + 1)

    def run(operation):
        barrier.wait(timeout=10)
        return operation()

    with ThreadPoolExecutor(max_workers=len(operations)) as pool:
        futures = [pool.submit(run, operation) for operation in operations]
        barrier.wait(timeout=10)
        return [future.result(timeout=30) for future in futures]


def submit_comment(client, marker, text=None):
    text = text or f"You are an idiot and your ideas are stupid. Test {marker}."
    response = client.post(
        "/api/comments",
        json={"text": text, "language": "en"},
        headers={"Idempotency-Key": f"fault-{marker}"},
    )
    return response, text


def poll_until(callback, predicate, timeout=30, interval=0.25, description="condition"):
    deadline = time.monotonic() + timeout
    last_value = None
    while time.monotonic() < deadline:
        last_value = callback()
        if predicate(last_value):
            return last_value
        time.sleep(interval)
    raise AssertionError(f"Timed out waiting for {description}; last value: {last_value!r}")
