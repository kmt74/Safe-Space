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
    """RACE-01: Two moderators concurrently decide on the same case; exactly one wins.
    Also verifies RACE-07: exactly 1 decision, 1 audit log, and 1 notification created.
    """
    mod1_cookies = get_auth_cookies("moderator@safespace.local", "LocalDemo-ChangeMe42!")
    mod2_cookies = get_auth_cookies("admin@safespace.local", "LocalDemo-ChangeMe42!")
    author_cookies = get_auth_cookies("author@safespace.local", "LocalDemo-ChangeMe42!")

    single_winner_count = 0

    with httpx.Client(base_url=BASE_URL, cookies=author_cookies, timeout=10) as author_client, \
         httpx.Client(base_url=BASE_URL, cookies=mod1_cookies, timeout=10) as mod1_client, \
         httpx.Client(base_url=BASE_URL, cookies=mod2_cookies, timeout=10) as mod2_client:

        for iteration in range(ITERATIONS):
            marker = uuid.uuid4().hex[:8]
            # 1. Author posts comment
            r = author_client.post(
                "/api/comments",
                json={"text": f"Race decision probe {marker}. You are an idiot."},
                headers={"Idempotency-Key": f"race-dec-{uuid.uuid4().hex}"},
            )
            assert r.status_code == 201, f"Comment submission failed: {r.status_code} {r.text}"
            comment = r.json()
            case_id = comment.get("case_id")
            assert case_id is not None, f"No case_id for comment {comment}"

            # 2. Open case to get initial version
            case = mod1_client.get(f"/api/cases/{case_id}").json()
            expected_version = case["version"]

            barrier = threading.Barrier(2)
            results = [None, None]

            def mod1_decide():
                barrier.wait(timeout=5)
                with httpx.Client(base_url=BASE_URL, cookies=mod1_cookies, timeout=10) as client:
                    res = client.post(
                        f"/api/cases/{case_id}/decision",
                        json={"action": "HIDE", "reason": f"Mod1 race {marker}", "expected_version": expected_version},
                    )
                    results[0] = res.status_code

            def mod2_decide():
                barrier.wait(timeout=5)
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
            t1.join(timeout=10)
            t2.join(timeout=10)

            # Exactly one must be 200, one must be 409
            status_codes = sorted(results)
            assert status_codes == [200, 409], f"Iteration {iteration}: expected [200, 409], got {results}"
            single_winner_count += 1

            # Verify exactly one decision in DB
            decisions = mod1_client.get(f"/api/decisions?q={marker}").json()
            assert len(decisions) == 1, f"Expected 1 decision, found {len(decisions)}"

            # Verify exactly 1 audit record for this decision (admin required)
            audits = mod2_client.get(f"/api/audit?object_id={comment['id']}").json()
            matched_audits = [a for a in audits if a.get("event") == "MODERATOR_DECISION"]
            assert len(matched_audits) == 1, f"Expected 1 decision audit, found {len(matched_audits)}"

            # Verify exactly 1 notification for the author
            notifs = author_client.get("/api/notifications").json()
            matched_notifs = [n for n in notifs if marker in n.get("message", "")]
            assert len(matched_notifs) == 1, f"Expected 1 notification, found {len(matched_notifs)}"

    print(f"RACE-01 & RACE-07: {single_winner_count}/{ITERATIONS} iterations had exactly 1 winner (HTTP 200), 1 conflict (HTTP 409), exactly 1 decision, 1 audit, 1 notification!")


