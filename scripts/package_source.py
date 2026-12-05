"""Package Git-visible source and an optional verified model; exclude local secrets/data."""

import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from backend.releases import artifact_files, fingerprint, load_release


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=root / "output" / "SafeSpace_Source.zip")
    parser.add_argument("--model", type=Path)
    args = parser.parse_args()
    target = args.output.resolve()
    if target.exists():
        parser.error("Use a new output file")
    files = (
        subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=root
        )
        .decode()
        .split("\0")
    )
    excluded_directories = {
        ".venv",
        "node_modules",
        "dist",
        ".git",
        ".pytest_cache",
        ".cache",
        ".ruff_cache",
        "__pycache__",
        "test-results",
        "playwright-report",
        ".vercel",
        ".aws",
    }
    excluded_roots = {"data", "artifacts", "logs", "backups", "output", "outputs", "tmp"}
    target.parent.mkdir(parents=True, exist_ok=True)
    model = None
    if args.model:
        path = args.model.resolve()
        raw = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
        model = load_release(raw["mode"], str(path))
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(set(files)):
            relative = Path(name)
            file = root / relative
            if (
                not name
                or not file.is_file()
                or file.resolve() == target
                or file.is_symlink()
                or not file.resolve().is_relative_to(root.resolve())
                or relative.parts[0] in excluded_roots
                or any(p in excluded_directories for p in relative.parts)
            ):
                continue
            if (
                (relative.name.startswith(".env") and relative.name != ".env.example")
                or relative.name == ".local-pids.json"
                or relative.suffix.lower()
                in {".pyc", ".tsbuildinfo", ".key", ".pem", ".db", ".dump", ".env"}
            ):
                continue
            archive.write(file, "safespace/" + relative.as_posix())
        if model:
            for file in [path / "manifest.json", *artifact_files(path)]:
                archive.write(
                    file, "safespace/artifacts/release/" + file.relative_to(path).as_posix()
                )
            archive.writestr(
                "safespace/MODEL_RELEASE.json",
                json.dumps(
                    {
                        "model_version": model["model_version"],
                        "release_id": fingerprint(model),
                        "directory": "artifacts/release",
                    },
                    indent=2,
                ),
            )
    print(
        json.dumps(
            {
                "archive": str(target),
                "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                "model_included": model is not None,
            }
        )
    )


if __name__ == "__main__":
    main()
