from types import SimpleNamespace

import pytest
from conftest import comment, login
from sqlalchemy import func, select
from test_ml_fallback import configure_primary

from backend import circuit, fallback
from backend.circuit import CircuitBreaker, CircuitOpen, primary_circuit
from backend.config import settings
from backend.db import Session
from backend.dispatcher import tick
from backend.models import Audit, Comment, Notification, Prediction, ReviewCase
from backend.rules import observe_rules
from backend.services import analyze


def due(comment_id):
    with Session() as db:
        db.get(Comment, comment_id).analysis_next_attempt = 0
        db.commit()


def test_breaker_only_allows_one_probe_and_ignores_stale_responses(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(circuit, "time", SimpleNamespace(monotonic=lambda: now[0]))
    breaker = CircuitBreaker()
    stale = breaker.acquire()
    failed = breaker.acquire()
    breaker.complete(failed, False, 1, 20)
    breaker.complete(stale, True, 1, 20)
    with pytest.raises(CircuitOpen):
        breaker.acquire()
    now[0] = 121
    probe = breaker.acquire()
    assert breaker.snapshot()["state"] == "half_open"
    with pytest.raises(CircuitOpen):
        breaker.acquire()
    breaker.complete(probe, False, 1, 20)
    now[0] = 142
    probe = breaker.acquire()
    breaker.complete(probe, True, 1, 20)
    assert breaker.snapshot()["state"] == "closed"
    assert breaker.acquire()[1] is False


def test_open_breaker_skips_http_and_uses_fallback(client, monkeypatch):
    configure_primary(monkeypatch, "offline")
    monkeypatch.setattr(settings, "ml_circuit_failures", 1)
    # A cold TF-IDF import on Windows may exceed the normal 20-second cooldown.
    monkeypatch.setattr(settings, "ml_circuit_cooldown_seconds", 300)
    login(client)
    first = comment(client, "Thank you for sharing your thoughts.", key="breaker-one")
    assert first["prediction"]["mode"] == "baseline"

    from backend import services

    monkeypatch.setattr(
        services.httpx, "Client", lambda **kwargs: pytest.fail("HTTP circuit is open")
    )
    second = comment(client, "Thank you for sharing your thoughts.", key="breaker-two")
    assert second["prediction"]["mode"] == "baseline"
    with Session() as db:
        event = db.scalar(
            select(Audit).where(Audit.object_id == second["id"], Audit.event == "COMMENT_ROUTED")
        )
        assert event.details["primary_error"] == "ML_CIRCUIT_OPEN"


def test_api_startup_warms_fallback_once_even_when_primary_is_healthy(monkeypatch):
    monkeypatch.setattr(settings, "ml_mode", "transformer")
    monkeypatch.setattr(settings, "ml_fallback_enabled", True)
    monkeypatch.setattr(settings, "ml_fallback_model_dir", "./artifacts/current")
    fallback._baseline.cache_clear()
    load = fallback.joblib.load
    calls = []
    monkeypatch.setattr(
        fallback.joblib, "load", lambda path: (calls.append(str(path)), load(path))[1]
    )
    assert (
        fallback.verify_runtime(lambda: {"model_version": "healthy-primary"})["model_version"]
        == "healthy-primary"
    )
    assert fallback.fallback_status()["ready"] is True
    fallback.fallback_prediction("Thank you for your explanation.")
    assert len(calls) == 1


def test_deferred_content_recovers_without_a_moderation_case(client, monkeypatch, tmp_path):
    configure_primary(monkeypatch, "offline")
    monkeypatch.setattr(settings, "ml_fallback_model_dir", str(tmp_path / "missing"))
    login(client)
    result = comment(client, "Thank you for sharing your thoughtful explanation.")
    assert result["status"] == "PENDING_ANALYSIS"
    assert result["prediction"] is None and result["case_id"] is None
    analyze(result["id"])
    tick()
    with Session() as db:
        assert db.get(Comment, result["id"]).analysis_attempts == 1
    # State survives process restarts; a fresh circuit must not reset the DB retry budget.
    primary_circuit.reset()
    configure_primary(monkeypatch, 200)
    due(result["id"])
    tick()
    with Session() as db:
        assert db.get(Comment, result["id"]).status == "PUBLISHED"
        assert db.get(Comment, result["id"]).analysis_attempts == 2
        assert db.scalar(select(func.count()).select_from(ReviewCase)) == 0
        assert db.scalar(select(func.count()).select_from(Prediction)) == 1
        assert db.scalar(select(func.count()).select_from(Notification)) == 2


def test_retry_budget_exhaustion_opens_only_one_case(client, monkeypatch, tmp_path):
    configure_primary(monkeypatch, "offline")
    monkeypatch.setattr(settings, "ml_fallback_model_dir", str(tmp_path / "missing"))
    monkeypatch.setattr(settings, "ml_analysis_max_retries", 2)
    login(client)
    result = comment(client, "Thank you for the helpful discussion.")
    for _ in range(2):
        due(result["id"])
        primary_circuit.reset()
        tick()
    analyze(result["id"])
    tick()
    with Session() as db:
        item = db.get(Comment, result["id"])
        assert item.status == "UNANALYZED" and item.analysis_attempts == 3
        assert db.scalar(select(func.count()).select_from(ReviewCase)) == 1
        assert db.scalar(select(func.count()).select_from(Prediction)) == 1
        assert db.scalar(select(func.count()).select_from(Notification)) == 2


def test_deleted_pending_content_cannot_be_retried(client, monkeypatch, tmp_path):
    configure_primary(monkeypatch, "offline")
    monkeypatch.setattr(settings, "ml_fallback_model_dir", str(tmp_path / "missing"))
    login(client)
    result = comment(client, "Thank you for this thoughtful explanation.")
    assert client.delete("/api/comments/" + result["id"]).status_code == 200
    due(result["id"])
    tick()
    analyze(result["id"])
    with Session() as db:
        assert db.get(Comment, result["id"]).status == "DELETED"
        assert db.scalar(select(func.count()).select_from(Prediction)) == 0


def test_stale_analysis_cannot_consume_a_second_retry(client, monkeypatch):
    from backend import services

    configure_primary(monkeypatch, "offline")
    reentered = []

    def unavailable(text):
        if not reentered:
            reentered.append(True)
            with Session() as db:
                item_id = db.scalar(select(Comment.id).where(Comment.text == text))
            analyze(item_id)
        raise ValueError("Fallback unavailable")

    monkeypatch.setattr(services, "fallback_prediction", unavailable)
    login(client)
    result = comment(client, "Thank you for helping with this discussion.")
    with Session() as db:
        assert db.get(Comment, result["id"]).analysis_attempts == 1
        assert (
            db.scalar(
                select(func.count()).select_from(Audit).where(Audit.event == "ANALYSIS_DEFERRED")
            )
            == 1
        )


@pytest.mark.parametrize(
    "text,expected",
    [
        ("I will kill you.", True),
        ('He said "I will kill you" in that movie.', False),
        ("I will not hurt you.", False),
        ("Do not say I will kill you.", False),
        ("> I will kill you", False),
        ("You are an i.d.i.o.t.", True),
        ("Thank you for sharing your thoughts.", False),
    ],
)
def test_shadow_rules_record_context_without_deciding(text, expected):
    assert observe_rules(text)["would_hold"] is expected


def test_shadow_rules_do_not_override_primary_scores(client, monkeypatch):
    configure_primary(monkeypatch, 200)
    login(client)
    result = comment(client, "I will kill you if you post here again.")
    assert result["status"] == "PUBLISHED"  # Mock primary scores are deliberately low.
    with Session() as db:
        event = db.scalar(
            select(Audit).where(Audit.object_id == result["id"], Audit.event == "COMMENT_ROUTED")
        )
        assert event.details["rules_shadow"]["would_hold"] is True
