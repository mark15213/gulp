"""Bounded PDF previews for checking original tables and figures."""

import logging
import os
import re
import uuid
from tempfile import NamedTemporaryFile

import pymupdf
from gulp_shared.media import preview_path

logger = logging.getLogger("gulp.worker")
_CAPTION = re.compile(r"^\s*(?:table|fig(?:ure)?\.?|图|表)\s*\d+\s*[:：.]", re.I | re.M)
_MAX_BYTES = 12 * 1024 * 1024
_MAX_PAGES = 40


def cache_previews(source_id: uuid.UUID, body: str, data: bytes) -> None:
    """Best effort. The reader always has text and a direct link to the PDF."""
    pages = [i for i, text in enumerate(body.split("\f")) if _CAPTION.search(text)]
    if not pages:
        return
    try:
        remaining = _MAX_BYTES
        with pymupdf.open(stream=data, filetype="pdf") as doc:  # type: ignore[no-untyped-call]
            for i in pages[:_MAX_PAGES]:
                page = doc[i]
                scale = min(2.5, 1900 / max(page.rect.width, page.rect.height, 1))
                matrix = pymupdf.Matrix(scale, scale)  # type: ignore[no-untyped-call]
                image = page.get_pixmap(matrix=matrix, alpha=False)
                jpeg = image.tobytes("jpeg", jpg_quality=86)
                remaining -= len(jpeg)
                if remaining < 0:
                    break
                path = preview_path(source_id, body, i + 1)
                path.parent.mkdir(parents=True, exist_ok=True)
                with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
                    tmp.write(jpeg)
                os.replace(tmp.name, path)
    except Exception:
        logger.warning("PDF preview unavailable for %s", source_id, exc_info=True)
