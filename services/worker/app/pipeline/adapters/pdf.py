"""Extract born-digital PDF layout, preserving page breaks and exact text anchors."""

import re
from typing import Any

import pymupdf

from app.pipeline.normdoc import Anchor, NormBlock, NormDoc

_BANNER = re.compile(r"^(?:arxiv:|published as a conference paper|preprint\b|untitled$)", re.I)


def _pdf_title(metadata_title: str, first_page: str, fallback: str) -> str:
    title = metadata_title.strip()
    if len(title) >= 4 and not _BANNER.match(title):
        return title
    for line in first_page.splitlines():
        candidate = line.strip()
        if len(candidate) >= 12 and not _BANNER.match(candidate):
            return candidate[:200]
    return fallback


def _block_text(block: dict[str, Any]) -> str:
    """Keep adjacent cells on the same baseline in one row, in PDF order.
    Stay inside a single layout block to avoid joining two article columns.
    """
    rows: list[list[str]] = []
    baseline = right = 0.0
    for line in block["lines"]:
        text = "".join(span["text"] for span in line["spans"]).replace("\f", " ").strip()
        if not text:
            continue
        x, y, x1, bottom = line["bbox"]
        mid = (y + bottom) / 2
        if rows and abs(mid - baseline) <= 2 and x >= right:
            rows[-1].append(text)
        else:
            rows.append([text])
            baseline = mid
        right = x1
    return "\n".join(" | ".join(row) for row in rows)


def pdf_to_normdoc(data: bytes, *, fallback_title: str, url: str) -> NormDoc:
    blocks: list[NormBlock] = []
    parts: list[str] = []
    pos = 0
    with pymupdf.open(stream=data, filetype="pdf") as doc:  # type: ignore[no-untyped-call]
        if doc.needs_pass:
            raise ValueError("password-protected PDF")
        metadata_title = (doc.metadata or {}).get("title") or ""
        for index, page in enumerate(doc):
            if index:
                parts.append("\f")  # retain blank pages so page numbers remain exact
                pos += 1
            first = True
            flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
            for block in page.get_text("dict", flags=flags)["blocks"]:
                if block["type"] != 0 or not (text := _block_text(block)):
                    continue
                if not first:
                    parts.append("\n\n")
                    pos += 2
                first = False
                end = pos + len(text)
                blocks.append(NormBlock(
                    text=text, section_label=f"Page {index + 1}", bbox=block["bbox"],
                    anchor=Anchor(start=pos, end=end),
                ))
                parts.append(text)
                pos = end
    body = "".join(parts)
    return NormDoc(
        title=_pdf_title(metadata_title, body.partition("\f")[0], fallback_title),
        lang="en", media_type="pdf", origin_url=url, content_body=body, blocks=blocks,
    )
