"""Deployment boundaries checked without Docker, provider credentials or a live database."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from dotenv import dotenv_values

from scripts import demo, deploy_vercel
from scripts.deploy_vercel import validate_upload


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    # Override the application fixture: these tests operate only on temporary config files.
    for name in demo.Settings.model_fields:
        if name.startswith(("ml_", "llm_", "gemini_", "anthropic_", "openrouter_")):
            monkeypatch.delenv(name.upper(), raising=False)
    for name in ("MODEL_BUNDLE_DIR", "FALLBACK_MODEL_BUNDLE_DIR", "MODEL_DIR"):
        monkeypatch.delenv(name, raising=False)
    yield


def test_demo_setup_generates_separate_secrets_and_preserves_existing_config(tmp_path, monkeypatch):
    primary, baseline = tmp_path / "primary model", tmp_path / "baseline"
    for path, mode in ((primary, "distilbert"), (baseline, "baseline")):
        path.mkdir()
        (path / "manifest.json").write_text(json.dumps({"mode": mode}))
    (tmp_path / ".env").write_text(
        f"MODEL_DIR={primary.as_posix()}\nML_FALLBACK_MODEL_DIR={baseline.as_posix()}\n"
        "ML_MODE=transformer\nML_FALLBACK_ENABLED=true\nLLM_PROVIDER=gemini\n"
        "GEMINI_API_KEY=fixture-value\nGEMINI_MODEL=fixture-model\n"
    )
    target = tmp_path / ".env.demo"
    monkeypatch.setattr(demo, "ROOT", tmp_path)
    monkeypatch.setattr(demo, "ENV", target)
    demo.prepare()
    values = dotenv_values(target)
    passwords = [
        values[key]
        for key in (
            "POSTGRES_PASSWORD",
            "OWNER_DB_PASSWORD",
            "API_DB_PASSWORD",
            "WORKER_DB_PASSWORD",
        )
    ]
    assert len(set(passwords)) == 4 and all(len(value) == 64 for value in passwords)
    assert values["REGISTRATION_ENABLED"] == "false"
    assert values["MODEL_BUNDLE_DIR"] == primary.as_posix()
    assert values["ML_MODE"] == "transformer"
    assert all(key not in values for key in demo.LLM_CREDENTIALS)
    with target.open("a") as stream:
        stream.write("# Existing local customization must survive setup.\n")
    existing = target.read_bytes()
    # Regular startup must use .env.demo even if native settings have since changed.
    (tmp_path / ".env").write_text(
        "LLM_PROVIDER=unconfigured-native-provider\nGEMINI_API_KEY=fixture-value\n"
    )
    demo.prepare()
    assert target.read_bytes() == existing


@pytest.mark.parametrize(
    "provider,model_key,key_name",
    [
        ("openrouter", "LLM_MODEL", "OPENROUTER_API_KEY"),
        ("anthropic", "ANTHROPIC_MODEL", "ANTHROPIC_API_KEY"),
    ],
)
def test_sync_ai_env_honors_provider_limits_and_preserves_deployment_secrets(
    tmp_path, monkeypatch, provider, model_key, key_name
):
    bundle = tmp_path / "models"
    bundle.mkdir()
    (bundle / "manifest.json").write_text('{"mode":"baseline"}')
    (tmp_path / ".env").write_text(
        f"ML_MODE=baseline\nMODEL_DIR=models\nLLM_PROVIDER={provider}\n"
        f"{model_key}=selected-primary\n{key_name}=fixture-primary-key\n"
        "LLM_FALLBACK_PROVIDER=gemini\nLLM_FALLBACK_MODEL=selected-fallback\n"
        "GEMINI_API_KEY=fixture-fallback-key\nLLM_MAX_OUTPUT_TOKENS=2345\n"
        "ML_SERVICE_TOKEN=must-not-replace-deployment-token\n"
    )
    target = tmp_path / ".env.demo"
    target.write_text(
        "POSTGRES_PASSWORD=existing-db-password\nML_SERVICE_TOKEN=existing-token\n"
        "DEMO_ADMIN_PASSWORD=existing-admin-password\nPUBLIC_DOMAIN=existing.test\n"
        "LLM_PROVIDER=gemini\nGEMINI_MODEL=old-model\n"
        "GEMINI_API_KEY=legacy-copied-key\nOPENROUTER_API_KEY=legacy-router-key\n"
    )
    monkeypatch.setattr(demo, "ROOT", tmp_path)
    monkeypatch.setattr(demo, "ENV", target)
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "17")
    demo.prepare(sync_ai=True)
    values = dotenv_values(target)
    assert values["LLM_PROVIDER"] == provider
    assert values[model_key] == "selected-primary"
    assert values["LLM_FALLBACK_PROVIDER"] == "gemini"
    assert values["LLM_FALLBACK_MODEL"] == "selected-fallback"
    assert all(key not in values for key in demo.LLM_CREDENTIALS)
    assert values["GEMINI_MODEL"] == ""  # No invented primary Gemini model.
    assert values["LLM_TIMEOUT_SECONDS"] == "17.0"
    assert values["LLM_MAX_OUTPUT_TOKENS"] == "2345"
    assert values["MODEL_BUNDLE_DIR"] == bundle.as_posix()
    assert values["ML_FALLBACK_ENABLED"] == "false"
    assert values["POSTGRES_PASSWORD"] == "existing-db-password"
    assert values["DEMO_ADMIN_PASSWORD"] == "existing-admin-password"
    assert values["ML_SERVICE_TOKEN"] == "existing-token"
    assert values["PUBLIC_DOMAIN"] == "existing.test"


def test_demo_compose_injects_private_keys_without_command_line_secrets(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(
        "GEMINI_API_KEY=private-fixture\nOPENROUTER_API_KEY=router-fixture\n"
    )
    target = tmp_path / ".env.demo"
    target.write_text("LLM_PROVIDER=gemini\n")
    monkeypatch.setattr(demo, "ROOT", tmp_path)
    monkeypatch.setattr(demo, "ENV", target)
    monkeypatch.setenv("GEMINI_API_KEY", "shell-fixture")
    captured = []

    def run(command, **kwargs):
        captured.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(demo.subprocess, "run", run)
    demo.compose("config", "--quiet", capture=True, environment={"CUSTOM_FLAG": "kept"})
    command, kwargs = captured[0]
    assert kwargs["env"]["GEMINI_API_KEY"] == "shell-fixture"
    assert kwargs["env"]["OPENROUTER_API_KEY"] == "router-fixture"
    assert kwargs["env"]["CUSTOM_FLAG"] == "kept"
    assert all(secret not in str(command) for secret in ("shell-fixture", "router-fixture"))
    assert all(key not in dotenv_values(target) for key in demo.LLM_CREDENTIALS)


@pytest.mark.parametrize(
    "extra",
    [
        "",  # Real provider must have an explicit model.
        "GEMINI_MODEL=primary\nLLM_FALLBACK_PROVIDER=gemini\nLLM_FALLBACK_MODEL=primary\n",
        "GEMINI_MODEL=primary\nLLM_FALLBACK_PROVIDER=openrouter\nLLM_FALLBACK_MODEL=other\n",
    ],
)
def test_invalid_provider_settings_do_not_partially_overwrite_env(tmp_path, monkeypatch, extra):
    (tmp_path / ".env").write_text("LLM_PROVIDER=gemini\nGEMINI_API_KEY=fixture-key\n" + extra)
    target = tmp_path / ".env.demo"
    target.write_text("POSTGRES_PASSWORD=preserve-me\n")
    before = target.read_bytes()
    monkeypatch.setattr(demo, "ROOT", tmp_path)
    monkeypatch.setattr(demo, "ENV", target)
    with pytest.raises(ValueError):
        demo.prepare(sync_ai=True)
    assert target.read_bytes() == before


@pytest.mark.parametrize(
    "provider,model_field,key_field",
    [
        ("gemini", "gemini_model", "gemini_api_key"),
        ("anthropic", "anthropic_model", "anthropic_api_key"),
        ("openrouter", "llm_model", "openrouter_api_key"),
        ("unsupported-provider", "gemini_model", "gemini_api_key"),
    ],
)
@pytest.mark.parametrize("model", ["", "   "])
def test_snapshot_allows_manual_review_but_launcher_rejects_missing_model(
    provider, model_field, key_field, model
):
    from backend.brief_config import generation_config, validate_provider_settings

    runtime = demo.Settings(
        _env_file=None,
        llm_provider=provider,
        **{
            model_field: model,
            key_field: "fixture-only-key",
        },
    )
    assert generation_config(runtime)["model"] == ""
    with pytest.raises(ValueError, match="LLM_NOT_CONFIGURED"):
        validate_provider_settings(runtime)


def test_api_can_check_fallback_config_without_worker_credentials(monkeypatch):
    from backend.config import settings
    from backend.jobs import _llm_fallback_config

    monkeypatch.setattr(settings, "llm_fallback_provider", "anthropic")
    monkeypatch.setattr(settings, "llm_fallback_model", "selected-fallback")
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    primary = {"provider": "gemini", "prompt_version": "fixture-prompt"}
    assert _llm_fallback_config(primary) is None
    assert _llm_fallback_config(primary, require_key=False)["model"] == "selected-fallback"


def test_sync_handles_windows_editor_rename_lock_without_changing_other_values(
    tmp_path, monkeypatch
):
    target = tmp_path / ".env.demo"
    target.write_text("# Preserve this comment\nPOSTGRES_PASSWORD='preserve-me'\nLLM_MODEL='old'\n")

    def locked(*args, **kwargs):
        error = PermissionError("rename blocked by an editor handle")
        error.winerror = 5
        raise error

    monkeypatch.setattr(demo, "dotenv_set_key", locked)
    demo.set_key(target, "LLM_MODEL", "new'model")
    demo.set_key(target, "LLM_FALLBACK_PROVIDER", "anthropic")
    values = dotenv_values(target)
    assert values["LLM_MODEL"] == "new'model"
    assert values["POSTGRES_PASSWORD"] == "preserve-me"
    assert values["LLM_FALLBACK_PROVIDER"] == "anthropic"
    assert target.read_text().startswith("# Preserve this comment\n")


@pytest.mark.parametrize("timeout,fallback", [(40, False), (40, True), (75, True)])
def test_worker_and_recovery_limits_cover_the_configured_provider_chain(timeout, fallback):
    runtime = demo.Settings(
        _env_file=None,
        llm_provider="gemini",
        llm_timeout_seconds=timeout,
        llm_fallback_provider="anthropic" if fallback else "",
        llm_fallback_model="fixture-model" if fallback else "",
        job_lease_seconds=120,
    )
    limits = runtime.brief_time_limits()
    assert limits["soft"] > timeout * (2 if fallback else 1)
    assert limits["hard"] > limits["soft"]
    assert limits["lease"] > limits["hard"]
    assert limits["lease"] >= runtime.job_lease_seconds
    assert limits["visibility"] > limits["lease"]


@pytest.mark.parametrize("same_model", [False, True])
def test_same_provider_fallback_preflight_and_worker_limits(same_model):
    from backend.brief_config import validate_provider_settings

    runtime = demo.Settings(
        _env_file=None,
        llm_provider="openrouter",
        llm_model="fixture/primary",
        openrouter_api_key="fixture-key",
        llm_fallback_provider="openrouter",
        llm_fallback_model=" fixture/primary " if same_model else "fixture/fallback",
        llm_timeout_seconds=40,
    )
    if same_model:
        with pytest.raises(ValueError, match="different provider/model pair"):
            validate_provider_settings(runtime)
    else:
        validate_provider_settings(runtime)
    assert runtime.brief_time_limits()["soft"] == (55 if same_model else 95)


def test_frontend_origin_is_exact_https_not_a_url_with_credentials_or_a_path():
    assert demo.frontend_origin("https://app.example.test/") == "https://app.example.test"
    for value in (
        "http://app.example.test",
        "https://user:password@app.example.test",
        "https://app.example.test/path",
        "https://app.example.test?query=1",
        "https://app.example.test#fragment",
        "https://",
    ):
        with pytest.raises(ValueError):
            demo.frontend_origin(value)


def test_upload_guard_rejects_private_files_with_both_path_separators():
    validate_upload({"files": [{"path": "src/main.tsx"}, {"path": "vercel.mjs"}]})
    for path in (
        ".env.local",
        "nested/.env",
        "nested\\.vercel\\project.json",
        "artifacts/model.joblib",
        "logs/admin.txt",
        "data/app.db",
        "../private.txt",
    ):
        with pytest.raises(RuntimeError, match="Private or generated"):
            validate_upload({"files": [{"path": path}]})


@pytest.mark.parametrize("blocked", [True, False])
def test_vercel_failure_explains_author_access_without_echoing_cli_secrets(monkeypatch, blocked):
    payload = (
        {"deployment": {"blocked": {"blockCode": "TEAM_ACCESS_REQUIRED"}}}
        if blocked
        else {"message": "private-token-value"}
    )
    result = subprocess.CompletedProcess([], 1, json.dumps(payload), "private-token-value")
    monkeypatch.setattr(deploy_vercel.shutil, "which", lambda name: "npx")
    monkeypatch.setattr(deploy_vercel.subprocess, "run", lambda *args, **kwargs: result)
    with pytest.raises(RuntimeError) as error:
        deploy_vercel.vercel("deploy", "--json")
    assert "private-token-value" not in str(error.value)
    if blocked:
        assert "TEAM_ACCESS_REQUIRED" in str(error.value)
        assert "verified Git identity" in str(error.value)


def test_vercel_proxy_keeps_api_path_and_rejects_invalid_backend_origins():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to evaluate the Vercel routing config")
    config = Path(__file__).resolve().parents[1] / "frontend/vercel.mjs"
    environment = {**os.environ, "CONFIG_URI": config.as_uri()}
    code = "const {config} = await import(process.env.CONFIG_URI); console.log(JSON.stringify(config));"
    for origin in (
        "https://backend.example.test",
        "http://backend.example.test",
        "https://backend.example.test/api",
        "",
    ):
        result = subprocess.run(
            [node, "--input-type=module", "-e", code],
            env={**environment, "BACKEND_ORIGIN": origin},
            capture_output=True,
            text=True,
            timeout=15,
        )
        if origin != "https://backend.example.test":
            assert result.returncode != 0
            continue
        assert result.returncode == 0, result.stderr
        output = json.loads(result.stdout)
        assert output["rewrites"][0] == {
            "source": "/api/:path*",
            "destination": origin + "/api/:path*",
        }
        assert {"key": "Cache-Control", "value": "private, no-store"} in output["headers"][0][
            "headers"
        ]
