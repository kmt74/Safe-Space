"""Exercise submission, moderation, brief, decision, audit, and notification via HTTP."""

import argparse
import getpass
import json
import os
import sys
import time
import uuid

import httpx


class SmokeFailure(Exception):
    pass


def require_ok(response, expected, step):
    if response.status_code != expected:
        raise SmokeFailure(f"{step} returned HTTP {response.status_code}")
    return response.json()


def login(client, email, password, label):
    require_ok(
        client.post("/api/auth/login", json={"email": email, "password": password}),
        200,
        f"{label} login",
    )
    return require_ok(client.get("/api/auth/me"), 200, f"{label} identity")


def wait_for_case(user_client, comment_id, deadline):
    while time.monotonic() < deadline:
        comment = require_ok(user_client.get(f"/api/comments/{comment_id}"), 200, "comment status")
        if comment.get("case_id"):
            return comment["case_id"]
        time.sleep(1)
    raise SmokeFailure("No review case was created before the timeout")


def wait_for_brief(mod_client, case_id, deadline):
    while time.monotonic() < deadline:
        briefs = require_ok(mod_client.get(f"/api/cases/{case_id}/briefs"), 200, "brief history")
        if briefs:
            latest = briefs[0]
            if latest["status"] in ("READY", "FAILED"):
                return latest
            if latest["status"] == "STALE":
                raise SmokeFailure("The current brief became stale")
        time.sleep(1)
    raise SmokeFailure("Brief remained queued or running until the timeout")


def run(args):
    report = {"status": "FAIL", "ids": {}, "timings_seconds": {}, "checks": {}}
    started = time.monotonic()
    try:
        user_password = os.getenv("SMOKE_USER_PASSWORD") or getpass.getpass("Author password: ")
        mod_password = os.getenv("SMOKE_MOD_PASSWORD") or getpass.getpass(
            "Moderator/admin password: "
        )
        deadline = time.monotonic() + args.timeout
        with (
            httpx.Client(base_url=args.base_url.rstrip("/"), timeout=10) as user_client,
            httpx.Client(base_url=args.base_url.rstrip("/"), timeout=10) as mod_client,
        ):
            stage_started = time.monotonic()
            author = login(user_client, args.user, user_password, "Author")
            moderator = login(mod_client, args.mod, mod_password, "Moderator")
            report["timings_seconds"]["login"] = round(time.monotonic() - stage_started, 3)
            if moderator["role"] not in ("moderator", "admin"):
                raise SmokeFailure("--mod account must have moderator or admin role")

            marker = uuid.uuid4().hex[:12]
            stage_started = time.monotonic()
            response = user_client.post(
                "/api/comments",
                json={
                    "text": f"You are an idiot and your ideas are stupid. SafeSpace smoke {marker}."
                },
                headers={"Idempotency-Key": f"smoke-workflow-{uuid.uuid4().hex}"},
            )
            comment = require_ok(response, 201, "comment submission")
            comment_id = comment["id"]
            report["ids"].update(
                author_id=author["id"], moderator_id=moderator["id"], comment_id=comment_id
            )
            report["timings_seconds"]["submission"] = round(time.monotonic() - stage_started, 3)

            stage_started = time.monotonic()
            case_id = comment.get("case_id") or wait_for_case(user_client, comment_id, deadline)
            report["ids"]["case_id"] = case_id
            case = require_ok(mod_client.post(f"/api/cases/{case_id}/open"), 200, "open case")
            report["timings_seconds"]["case_creation_and_open"] = round(
                time.monotonic() - stage_started, 3
            )

            stage_started = time.monotonic()
            if case.get("brief_unavailable_reason") == "POLICY_UNAVAILABLE":
                brief = {"status": "UNAVAILABLE", "error": "POLICY_UNAVAILABLE"}
            else:
                brief = wait_for_brief(mod_client, case_id, deadline)
            report["timings_seconds"]["brief"] = round(time.monotonic() - stage_started, 3)
            report["checks"]["brief"] = brief["status"]
            if brief.get("id"):
                report["ids"]["brief_id"] = brief["id"]
            if brief.get("error"):
                report["checks"]["brief_error"] = brief["error"]

            stage_started = time.monotonic()
            decision = require_ok(
                mod_client.post(
                    f"/api/cases/{case_id}/decision",
                    json={
                        "action": "HIDE",
                        "reason": f"SafeSpace smoke workflow {marker}; automated test decision.",
                        "expected_version": case["version"],
                    },
                ),
                200,
                "moderator decision",
            )
            report["checks"]["decision"] = decision["status"]
            report["timings_seconds"]["decision"] = round(time.monotonic() - stage_started, 3)
            stage_started = time.monotonic()
            decisions = require_ok(
                mod_client.get(
                    "/api/decisions", params={"actor_id": moderator["id"], "limit": 100}
                ),
                200,
                "decision verification",
            )
            report["checks"]["decision_record"] = any(
                row["case_id"] == case_id for row in decisions
            )
            if not report["checks"]["decision_record"]:
                raise SmokeFailure("Decision was not found in decision history")

            notifications = require_ok(
                user_client.get("/api/notifications", params={"limit": 100}),
                200,
                "notification verification",
            )
            report["checks"]["notification"] = any(
                row["comment_id"] == comment_id for row in notifications
            )
            if not report["checks"]["notification"]:
                raise SmokeFailure("No notification was found for the smoke comment")

            audit = mod_client.get("/api/audit", params={"object_id": comment_id, "limit": 100})
            if audit.status_code == 200:
                events = audit.json()
                report["checks"]["audit"] = any(
                    row["event"] == "MODERATOR_DECISION" and row["object_id"] == comment_id
                    for row in events
                )
            elif audit.status_code == 403:
                report["checks"]["audit"] = "NOT_RUN: --mod account is not an admin"
            else:
                raise SmokeFailure(f"Audit verification returned HTTP {audit.status_code}")
            if report["checks"]["audit"] is not True:
                raise SmokeFailure(
                    "Audit verification did not pass; use an admin-capable --mod account"
                )
            report["timings_seconds"]["verification"] = round(time.monotonic() - stage_started, 3)

        if report["checks"]["brief"] in ("FAILED", "UNAVAILABLE"):
            report["checks"]["brief_unavailable"] = True
        report["status"] = "PASS"
    except (httpx.HTTPError, SmokeFailure, ValueError) as exc:
        report["error"] = str(exc)
    report["timings_seconds"]["total"] = round(time.monotonic() - started, 3)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url", required=True, help="API base URL, e.g. http://localhost:8000"
    )
    parser.add_argument("--user", required=True, help="Existing author account email")
    parser.add_argument("--mod", required=True, help="Existing moderator/admin account email")
    parser.add_argument(
        "--timeout", type=int, default=60, help="Overall case/brief timeout in seconds"
    )
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout must be positive")
    result = run(args)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
