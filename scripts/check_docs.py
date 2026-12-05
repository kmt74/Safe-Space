"""Check repository-relative links in the current documentation, without network access."""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]


def main():
    documents = sorted(
        {
            ROOT / "README.md",
            *ROOT.glob("docs/*.md"),
            ROOT / "docs/reports/README.md",
            ROOT / "deploy/README.md",
            ROOT / "requirements/README.md",
            ROOT / "evaluation/README.md",
        }
    )
    failures = []
    for document in documents:
        if not document.is_file():
            failures.append(f"Missing document: {document.relative_to(ROOT)}")
            continue
        fenced = False
        for number, line in enumerate(document.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith(("```", "~~~")):
                fenced = not fenced
            if fenced:
                continue
            for match in re.finditer(r"!?\[[^\]]*\]\(([^)]+)\)", line):
                target = match[1].split(' "', 1)[0].strip("<>")
                url = urlsplit(target)
                if url.scheme or url.netloc or not url.path:
                    continue
                path = (document.parent / unquote(url.path)).resolve()
                if not path.is_relative_to(ROOT) or not path.exists():
                    failures.append(f"{document.relative_to(ROOT)}:{number}: {target}")
    if failures:
        print("Broken documentation links:\n" + "\n".join(failures))
        return 1
    print(f"Documentation links: {len(documents)} current documents checked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
