import copy
import json
import os
import sqlite3
import subprocess
import sys

import httpx
import pytest
from conftest import FakeML, comment, login
from fastapi.testclient import TestClient

from backend import jobs, services
from backend.api import app
from backend.config import settings
from backend.db import Session, make_engine
from backend.models import BriefJob, Comment, Notification, ReviewCase
from backend.releases import load_release, seal
from backend.schemas import MLResponse, validate_brief
from scripts.sqlite_backup import copy_database


def test_database_errors_redact_parameters_and_create_sqlite_parent(tmp_path):
    from sqlalchemy.exc import IntegrityError

    engine = make_engine("sqlite:///" + (tmp_path / "nested" / "database.db").as_posix())
    secret = "private-account-value-must-not-appear-in-logs"
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("CREATE TABLE secrets (value TEXT UNIQUE)")
            connection.exec_driver_sql("INSERT INTO secrets VALUES (?)", (secret,))
        with pytest.raises(IntegrityError) as error, engine.begin() as connection:
            connection.exec_driver_sql("INSERT INTO secrets VALUES (?)", (secret,))
        assert secret not in str(error.value)
        assert "parameters hidden" in str(error.value)
    finally:
        engine.dispose()


def test_bad_ml_contract_never_publishes(client, monkeypatch):
    # Exercise every malformed model response, independently of duplicate/burst admission.
    monkeypatch.setattr(settings, "spam_enabled", False)
    login(client)
    mutations = [
        lambda d: d.update(content_version=999),
        lambda d: d.update(content_version=True),
        lambda d: d["scores"].update(toxic=True),
        lambda d: d["scores"].update(toxic=float("inf")),
        lambda d: d["scores"].pop("threat"),
        lambda d: d.update(mode="baseline"),
        lambda d: d.update(threshold_version="different"),
        lambda d: d.update(release_id="different"),
        lambda d: d.update(inference_ms=-1),
        lambda d: d.pop("content_version"),
    ]
    for i, mutate in enumerate(mutations):

        class InvalidML(FakeML):
            def post(self, url, json, **kwargs):
                response = super().post(url, json, **kwargs)
                data = response.json()
                mutate(data)
                # httpx JSON serialization deliberately rejects Infinity; validate it separately below.
                if i == 3:
                    with pytest.raises(ValueError):
                        MLResponse.model_validate(data)
                    data["scores"]["toxic"] = -1
                return httpx.Response(200, json=data, request=httpx.Request("POST", url))

        monkeypatch.setattr(services.httpx, "Client", InvalidML)
        result = comment(client, "A respectful discussion.", key=f"invalid-contract-{i}")
        assert result["status"] == "UNANALYZED"
        assert result["prediction"]["scores"] is None
        assert result["case_id"]
    assert client.get("/api/comments").json() == []


def test_brief_rejects_blank_fields_and_unsupported_hide():
    snapshot = {"text": "Hello world", "policy": {"clauses": [{"id": "P01"}]}}
    valid = {
        "summary": "Greeting",
        "observed_evidence": [],
        "ai_assessment": "No direct violation",
        "matched_policy_clauses": [],
        "suggested_action": "APPROVE",
        "points_to_check": [],
    }
    assert validate_brief(valid, snapshot)
    for name in ("summary", "ai_assessment"):
        with pytest.raises(ValueError):
            validate_brief({**valid, name: " \n\t "}, snapshot)
    with pytest.raises(ValueError):
        validate_brief({**valid, "suggested_action": "HIDE"}, snapshot)
    with pytest.raises(ValueError):
        validate_brief({**valid, "points_to_check": ["   "]}, snapshot)


def test_old_hidden_comment_and_notification_remain_accessible(client):
    author = login(client)
    old = comment(client)
    login(client, "mod@test.local")
    case = client.post(f"/api/cases/{old['case_id']}/open").json()
    assert (
        client.post(
            f"/api/cases/{case['id']}/decision",
            json={
                "action": "HIDE",
                "reason": "Direct personal insult",
                "expected_version": case["version"],
            },
        ).status_code
        == 200
    )
    with Session() as db:
        for i in range(105):
            db.add(
                Comment(
                    author_id=author["id"],
                    text=f"Newer saved comment {i}",
                    status="PUBLISHED",
                    idempotency_key=f"old-history-{i}",
                )
            )
            db.add(Notification(user_id=author["id"], comment_id=old["id"], message=f"Update {i}"))
        db.commit()
    login(client)
    first = client.get("/api/comments/mine?limit=100").json()
    second = client.get("/api/comments/mine?limit=100&offset=100").json()
    assert old["id"] not in {c["id"] for c in first}
    assert old["id"] in {c["id"] for c in second}
    assert client.get("/api/comments/mine?status=HIDDEN").json()[0]["id"] == old["id"]
    assert client.get(f"/api/comments/{old['id']}").json()["status"] == "HIDDEN"
    assert client.get("/api/notifications?offset=100").json()
    assert (
        client.post(
            f"/api/comments/{old['id']}/appeal", json={"reason": "This was a quotation."}
        ).status_code
        == 200
    )
    login(client, "other@test.local")
    assert client.get(f"/api/comments/{old['id']}").status_code == 404
    assert client.get(f"/api/cases/{case['id']}/briefs").status_code == 403


