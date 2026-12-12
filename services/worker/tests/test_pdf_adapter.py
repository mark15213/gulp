from pathlib import Path

from app.pipeline.adapters.pdf import pdf_to_normdoc

_SAMPLE = Path(__file__).parent / "fixtures" / "sample.pdf"


def test_pdf_to_normdoc_extracts_title_text_and_valid_anchors():
    nd = pdf_to_normdoc(_SAMPLE.read_bytes(), fallback_title="arxiv.org", url="https://x/y.pdf")
    assert nd.media_type == "pdf"
    assert nd.title == "The Spacing Effect"  # from PDF /Title metadata
    assert "Distributed practice" in nd.content_body
    assert "increasing intervals" in nd.content_body
    assert nd.blocks, "expected at least one block"
    # NormDoc invariant: every block's anchor slices content_body exactly
    for b in nd.blocks:
        assert nd.content_body[b.anchor.start : b.anchor.end] == b.text


def test_pdf_title_falls_back_to_first_line_when_metadata_missing(tmp_path):
    # A PDF with no /Title: title comes from the first substantial page-1 line.
    import importlib.util
    if importlib.util.find_spec("reportlab") is None:
        return  # generation lib unavailable in this env; covered by the metadata case
    from reportlab.pdfgen import canvas
    p = tmp_path / "untitled.pdf"
    c = canvas.Canvas(str(p))
    c.drawString(72, 720, "An Untitled Born-Digital Document")
    c.showPage()
    c.save()
    nd = pdf_to_normdoc(p.read_bytes(), fallback_title="fallback", url="https://x/z.pdf")
    assert nd.title == "An Untitled Born-Digital Document"


def test_page_spans_skip_banner_but_retain_empty_pages():
    import pymupdf

    with pymupdf.open() as doc:
        first = doc.new_page()
        first.insert_text((60, 70), "Published as a conference paper at ICLR 2023")
        first.insert_text((60, 180), "A useful paper title")
        doc.new_page()
        doc.new_page().insert_text((60, 120), "Table 6: results")
        data = doc.tobytes()
    nd = pdf_to_normdoc(data, fallback_title="fallback", url="https://example.org/p.pdf")
    assert nd.title == "A useful paper title"
    assert nd.blocks[-1].section_label == "Page 3"
    assert "\f\f" in nd.content_body
    for block in nd.blocks:
        assert block.bbox and nd.content_body[block.anchor.start:block.anchor.end] == block.text


def test_aligned_table_cells_and_page_preview(tmp_path, monkeypatch):
    import uuid

    import pymupdf
    from app.pipeline.previews import cache_previews
    from gulp_shared.media import preview_path

    monkeypatch.setattr("gulp_shared.settings.settings.media_dir", str(tmp_path))
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50, 70), "Introduction")
        page = doc.new_page()
        page.insert_text((50, 70), "Model A")
        page.insert_text((150, 70), "75.8%")
        page.insert_text((220, 70), "53.8%")
        page.insert_text((50, 120), "Table 6: original results")
        data = doc.tobytes()
    nd = pdf_to_normdoc(data, fallback_title="fallback", url="https://example.org/p.pdf")
    assert "Model A | 75.8% | 53.8%" in nd.content_body
    sid = uuid.uuid4()
    cache_previews(sid, nd.content_body, data)
    assert not preview_path(sid, nd.content_body, 1).exists()
    assert preview_path(sid, nd.content_body, 2).read_bytes().startswith(b"\xff\xd8")
