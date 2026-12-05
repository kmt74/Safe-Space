"""Run SQLite integration or PostgreSQL race tests on disposable Compose projects."""

import argparse
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "logs/evaluation"


def run(command, environment, log, timeout=600):
    log.write("\n$ " + " ".join(command) + "\n")
    log.flush()
    return subprocess.run(
        command,
        cwd=ROOT,
        env=environment,
        stdout=log,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        check=False,
    ).returncode


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres", action="store_true", help="Run PostgreSQL race tests")
    parser.add_argument("--filter", default="", help="Optional pytest -k expression")
    args = parser.parse_args(argv)
    suite = "pg-races" if args.postgres else "integration"
    project = "safespace-pg-races" if args.postgres else "safespace-test"
    compose = ["docker", "compose", "--project-name", project, "-f", "deploy/compose/test.yml"]
    environment = {**os.environ, "PYTHONUTF8": "1", "PYTHONPATH": str(ROOT)}
    if args.postgres:
        compose += ["-f", "deploy/compose/pg-races.yml"]
        environment.update(
            {
                "SAFESPACE_TEST_API_URL": "http://127.0.0.1:18010",
                "SAFESPACE_TEST_PG_DSN": "postgresql://safespace_test:pg-race-test-only@127.0.0.1:15439/safespace_pg_races",
                "SAFESPACE_PG_RACE_PROJECT": project,
            }
        )
    else:
        # A shell configured for another test stack must not redirect these tests.
        environment["SAFESPACE_TEST_API_URL"] = "http://127.0.0.1:18000"
        environment.pop("SAFESPACE_TEST_PG_DSN", None)
    test = "tests/integration/test_pg_races.py" if args.postgres else "tests/integration"
    report = ROOT / ".cache/verification" / f"{suite}.xml"
    report.parent.mkdir(parents=True, exist_ok=True)
    pytest = [
        sys.executable,
        "-m",
        "pytest",
        "--confcutdir=tests/integration",
        test,
        "-m",
        "integration",
        "-v",
        "-rA",
        "--junitxml",
        str(report),
    ]
    if not args.postgres:
        pytest += ["--ignore=tests/integration/test_pg_races.py"]
    if args.filter:
        pytest += ["-k", args.filter]
    directory = LOGS / suite
    directory.mkdir(parents=True, exist_ok=True)
    logfile = directory / (datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ") + ".txt")
    print(f"{suite}: project={project}; log={logfile}", flush=True)
    result = 1
    with logfile.open("w", encoding="utf-8") as log:
        try:
            if run([*compose, "down", "--volumes", "--remove-orphans"], environment, log):
                raise RuntimeError("Could not clear the isolated test stack")
            services = (
                ["postgres", "redis", "ml", "ml-proxy", "init", "api"] if args.postgres else []
            )
            if run(
                [
                    *compose,
                    "up",
                    "--build",
                    "--detach",
                    "--wait",
                    "--wait-timeout",
                    "180",
                    *services,
                ],
                environment,
                log,
            ):
                raise RuntimeError("Could not start the isolated test stack")
            result = run(pytest, environment, log, timeout=1200)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            print(f"{suite}: {error}", file=sys.stderr)
            result = 1
        finally:
            if result:
                try:
                    run([*compose, "logs", "--no-color", "--tail", "200"], environment, log)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            try:
                cleanup = run([*compose, "down", "--volumes", "--remove-orphans"], environment, log)
                if cleanup:
                    result = result or cleanup
            except (OSError, subprocess.TimeoutExpired):
                result = result or 1
    # Summarize the pytest outcome; full fixture and service logs stay in the run artifact.
    for line in logfile.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("===") or " failed" in line or " passed" in line:
            print(line)
    print(f"{suite}: {'PASS' if result == 0 else 'FAIL'}; log={logfile}", flush=True)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
