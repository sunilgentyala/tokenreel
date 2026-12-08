"""Create an editable paper storyboard and source manifest."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .paper import read_paper, storyboard
from .paper_assets import extract_assets
from .paper_charts import draw_chart
from .paper_metadata import metadata
from .paper_validation import validate_manifest


def build(source, output, chart_column=None):
    target = Path(output).resolve()
    if target.exists():
        raise ValueError("choose a new output directory")
    text = read_paper(source)
    board = storyboard(text)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as tmp:
        root = Path(tmp) / "bundle"
        root.mkdir()
        assets = extract_assets(source, root)
        manifest = {"schema_version": 1, **metadata(source, text), "assets": assets}
        for asset in assets:
            location = f"page {asset['page']}" if asset["page"] else "document"
            if asset["kind"] == "figure":
                board += f"\n![Source image, {location}]({asset['file']})\n"
            elif chart_column is not None:
                rows = json.loads((root / asset["file"]).read_text(encoding="utf-8"))
                name = Path(asset["file"]).with_suffix(".png").name
                try:
                    draw_chart(rows, chart_column, root / name)
                except (ValueError, TypeError, IndexError) as exc:
                    asset["chart_warning"] = str(exc)
                    continue
                asset["chart"] = name
                board += f"\n![Table chart, {location}]({name})\n"
        validate_manifest(manifest, root)
        (root / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        (root / "storyboard.md").write_text(board, encoding="utf-8")
        root.rename(target)
    return target