def test_concurrent_appeals():
    """RACE-04: Author clicks appeal concurrently; exactly one appeal succeeds."""
    author_cookies = get_auth_cookies("author@safespace.local", "LocalDemo-ChangeMe42!")
    mod_cookies = get_auth_cookies("admin@safespace.local", "LocalDemo-ChangeMe42!")

    single_appeal_count = 0

    with httpx.Client(base_url=BASE_URL, cookies=author_cookies, timeout=10) as author_client, \
         httpx.Client(base_url=BASE_URL, cookies=mod_cookies, timeout=10) as mod_client:

        for iteration in range(ITERATIONS):
            marker = uuid.uuid4().hex[:8]
            # 1. Author posts comment
            r = author_client.post(
                "/api/comments",
                json={"text": f"Race appeal probe {marker}. You are an idiot."},
                headers={"Idempotency-Key": f"race-app-{uuid.uuid4().hex}"},
            )
            assert r.status_code == 201, f"Comment failed: {r.text}"
            comment = r.json()
            comment_id = comment["id"]
            case_id = comment["case_id"]

            # 2. Moderator hides comment and closes case
            case = mod_client.get(f"/api/cases/{case_id}").json()
            r_dec = mod_client.post(
                f"/api/cases/{case_id}/decision",
                json={"action": "HIDE", "reason": f"Hide probe {marker}", "expected_version": case["version"]},
            )
            assert r_dec.status_code == 200

            barrier = threading.Barrier(2)
            results = [None, None]

            def appeal_attempt(index):
                barrier.wait(timeout=5)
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
            t1.join(timeout=10)
            t2.join(timeout=10)

            status_codes = sorted(results)
            assert status_codes == [200, 409], f"Iteration {iteration}: expected [200, 409], got {results}"
            single_appeal_count += 1

    print(f"RACE-04: {single_appeal_count}/{ITERATIONS} iterations had exactly 1 winner (HTTP 200) and 1 conflict (HTTP 409)!")


def test_closed_case_and_stale_decision():
    """RACE-05: Decision attempt on an already CLOSED case or with stale version must be rejected with 409."""
    mod_cookies = get_auth_cookies("admin@safespace.local", "LocalDemo-ChangeMe42!")
    author_cookies = get_auth_cookies("author@safespace.local", "LocalDemo-ChangeMe42!")

    passed_count = 0
    test_rounds = 10

    with httpx.Client(base_url=BASE_URL, cookies=author_cookies, timeout=10) as author_client, \
         httpx.Client(base_url=BASE_URL, cookies=mod_cookies, timeout=10) as mod_client:

        for iteration in range(test_rounds):
            marker = uuid.uuid4().hex[:8]
            # 1. Post comment
            r = author_client.post(
                "/api/comments",
                json={"text": f"Closed case test {marker}. Toxic content here."},
                headers={"Idempotency-Key": f"closed-{uuid.uuid4().hex}"},
            )
            assert r.status_code == 201
            case_id = r.json()["case_id"]

            # 2. Get initial version
            case = mod_client.get(f"/api/cases/{case_id}").json()
            initial_version = case["version"]

            # 3. First decision succeeds and CLOSES the case
            r1 = mod_client.post(
                f"/api/cases/{case_id}/decision",
                json={"action": "HIDE", "reason": f"Initial close {marker}", "expected_version": initial_version},
            )
            assert r1.status_code == 200, f"Expected 200, got {r1.status_code}"
            assert r1.json()["status"] == "CLOSED"

            # 4. Attempt second decision using stale version -> MUST FAIL 409
            r_stale = mod_client.post(
                f"/api/cases/{case_id}/decision",
                json={"action": "APPROVE", "reason": f"Stale attempt {marker}", "expected_version": initial_version},
            )
            assert r_stale.status_code == 409, f"Expected 409 on stale version, got {r_stale.status_code}"

            # 5. Attempt third decision using latest version on CLOSED case -> MUST FAIL 409
            latest_version = r1.json()["version"]
            r_closed = mod_client.post(
                f"/api/cases/{case_id}/decision",
                json={"action": "APPROVE", "reason": f"Closed attempt {marker}", "expected_version": latest_version},
            )
            assert r_closed.status_code == 409, f"Expected 409 on closed case, got {r_closed.status_code}"
            passed_count += 1

    print(f"RACE-05: {passed_count}/{test_rounds} rounds passed: both stale version and CLOSED case correctly returned HTTP 409!")


if __name__ == "__main__":
    print("=== Testing RACE-01 & RACE-07: Concurrent Decision Race & Trace Verification ===")
    test_concurrent_decisions()
    print("\n=== Testing RACE-04: Concurrent Appeal Race ===")
    test_concurrent_appeals()
    print("\n=== Testing RACE-05: Closed Case & Stale Version Rejection ===")
    test_closed_case_and_stale_decision()
    print("\nALL POSTGRESQL CONCURRENT RACE TESTS COMPLETED SUCCESSFULLY!")