def test_appeal_snapshot_and_history_are_versioned(client, monkeypatch):
    login(client)
    c = comment(client)
    login(client, "mod@test.local")
    case = client.post(f"/api/cases/{c['case_id']}/open").json()
    old_job = case["brief"]["id"]
    jobs.process_job(old_job)
    assert (
        client.post(
            f"/api/cases/{case['id']}/decision",
            json={
                "action": "HIDE",
                "reason": "Direct insult under P01",
                "expected_version": case["version"],
            },
        ).status_code
        == 200
    )
    login(client)
    assert (
        client.post(
            f"/api/comments/{c['id']}/appeal", json={"reason": "I was quoting another person."}
        ).status_code
        == 200
    )
    login(client, "mod@test.local")
    case = client.post(f"/api/cases/{case['id']}/open").json()
    with Session() as db:
        snapshot = db.get(BriefJob, case["brief"]["id"]).snapshot
        assert snapshot["review_context"]["appeal"]["reason"] == "I was quoting another person."
        assert snapshot["review_context"]["appeal"]["decision"]["action"] == "HIDE"
        assert snapshot["review_context"]["appeal"]["claim_is_unverified"]
        assert "email" not in json.dumps(snapshot)
    # Redeploy changed defaults: this already queued job must still use the pinned demo provider.
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    jobs.process_job(case["brief"]["id"])
    current = client.get(f"/api/cases/{case['id']}").json()["brief"]
    assert current["status"] == "READY" and current["provider"] == "demo"
    history = client.get(f"/api/cases/{case['id']}/briefs").json()
    assert len(history) == 2
    assert next(j for j in history if j["id"] == old_job)["status"] == "STALE"
    assert next(j for j in history if j["id"] == current["id"])["is_current"]


def test_admin_can_review_and_search_decisions(client):
    login(client)
    c = comment(client)
    admin = login(client, "admin@test.local")
    case = client.post(f"/api/cases/{c['case_id']}/open").json()
    wrong = client.post(
        f"/api/cases/{case['id']}/decision",
        json={
            "action": "UPHELD",
            "reason": "Invalid action for review",
            "expected_version": case["version"],
        },
    )
    assert wrong.status_code == 422
    assert client.get(f"/api/cases/{case['id']}").json()["version"] == case["version"]
    response = client.post(
        f"/api/cases/{case['id']}/decision",
        json={
            "action": "APPROVE",
            "reason": "Quotation is acceptable",
            "expected_version": case["version"],
        },
    )
    assert response.status_code == 200
    decisions = client.get(
        f"/api/decisions?actor_id={admin['id']}&q=Quotation&policy_version=1"
    ).json()
    assert len(decisions) == 1 and decisions[0]["case_id"] == case["id"]
    assert len(client.get("/api/audit?event=MODERATOR_DECISION&q=Quotation").json()) == 1
    assert client.get("/api/cases?status=closed&priority=2&q=idiot").json()
    assert client.get("/api/cases?offset=-1").status_code == 422


def test_missing_policy_has_explicit_unavailable_state(client):
    login(client)
    c = comment(client)
    with Session() as db:
        db.get(ReviewCase, c["case_id"]).policy_version = None
        db.commit()
    login(client, "mod@test.local")
    result = client.get(f"/api/cases/{c['case_id']}").json()
    assert result["brief"] is None
    assert result["brief_unavailable_reason"] == "POLICY_UNAVAILABLE"
    assert client.post(f"/api/cases/{c['case_id']}/brief").status_code == 503
    result = client.post(
        f"/api/cases/{c['case_id']}/decision",
        json={
            "action": "REQUEST_MORE_REVIEW",
            "reason": "Wait for policy clarification",
            "expected_version": result["version"],
        },
    )
    assert result.status_code == 200


