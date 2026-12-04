"""Validate the report and render every final PDF page for visual review."""

import json
import re
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output/pdf"
RENDER = ROOT / ".cache/report-render"


def main():
    RENDER.mkdir(parents=True, exist_ok=True)
    checks = {}
    for name in ("report", "experiments"):
        path = OUTPUT / f"safespace-{name}.pdf"
        if not path.exists():
            path = OUTPUT / f"{name}.pdf"
        doc = pymupdf.open(path)
        if name == "report" and not 1 <= len(doc) <= 10:
            raise ValueError(f"Expected at most 10 report pages, got {len(doc)}")
        all_text = "\n".join(page.get_text() for page in doc)
        if "\ufffd" in all_text:
            raise ValueError("Unicode replacement glyph in PDF extraction")
        if re.search(r"\[\?\]|\?\?", all_text):
            raise ValueError("Unresolved reference marker")
        page_checks, thumbnails = [], []
        for i, page in enumerate(doc):
            blocks = page.get_text("blocks")
            outside = [
                b[:4]
                for b in blocks
                if b[0] < -1
                or b[2] > page.rect.width + 1
                or b[1] < -1
                or b[3] > page.rect.height + 1
            ]
            if outside:
                raise ValueError(f"Text outside page: {name} {i + 1}: {outside}")
            page_checks.append(
                {
                    "page": i + 1,
                    "chars": len(page.get_text()),
                    "size_pt": [page.rect.width, page.rect.height],
                }
            )
            pix = page.get_pixmap(matrix=pymupdf.Matrix(1.3, 1.3), alpha=False)
            pix.save(RENDER / f"{name}-{i + 1:02}.png")
            thumb = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            thumb.thumbnail((375, 530))
            tile = Image.new("RGB", (395, 555), "#dce4e8")
            tile.paste(thumb, ((395 - thumb.width) // 2, 15))
            ImageDraw.Draw(tile).text((12, 538), f"{name} / {i + 1}", fill="black")
            thumbnails.append(tile)
        cols = 5 if name == "report" else 2
        rows = (len(thumbnails) + cols - 1) // cols
        sheet = Image.new("RGB", (395 * cols, 555 * rows), "white")
        for i, tile in enumerate(thumbnails):
            sheet.paste(tile, ((i % cols) * 395, (i // cols) * 555))
        sheet.save(RENDER / f"{name}-contact.png")
        (RENDER / f"{name}.txt").write_text(all_text, encoding="utf-8")
        checks[name] = {"pages": len(doc), "characters": len(all_text), "page_details": page_checks}
    (RENDER / "validation.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {k: {"pages": v["pages"], "characters": v["characters"]} for k, v in checks.items()}
        )
    )


if __name__ == "__main__":
    main()
