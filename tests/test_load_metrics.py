import json

import pytest

from scripts.load_live import LiveLoad
from scripts.load_users import Load, percentile, summarize
from scripts.seed_load import seed


def test_load_metrics_keep_timeouts_and_rate_limits_in_failure_denominator():
    rows = [
        {"kind": "read", "status": 200, "ms": 10},
        {"kind": "read", "status": 429, "ms": 20},
        {"kind": "read", "status": 0, "ms": 20000},
    ]
    result = summarize(rows, 10)["read"]
    assert result["requests"] == 3
    assert result["unexpected_errors"] == 2
    assert result["p95_ms"] == 20000
    assert result["rps"] == 0.3


def test_load_percentiles_do_not_invent_latency_for_no_samples():
    assert percentile([]) is None
    assert percentile([50, 10, 20, 30, 40], 0.5) == 30
    assert percentile([50, 10, 20, 30, 40]) == 50


@pytest.mark.parametrize("base", ["https://thraeds.vercel.app", "http://127.0.0.1:18080"])
def test_load_generator_refuses_live_demo_targets(tmp_path, base):
    (tmp_path / "fixtures.json").write_text("{}")
    (tmp_path / "metadata.json").write_text(
        json.dumps({"project": "safespace-load-regression", "base": base})
    )
    with pytest.raises(RuntimeError, match="non-isolated"):
        Load(tmp_path)


def test_load_seeder_refuses_the_regular_test_or_demo_database():
    with pytest.raises(RuntimeError, match="isolated safespace_load"):
        seed(1, 100)


def test_public_load_refuses_a_mixed_real_and_synthetic_identity_set(tmp_path):
    marker = "load-live-regression"
    accounts = [
        {"id": str(i), "email": f"{marker}-{i}@example.test", "token": "test-only"}
        for i in range(100)
    ]
    accounts[-1]["email"] = "real-user@example.com"
    (tmp_path / "fixtures.json").write_text(json.dumps({"marker": marker, "accounts": accounts}))
    with pytest.raises(RuntimeError, match="non-synthetic"):
        LiveLoad(tmp_path)


def test_public_load_refuses_more_than_the_authorized_100_accounts(tmp_path):
    (tmp_path / "fixtures.json").write_text(
        json.dumps({"marker": "load-live-test", "accounts": [{}] * 101})
    )
    with pytest.raises(RuntimeError, match="exactly 100"):
        LiveLoad(tmp_path)
