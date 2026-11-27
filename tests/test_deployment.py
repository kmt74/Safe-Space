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
def isolated():
    # Override the application fixture: these tests operate only on temporary config files.
    yield


def test_demo_setup_generates_separate_secrets_and_preserves_existing_config(tmp_path, monkeypatch):
    primary, baseline = tmp_path / "primary model", tmp_path / "baseline"
    for path, mode in ((primary, "distilbert"), (baseline, "baseline")):
        path.mkdir()
        (path / "manifest.json").write_text(json.dumps({"mode": mode}))
    (tmp_path / ".env").write_text(
        f"MODEL_DIR={primary.as_posix()}\nML_FALLBACK_MODEL_DIR={baseline.as_posix()}\n"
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
    assert values["GEMINI_API_KEY"] == "fixture-value"
    with target.open("a") as stream:
        stream.write("# Existing local customization must survive setup.\n")
    existing = target.read_bytes()
    demo.prepare()
    assert target.read_bytes() == existing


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
