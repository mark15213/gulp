"""resolve_metadata — fetch a link and write its real title + media type onto
the Source so the inbox stops showing the bare host. No AI; non-fatal on error.
"""

import logging
from collections.abc import Awaitable, Callable

from gulp_shared.models.source import MediaType, Source
from gulp_shared.urls import host_of
from sqlalchemy.orm import Session

from app.pipeline.adapters.arxiv import arxiv_title
from app.pipeline.adapters.fetch import FetchedDoc, fetch_document
from app.pipeline.run import _to_normdoc

logger = logging.getLogger("gulp.worker")

FetchFn = Callable[[str], Awaitable[FetchedDoc]]


async def run_resolve_metadata(
    db: Session, source: Source, *, fetch: FetchFn = fetch_document
) -> None:
    if not source.origin_url:
        return
    try:
        # The inbox only needs the title. Avoid downloading a second full PDF
        # when capture and an export run at the same time.
        title = await arxiv_title(source.origin_url, fetch=fetch)
        if title:
            source.media_type = MediaType.pdf
        else:
            nd = await _to_normdoc(source, fetch, previews=False)
            source.media_type = MediaType(nd.media_type)
            title = nd.title
        if source.title == host_of(source.origin_url) and title and title != source.title:
            source.title = title
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("resolve_metadata failed for %s", source.id)
