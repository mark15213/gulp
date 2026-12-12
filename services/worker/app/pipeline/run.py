"""Pipeline orchestration: Source -> fetch -> adapt -> classify -> build pack -> persist.

Testable in isolation: pass an injected `fetch` and `provider`. The arq entry
(app/tasks) provides the real ones and a real DB session.
"""

import logging
from collections.abc import Awaitable, Callable

from gulp_shared.llm.base import LLMProvider, ModelConfig
from gulp_shared.llm.resolve import resolve_model_config
from gulp_shared.models.source import (
    MediaType,
    SnapshotStatus,
    Source,
    SourceGenre,
)
from gulp_shared.urls import host_of
from sqlalchemy.orm import Session

from app.pipeline.adapters.arxiv import arxiv_pdf_url, arxiv_title
from app.pipeline.adapters.fetch import FetchedDoc, fetch_document, is_pdf
from app.pipeline.adapters.note import note_to_normdoc
from app.pipeline.adapters.pdf import pdf_to_normdoc
from app.pipeline.adapters.webpage import webpage_to_normdoc
from app.pipeline.classify import detect_genre
from app.pipeline.figures.run import link_imported_figures
from app.pipeline.normdoc import NormDoc
from app.pipeline.persist import persist_pack
from app.pipeline.previews import cache_previews
from app.pipeline.strategies import build_pack_draft
from app.prompts.language import study_language

logger = logging.getLogger("gulp.worker")

FetchFn = Callable[[str], Awaitable[FetchedDoc]]


class PipelineError(Exception):
    """A processing failure that should land the snapshot in needs_attention."""


def normdoc_from_fetched(doc: FetchedDoc, *, fallback_title: str, url: str) -> NormDoc:
    if is_pdf(doc):
        return pdf_to_normdoc(doc.content, fallback_title=fallback_title, url=url)
    html = doc.content.decode("utf-8", errors="replace")
    return webpage_to_normdoc(html, fallback_title=fallback_title, url=url)


async def _to_normdoc(
    source: Source, fetch: FetchFn, *, previews: bool = True
) -> NormDoc:
    if source.origin_url:
        pdf_url = arxiv_pdf_url(source.origin_url)
        url = pdf_url or source.origin_url
        doc = await fetch(url)
        if pdf_url and not is_pdf(doc):
            raise PipelineError("expected an arXiv PDF, received no full paper")
        nd = normdoc_from_fetched(doc, fallback_title=source.title, url=url)
        if previews and nd.media_type == "pdf":
            cache_previews(source.id, nd.content_body, doc.content)
        if pdf_url:
            nd.title = await arxiv_title(url, fetch=fetch) or nd.title
        return nd
    return note_to_normdoc(source.title, source.content_body or "")


async def process_source(
    db: Session,
    source: Source,
    *,
    fetch: FetchFn = fetch_document,
    provider: LLMProvider | None = None,
    config: ModelConfig | None = None,
) -> None:
    logger.info("process_snapshot started source_id=%s", source.id)
    source.status = SnapshotStatus.processing
    db.commit()
    try:
        normdoc = await _to_normdoc(source, fetch)
        if not normdoc.content_body.strip():
            raise PipelineError("extraction produced no content")
        source.content_body = normdoc.content_body
        source.media_type = MediaType(normdoc.media_type)
        if source.genre is None:  # never overwrite a user's correction
            source.genre = detect_genre(source.origin_url, normdoc.media_type)
        if (
            source.origin_url
            and source.title == host_of(source.origin_url)
            and normdoc.title
            and normdoc.title != source.title
        ):
            source.title = normdoc.title
        if provider is None and config is None and source.genre is SourceGenre.paper:
            config = resolve_model_config(db, source.owner_id)
        draft = await build_pack_draft(
            source.genre, normdoc, provider=provider, config=config,
            locale=study_language(db, source.owner_id),
        )
        persist_pack(db, source, draft)
        source.status = SnapshotStatus.ready
        db.commit()
        logger.info("process_snapshot completed source_id=%s", source.id)
        await _maybe_extract_figures(db, source, fetch)
    except Exception:
        db.rollback()
        source.status = SnapshotStatus.needs_attention
        db.commit()
        logger.exception("process_snapshot failed for %s", source.id)


async def _maybe_extract_figures(db: Session, source: Source, fetch: FetchFn) -> None:
    """Best-effort: the pack is already `ready`; a figure failure must not change that."""
    try:
        await link_imported_figures(db, source, fetch)
    except Exception:
        db.rollback()
        logger.exception("arxiv figure extraction failed for %s", source.id)
