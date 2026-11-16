"""Seal/verify trusted bundles, or copy a complete version for promotion/rollback."""

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.releases import fingerprint, load_release, seal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["seal", "verify", "prepare"])
    parser.add_argument("bundle", type=Path)
    parser.add_argument(
        "--output",
        type=Path,
        help="New, nonexisting directory; existing releases are never overwritten",
    )
    args = parser.parse_args()
    path = args.bundle.resolve()
    if args.action == "prepare":
        if not args.output:
            parser.error("prepare requires --output")
        destination = args.output.resolve()
        if destination.exists() or destination.is_relative_to(path):
            parser.error("Use a new destination outside the source bundle")
        # Verify source first; never turn a corrupted release into a newly trusted one.
        manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
        load_release(manifest["mode"], str(path))
        shutil.copytree(path, destination, ignore=shutil.ignore_patterns("checkpoints"))
        path = destination
    if args.action == "seal":
        seal(path)
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    load_release.cache_clear()
    load_release(manifest["mode"], str(path))
    print(
        json.dumps(
            {
                "bundle": str(path),
                "model_version": manifest["model_version"],
                "release_id": fingerprint(manifest),
                "status": "VERIFIED",
            }
        )
    )


if __name__ == "__main__":
    main()