def test_release_is_immutable_in_process_and_detects_corruption(tmp_path):
    manifest = copy.deepcopy(services.release_config())
    manifest["mode"] = "baseline"
    manifest["model_version"] = "test-baseline"
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    (tmp_path / "model.joblib").write_bytes(b"trusted-file-placeholder")
    sealed = seal(tmp_path)
    assert sealed["artifact_sha256"]["model.joblib"]
    (tmp_path / "model.joblib").write_bytes(b"tampered")
    assert load_release("baseline", str(tmp_path)) == sealed  # cached until coordinated restart
    load_release.cache_clear()
    with pytest.raises(ValueError, match="checksum"):
        load_release("baseline", str(tmp_path))


def test_migration_upgrade_and_sqlite_restore(tmp_path):
    source = tmp_path / "original.db"
    environment = {**os.environ, "DATABASE_URL": "sqlite:///" + source.as_posix()}
    for revision in ("002", "head"):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "config/alembic.ini", "upgrade", revision],
            env=environment,
            capture_output=True,
            text=True,
            timeout=45,
        )
        assert result.returncode == 0, result.stderr
        if revision == "002":
            with sqlite3.connect(source) as db:
                db.execute(
                    "INSERT INTO users(id,name,email,password_hash,role) VALUES('u','Author','test@example.local','hash','author')"
                )
                db.execute(
                    "INSERT INTO comments(id,author_id,text,status,content_version,idempotency_key,created) VALUES('c','u','Saved content','PUBLISHED',1,'migration-key',1)"
                )
    with sqlite3.connect(source) as db:
        assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "012"
        assert db.execute(
            "SELECT name FROM sqlite_master WHERE name='ix_comments_author_created'"
        ).fetchone()
    backup = tmp_path / "backup.db"
    restored = tmp_path / "restored.db"
    assert copy_database(source, backup)["counts"]["comments"] == 1
    assert copy_database(backup, restored)["counts"]["comments"] == 1
    with sqlite3.connect(restored) as db:
        assert db.execute("SELECT text FROM comments").fetchone()[0] == "Saved content"
    with pytest.raises(ValueError):
        copy_database(backup, source)


def test_public_registration_can_be_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "registration_enabled", False)
    assert client.get("/api/health").json()["registration_enabled"] is False
    response = client.post(
        "/api/auth/register",
        json={"name": "New user", "email": "new@example.local", "password": "SomePassword42!"},
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "provider,model_field,model",
    [
        (provider, model_field, model)
        for provider, model_field in (
            ("gemini", "gemini_model"),
            ("anthropic", "anthropic_model"),
            ("openrouter", "llm_model"),
        )
        for model in ("", "   ")
    ]
    + [("unsupported-provider", "gemini_model", "ignored-model")],
)
def test_unconfigured_llm_does_not_prevent_manual_review(monkeypatch, provider, model_field, model):
    # Set configuration before startup, then exercise the entire human-review path.
    monkeypatch.setattr(settings, "llm_provider", provider)
    monkeypatch.setattr(settings, model_field, model)
    monkeypatch.setattr(jobs, "_generate", lambda *a, **k: pytest.fail("No provider call expected"))
    with TestClient(app) as client:
        _unconfigured_manual_review(client)


def _unconfigured_manual_review(client):
    assert client.get("/api/health").status_code == 200
    login(client)
    c = comment(client)
    login(client, "mod@test.local")
    opened = client.post(f"/api/cases/{c['case_id']}/open")
    assert opened.status_code == 200
    case = opened.json()
    jobs.process_job(case["brief"]["id"])
    brief = client.get(f"/api/cases/{case['id']}").json()["brief"]
    assert brief["status"] == "FAILED"
    assert brief["error"] == "LLM_NOT_CONFIGURED"
    assert (
        client.post(
            f"/api/cases/{case['id']}/decision",
            json={
                "action": "HIDE",
                "reason": "Manual review without brief",
                "expected_version": case["version"],
            },
        ).status_code
        == 200
    )


