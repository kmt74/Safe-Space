"""Package editable paper sources and the verified PDFs, including licensed fonts."""

import hashlib
import json
import shutil
import zipfile
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).resolve().parent
OUTPUT = ROOT / "output/pdf"


def main():
    report = OUTPUT / "safespace-report.pdf"
    plan = OUTPUT / "safespace-experiments.pdf"
    paper = OUTPUT / "safespace-paper.pdf"
    pages = len(pymupdf.open(report))
    if not 1 <= pages <= 10:
        raise ValueError(f"Main report exceeds page budget: {pages}")
    shutil.copy2(report, paper)
    allowed = {".tex", ".sty", ".ttf", ".txt", ".py", ".ps1", ".json", ".csv", ".pdf", ".png"}
    entries = [
        (path, "latex/" + path.relative_to(SOURCE).as_posix())
        for path in sorted(SOURCE.rglob("*"))
        if path.is_file() and path.suffix.lower() in allowed and "__pycache__" not in path.parts
    ]
    entries.extend([(paper, "pdf/safespace-paper.pdf"), (plan, "pdf/safespace-experiments.pdf")])
    manifest = {
        "prepared_date": "2026-12-01",
        "main_report_pages": pages,
        "experiment_plan_pages": len(pymupdf.open(plan)),
        "style": "Single-column research paper; Charis SIL; natural floats",
        "design_reference": "https://arxiv.org/pdf/2509.21825",
        "historical_evidence_only": True,
        "files": [
            {
                "path": name,
                "bytes": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            for path, name in entries
        ],
    }
    package = OUTPUT / "safespace-paper-source.zip"
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, name in entries:
            archive.write(path, name)
        archive.writestr(
            "package-manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2)
        )
    with zipfile.ZipFile(package) as archive:
        if archive.testzip() is not None:
            raise ValueError("Archive integrity check failed")
        if any(".." in Path(name).parts or name.startswith("/") for name in archive.namelist()):
            raise ValueError("Unsafe archive member")
    shutil.copy2(package, OUTPUT / "safespace-report-package.zip")
    print(
        f"Packaged {len(entries) + 1} files; main report {pages} pages; {package.stat().st_size:,} bytes"
    )


if __name__ == "__main__":
    main()
