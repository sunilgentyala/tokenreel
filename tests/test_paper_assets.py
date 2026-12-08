import json

import pytest

from tokenreel.paper_charts import numeric_series
from tokenreel.paper_metadata import metadata
from tokenreel.paper_storyboard import build
from tokenreel.paper_validation import validate_manifest


def test_numeric_series():
    assert numeric_series([["name", "ms"], ["A", "-2"], ["B", "3"]], 1) == (
        ["A", "B"], [-2.0, 3.0])
    with pytest.raises(ValueError):
        numeric_series([["name", "ms"], ["A", "NaN"]], 1)


def test_metadata(tmp_path):
    p = tmp_path / "paper.txt"
    p.write_text("doi: 10.1234/example.", encoding="utf-8")
    result = metadata(p, p.read_text())
    assert result["doi_candidates"] == ["10.1234/example"]
    assert len(result["sha256"]) == 64


def test_text_bundle(tmp_path):
    p = tmp_path / "paper.md"
    p.write_text("Abstract\nWe study caching.\nResults\nLatency decreased.", encoding="utf-8")
    out = build(p, tmp_path / "bundle")
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["assets"] == []
    assert "Latency decreased." in (out / "storyboard.md").read_text()
    with pytest.raises(ValueError):
        build(p, out)


def test_docx_table_and_chart(tmp_path):
    docx = pytest.importorskip("docx")
    pytest.importorskip("PIL")
    doc = docx.Document()
    doc.add_paragraph("Abstract")
    doc.add_paragraph("We measured latency.")
    table = doc.add_table(rows=3, cols=2)
    for row, values in zip(table.rows, [["System", "ms"], ["A", "3"], ["B", "5"]]):
        for cell, value in zip(row.cells, values):
            cell.text = value
    p = tmp_path / "paper.docx"
    doc.save(p)
    out = build(p, tmp_path / "bundle", chart_column=1)
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["assets"][0]["kind"] == "table"
    assert (out / manifest["assets"][0]["chart"]).is_file()


def test_pdf_image(tmp_path):
    fitz = pytest.importorskip("pymupdf")
    pytest.importorskip("PIL")
    from PIL import Image

    img = tmp_path / "image.png"
    Image.new("RGB", (64, 64), "red").save(img)
    p = tmp_path / "paper.pdf"
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((40, 40), "Abstract\nWe study caching.")
        page.insert_image(fitz.Rect(40, 100, 104, 164), filename=str(img))
        doc.save(p)
    out = build(p, tmp_path / "bundle")
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["assets"][0]["page"] == 1
    assert manifest["assets"][0]["kind"] == "figure"


def test_manifest_blocks_escape(tmp_path):
    with pytest.raises(ValueError):
        validate_manifest({"assets": [{"kind": "figure", "page": 1,
                                      "file": "../outside.png"}]}, tmp_path)
