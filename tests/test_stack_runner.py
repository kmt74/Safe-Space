"""Integration tooling must clean only its fixed test project, including on failure."""

import pytest

from scripts import test_stack


@pytest.mark.parametrize("postgres", [False, True])
@pytest.mark.parametrize("failure", ["", "startup", "pytest", "cleanup"])
def test_stack_selects_its_own_project_and_always_cleans_up(
    tmp_path, monkeypatch, postgres, failure
):
    monkeypatch.setattr(test_stack, "ROOT", tmp_path)
    monkeypatch.setattr(test_stack, "LOGS", tmp_path / "logs")
    monkeypatch.setenv("SAFESPACE_TEST_API_URL", "https://do-not-touch.example")
    calls = []

    def run(command, environment, log, timeout=600):
        calls.append((command, environment))
        if failure == "startup" and "up" in command:
            return 1
        if failure == "cleanup" and "down" in command and len(calls) > 1:
            return 1
        return int(failure == "pytest" and "pytest" in command)

    monkeypatch.setattr(test_stack, "run", run)
    result = test_stack.main(["--postgres"] if postgres else [])
    assert result == (1 if failure else 0)
    project = "safespace-pg-races" if postgres else "safespace-test"
    compose_calls = [command for command, _ in calls if command[0] == "docker"]
    assert all(command[command.index("--project-name") + 1] == project for command in compose_calls)
    assert compose_calls[-1][-3:] == ["down", "--volumes", "--remove-orphans"]
    if failure != "startup":
        command, environment = next((cmd, env) for cmd, env in calls if "pytest" in cmd)
        assert "--confcutdir=tests/integration" in command
        assert environment["SAFESPACE_TEST_API_URL"] == (
            "http://127.0.0.1:18010" if postgres else "http://127.0.0.1:18000"
        )
