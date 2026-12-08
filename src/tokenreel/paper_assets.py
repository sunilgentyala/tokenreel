"""Bounded local extraction of PDF images/tables and DOCX tables."""
import json
from pathlib import Path

from .paper_validation import MAX_ASSETS, MAX_CELLS, MAX_PIXELS


def _table(rows, page, assets, root):
    if len(assets) >= MAX_ASSETS or sum(len(r) for r in rows) > MAX_CELLS:
        return
    rows = [["" if c is None else str(c)[:1000] for c in row] for row in rows]
    if not rows:
        return
    name = f"table-{len(assets):03}.json"
    (root / name).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    assets.append({"kind": "table", "file": name, "page": page, "rows": len(rows)})


def extract_assets(source, root):
    root = Path(root)
    assets = []
    if Path(source).suffix.lower() == ".pdf":
        import pymupdf

        with pymupdf.open(source) as doc:
            if len(doc) > 100:
                raise ValueError("PDF exceeds 100 pages")
            seen = set()
            for page in doc:
                for item in page.get_images(full=True):
                    xref, _, width, height = item[:4]
                    if len(assets) >= MAX_ASSETS:
                        break
                    if xref in seen or width * height > MAX_PIXELS or min(width, height) < 32:
                        continue
                    seen.add(xref)
                    pix = pymupdf.Pixmap(doc, xref)
                    if pix.colorspace is None:
                        continue
                    if pix.colorspace.n > 3:
                        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                    name = f"figure-{len(assets):03}.png"
                    pix.save(root / name)
                    assets.append({"kind": "figure", "file": name, "page": page.number + 1,
                                   "xref": xref})
                if len(assets) >= MAX_ASSETS:
                    break
                for table in page.find_tables().tables:
                    _table(table.extract(), page.number + 1, assets, root)
    elif Path(source).suffix.lower() == ".docx":
        from docx import Document

        for table in Document(source).tables:
            if len(assets) >= MAX_ASSETS:
                break
            if len(table.rows) * len(table.columns) <= MAX_CELLS:
                _table([[cell.text for cell in row.cells] for row in table.rows], None, assets, root)
    return assets
