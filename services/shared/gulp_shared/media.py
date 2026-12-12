"""On-disk layout for stored media (paper figures). Worker writes; API reads.
One definition so the two never disagree: media_dir/<source_id>/<figure_id>.<ext>."""

import hashlib
import uuid
from pathlib import Path

from gulp_shared.settings import settings


def media_root() -> Path:
    return Path(settings.media_dir)


def figure_relpath(source_id: uuid.UUID, figure_id: uuid.UUID, ext: str) -> str:
    return f"{source_id}/{figure_id}.{ext}"


def figure_abspath(source_id: uuid.UUID, figure_id: uuid.UUID, ext: str) -> Path:
    return media_root() / str(source_id) / f"{figure_id}.{ext}"


def preview_path(source_id: uuid.UUID, body: str, number: int) -> Path:
    """Key by the extracted revision, independently of the replaceable gallery."""
    digest = hashlib.sha256(body.encode()).hexdigest()
    return media_root() / "previews" / str(source_id) / digest / f"{number}.jpg"
