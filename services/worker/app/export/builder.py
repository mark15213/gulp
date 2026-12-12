"""Assemble downloadable job archives (digest / cards) an external agent can run."""

import hashlib
import json

from gulp_shared.contracts import archive_entries as ae

from app.export.archive import write_zip
from app.export.manifest import build_manifest
from app.export.templates import (
    cards_claude_md,
    cards_prompt_md,
    cards_schema,
    claude_md,
    mcp_cards_claude_md,
    mcp_claude_md,
    pack_schema,
    prompt_md,
)
from app.pipeline.normdoc import NormDoc


def build_job_archive(
    *, snapshot_id: str, owner_id: str, normdoc: NormDoc, created_at: str, locale: str = "en"
) -> bytes:
    norm_doc_bytes = normdoc.model_dump_json(indent=2).encode()
    manifest = build_manifest(
        snapshot_id=snapshot_id,
        owner_id=owner_id,
        input_sha256=hashlib.sha256(norm_doc_bytes).hexdigest(),
        created_at=created_at,
    )
    files = {
        "CLAUDE.md": claude_md().encode(),
        ae.INSTRUCTIONS_MCP: mcp_claude_md(locale).encode(),
        "prompt.md": prompt_md(locale).encode(),
        ae.MANIFEST: json.dumps(manifest, indent=2).encode(),
        ae.INPUT_NORM_DOC: norm_doc_bytes,
        ae.SCHEMA_PACK: json.dumps(pack_schema(), indent=2).encode(),
        ae.SCHEMA_CARDS: json.dumps(cards_schema(), indent=2).encode(),
        "result/HOWTO.txt": b"Write pack.json here, matching ../schema/pack.schema.json.\n",
    }
    return write_zip(files)


def build_cards_job_archive(
    *,
    snapshot_id: str,
    owner_id: str,
    pack_text: str,
    conversation_text: str,
    created_at: str,
    locale: str = "en",
) -> bytes:
    """A card-generation job: the rendered pack (+ conversation) an external
    agent turns into `result/cards.json` (the CardsPayload import contract)."""
    input_blob = f"{pack_text}\n\n{conversation_text}".encode()
    manifest = build_manifest(
        job_kind="cards",
        snapshot_id=snapshot_id,
        owner_id=owner_id,
        input_sha256=hashlib.sha256(input_blob).hexdigest(),
        created_at=created_at,
    )
    files = {
        "CLAUDE.md": cards_claude_md().encode(),
        ae.INSTRUCTIONS_MCP: mcp_cards_claude_md(locale).encode(),
        "prompt.md": cards_prompt_md(locale).encode(),
        ae.MANIFEST: json.dumps(manifest, indent=2).encode(),
        ae.INPUT_PACK: pack_text.encode(),
        ae.SCHEMA_CARDS: json.dumps(cards_schema(), indent=2).encode(),
        "result/HOWTO.txt": b'Write cards.json here as {"cards": [...]}, matching '
        b"../schema/cards.schema.json.\n",
    }
    if conversation_text.strip():
        files[ae.INPUT_CONVERSATION] = conversation_text.encode()
    return write_zip(files)
