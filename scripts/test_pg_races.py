"""Concurrent race condition tests against real PostgreSQL using barriers."""
import os
import threading
import uuid
import httpx

BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")
ITERATIONS = 30


def get_auth_cookies(email, password):
    with httpx.Client(base_url=BASE_URL, timeout=10) as client:
        r = client.post("/api/auth/login", json={"email": email, "password": password})
        r.raise_for_status()
        return dict(r.cookies)


def test_concurrent_decisions():
    """Two moderators concurrently decide on the same case; exactly one wins."""
    mod1_cookies = get_auth_cookies("moderator@safespace.local", "LocalDemo-ChangeMe42!")
    mod2_cookies = get_auth_cookies("admin@safespace.local", "LocalDemo-ChangeMe42!")
    author_cookies = get_auth_cookies("author@safespace.local", "LocalDemo-ChangeMe42!")

    single_winner_count = 0

    for iteration in range(ITERATIONS):
        marker = uuid.uuid4().hex[:8]
        # 1. Author posts comment
        with httpx.Client(base_url=BASE_URL, cookies=author_cookies, timeout=10) as client:
            r = client.post(
                "/api/comments",
                json={"text": f"Race decision probe {marker}. You are an idiot."},
                headers={"Idempotency-Key": f"race-dec-{uuid.uuid4().hex}"},
            )
            assert r.status_code == 201, f"Comment submission failed: {r.status_code} {r.text}"
            comment = r.json()
            case_id = comment.get("case_id")
            assert case_id is not None, f"No case_id for comment {comment}"

        # 2. Open case to get initial version
        with httpx.Client(base_url=BASE_URL, cookies=mod1_cookies, timeout=10) as client:
            case = client.get(f"/api/cases/{case_id}").json()
            expected_version = case["version"]

        barrier = threading.Barrier(2)
        results = [None, None]

        def mod1_decide():
            barrier.wait()
            with httpx.Client(base_url=BASE_URL, cookies=mod1_cookies, timeout=10) as client:
                res = client.post(
                    f"/api/cases/{case_id}/decision",
                    json={"action": "HIDE", "reason": f"Mod1 race {marker}", "expected_version": expected_version},
                )
                results[0] = res.status_code

        def mod2_decide():
            barrier.wait()
            with httpx.Client(base_url=BASE_URL, cookies=mod2_cookies, timeout=10) as client:
                res = client.post(
                    f"/api/cases/{case_id}/decision",
                    json={"action": "APPROVE", "reason": f"Mod2 race {marker}", "expected_version": expected_version},
                )
                results[1] = res.status_code

        t1 = threading.Thread(target=mod1_decide)
        t2 = threading.Thread(target=mod2_decide)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        # Exactly one must be 200, one must be 409
        status_codes = sorted(results)
        assert status_codes == [200, 409], f"Iteration {iteration}: expected [200, 409], got {results}"
        single_winner_count += 1

        # Verify exactly one decision in DB
        with httpx.Client(base_url=BASE_URL, cookies=mod1_cookies, timeout=10) as client:
            decisions = client.get(f"/api/decisions?q={marker}").json()
            assert len(decisions) == 1, f"Expected 1 decision, found {len(decisions)}"

    print(f"Decision race: {single_winner_count}/{ITERATIONS} iterations had exactly 1 winner (HTTP 200) and 1 conflict (HTTP 409)!")


def test_concurrent_appeals():
    """Author clicks appeal concurrently; exactly one appeal succeeds."""
    author_cookies = get_auth_cookies("author@safespace.local", "LocalDemo-ChangeMe42!")
    mod_cookies = get_auth_cookies("admin@safespace.local", "LocalDemo-ChangeMe42!")

    single_appeal_count = 0

    for iteration in range(ITERATIONS):
        marker = uuid.uuid4().hex[:8]
        # 1. Author posts comment
        with httpx.Client(base_url=BASE_URL, cookies=author_cookies, timeout=10) as client:
            r = client.post(
                "/api/comments",
                json={"text": f"Race appeal probe {marker}. You are an idiot."},
                headers={"Idempotency-Key": f"race-app-{uuid.uuid4().hex}"},
            )
            assert r.status_code == 201, f"Comment failed: {r.text}"
            comment = r.json()
            comment_id = comment["id"]
            case_id = comment["case_id"]

        # 2. Moderator hides comment and closes case
        with httpx.Client(base_url=BASE_URL, cookies=mod_cookies, timeout=10) as client:
            case = client.get(f"/api/cases/{case_id}").json()
            r_dec = client.post(
                f"/api/cases/{case_id}/decision",
                json={"action": "HIDE", "reason": f"Hide probe {marker}", "expected_version": case["version"]},
            )
            assert r_dec.status_code == 200

        barrier = threading.Barrier(2)
        results = [None, None]

        def appeal_attempt(index):
            barrier.wait()
            with httpx.Client(base_url=BASE_URL, cookies=author_cookies, timeout=10) as client:
                res = client.post(
                    f"/api/comments/{comment_id}/appeal",
                    json={"reason": f"Appeal reason {index} - {marker}"},
                )
                results[index] = res.status_code

        t1 = threading.Thread(target=appeal_attempt, args=(0,))
        t2 = threading.Thread(target=appeal_attempt, args=(1,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        status_codes = sorted(results)
        assert status_codes == [200, 409], f"Iteration {iteration}: expected [200, 409], got {results}"
        single_appeal_count += 1

    print(f"Appeal race: {single_appeal_count}/{ITERATIONS} iterations had exactly 1 winner (HTTP 200) and 1 conflict (HTTP 409)!")


if __name__ == "__main__":
    print("=== Testing Concurrent Decision Race (30 iterations) ===")
    test_concurrent_decisions()
    print("\n=== Testing Concurrent Appeal Race (30 iterations) ===")
    test_concurrent_appeals()
    print("\nALL POSTGRESQL CONCURRENT RACE TESTS PASSED!")
