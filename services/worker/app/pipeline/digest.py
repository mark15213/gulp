"""Digest stage: NormDoc -> PaperReport via the LLM service (one turn).

Sample across the whole document within a fixed single-turn budget.
"""

from gulp_shared.domain.evidence import excerpts
from gulp_shared.llm import ModelConfig, complete_structured
from gulp_shared.llm.base import LLMProvider

from app.pipeline.normdoc import NormDoc
from app.pipeline.schemas import PaperReport
from app.prompts.digest import build_digest_messages

# ~12k tokens of input; tunable.
MAX_DIGEST_CHARS = 48_000


async def run_digest(
    normdoc: NormDoc,
    *,
    locale: str = "en",
    provider: LLMProvider | None = None,
    config: ModelConfig | None = None,
) -> PaperReport:
    cfg = config or ModelConfig()
    body = excerpts(normdoc.content_body, MAX_DIGEST_CHARS)
    system, messages = build_digest_messages(normdoc, body, locale)
    return await complete_structured(
        response_model=PaperReport,
        system=system,
        messages=messages,
        config=cfg,
        provider=provider,
    )