@pytest.mark.parametrize(
    "provider,model_field,key_field",
    [
        ("gemini", "gemini_model", "gemini_api_key"),
        ("anthropic", "anthropic_model", "anthropic_api_key"),
        ("openrouter", "llm_model", "openrouter_api_key"),
    ],
)
def test_retry_after_configuring_model_preserves_failure_and_uses_new_selection(
    client, monkeypatch, provider, model_field, key_field
):
    monkeypatch.setattr(settings, "llm_provider", provider)
    monkeypatch.setattr(settings, model_field, "")
    login(client)
    c = comment(client)
    login(client, "mod@test.local")
    opened = client.post(f"/api/cases/{c['case_id']}/open").json()
    old_id = opened["brief"]["id"]
    jobs.process_job(old_id)
    assert client.get(f"/api/cases/{opened['id']}").json()["brief"]["error"] == "LLM_NOT_CONFIGURED"

    monkeypatch.setattr(settings, model_field, "configured-model")
    monkeypatch.setattr(settings, key_field, "fixture-only-key")
    calls = []

    def generate(snapshot):
        calls.append(snapshot["metadata"]["generation"])
        return {
            "summary": "Cần xem xét nội dung.",
            "observed_evidence": [{"quote": "idiot", "explanation": "Trích dẫn từ bình luận."}],
            "ai_assessment": "Moderator cần đối chiếu policy.",
            "matched_policy_clauses": [],
            "suggested_action": "REQUEST_MORE_REVIEW",
            "points_to_check": ["Kiểm tra ngữ cảnh."],
        }, "configured-model"

    monkeypatch.setattr(jobs, "_generate", generate)
    retried = client.post(f"/api/cases/{opened['id']}/brief")
    assert retried.status_code == 200
    new_id = retried.json()["id"]
    assert new_id != old_id
    assert client.post(f"/api/cases/{opened['id']}/brief").json()["id"] == new_id
    jobs.process_job(new_id)
    with Session() as db:
        old, new = db.get(BriefJob, old_id), db.get(BriefJob, new_id)
        assert old.status == "FAILED" and old.error == "LLM_NOT_CONFIGURED"
        assert old.snapshot["metadata"]["generation"]["model"] == ""
        assert (
            new.status == "READY" and new.provider == provider and new.model == "configured-model"
        )
    assert len(calls) == 1 and calls[0]["provider"] == provider


def test_explicit_retry_upgrades_unsupported_prompt_without_rewriting_history(client):
    login(client)
    c = comment(client)
    login(client, "mod@test.local")
    case = client.post(f"/api/cases/{c['case_id']}/open").json()
    old_job = case["brief"]["id"]
    with Session() as db:
        job = db.get(BriefJob, old_job)
        snapshot = copy.deepcopy(job.snapshot)
        snapshot["metadata"]["generation"]["prompt_version"] = "unsupported-older-prompt"
        job.snapshot = snapshot
        db.commit()
    jobs.process_job(old_job)
    assert (
        client.get(f"/api/cases/{case['id']}").json()["brief"]["error"]
        == "PROMPT_VERSION_UNSUPPORTED"
    )
    retried = client.post(f"/api/cases/{case['id']}/brief").json()
    assert retried["id"] != old_job
    jobs.process_job(retried["id"])
    assert client.get(f"/api/cases/{case['id']}").json()["brief"]["status"] == "READY"
    history = client.get(f"/api/cases/{case['id']}/briefs").json()
    assert len(history) == 2
    assert (
        next(j for j in history if j["id"] == old_job)["prompt_version"]
        == "unsupported-older-prompt"
    )


def test_account_cli_creates_roles_and_revokes_sessions_on_password_change(client, monkeypatch):
    from backend import manage_user

    monkeypatch.setattr(manage_user.getpass, "getpass", lambda _: "NewAccountPassword42!")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "manage_user",
            "create",
            "--email",
            "newmod@test.local",
            "--name",
            "New moderator",
            "--role",
            "moderator",
        ],
    )
    manage_user.main()
    result = client.post(
        "/api/auth/login", json={"email": "newmod@test.local", "password": "NewAccountPassword42!"}
    )
    assert result.status_code == 200 and result.json()["role"] == "moderator"
    assert client.get("/api/cases").status_code == 200
    monkeypatch.setattr(manage_user.getpass, "getpass", lambda _: "RotatedAccountPass42!")
    monkeypatch.setattr(sys, "argv", ["manage_user", "password", "--email", "newmod@test.local"])
    manage_user.main()
    assert client.get("/api/auth/me").status_code == 401
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "newmod@test.local", "password": "NewAccountPassword42!"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "newmod@test.local", "password": "RotatedAccountPass42!"},
        ).status_code
        == 200
    )


def test_opening_legacy_case_preserves_old_brief_and_creates_pinned_job(client):
    login(client)
    c = comment(client)
    login(client, "mod@test.local")
    case = client.post(f"/api/cases/{c['case_id']}/open").json()
    old_job = case["brief"]["id"]
    jobs.process_job(old_job)
    with Session() as db:
        job = db.get(BriefJob, old_job)
        snapshot = copy.deepcopy(job.snapshot)
        snapshot["metadata"].pop("generation")
        job.snapshot = snapshot
        db.commit()
    reopened = client.post(f"/api/cases/{case['id']}/open").json()
    assert reopened["brief"]["id"] != old_job
    assert reopened["brief"]["prompt_version"] != "legacy-unpinned"
    history = client.get(f"/api/cases/{case['id']}/briefs").json()
    old = next(job for job in history if job["id"] == old_job)
    assert old["status"] == "STALE" and old["result"]
