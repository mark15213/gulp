"""Budgeted source excerpts shared by digest and chat. No embedding service required."""

import re
from dataclasses import dataclass

_REFERENCE = re.compile(r"(table|表格?|fig(?:ure)?\.?|图)\s*(\d+)(?!\d)", re.I)
_PAGE = re.compile(r"(?:\bpage\s*|\bp\.\s*|第\s*)(\d+)(?:\s*页|\b)", re.I)
_CAPTION = re.compile(r"(?:^|\n)\s*((?:table|fig(?:ure)?\.?|图|表)\s*\d+)\s*[:：.]", re.I)


def _refs(text: str) -> set[tuple[str, str]]:
    return {
        ("t" if label.lower().startswith(("t", "表")) else "f", number)
        for label, number in _REFERENCE.findall(text)
    }


@dataclass(frozen=True)
class Query:
    refs: set[tuple[str, str]]
    pages: set[int]
    words: set[str]

    @classmethod
    def parse(cls, question: str) -> "Query":
        words = set(re.findall(r"[a-z0-9][a-z0-9.-]{2,}", question.lower()))
        return cls(_refs(question), {int(n) for n in _PAGE.findall(question) if len(n) < 7}, words)

    def score(self, text: str, page: int = 0) -> int:
        lower = text.lower()
        score = sum(word in lower for word in self.words if word not in {"table", "figure", "page"})
        if page in self.pages:
            score += 100
        if self.refs and self.refs & _refs(text):
            score += 20
            if any(self.refs & _refs(m[1]) for m in _CAPTION.finditer(text)):
                score += 200
        return score


def excerpts(body: str, budget: int, question: str = "") -> str:
    """Keep source order, page labels and explicit gaps. Rank requested evidence
    first, then captions and coverage across the paper, including appendices.
    """
    if budget <= 0:
        return ""
    paged = "\f" in body
    pages = body.split("\f")
    tagged = "\n\n".join(f"[Page {i}]\n{p}" for i, p in enumerate(pages, 1)) if paged else body
    if len(tagged) <= budget:
        return tagged
    query = Query.parse(question)
    # A unit is long enough for a caption and its surrounding rows. For a
    # targeted question prefer entire pages when they fit.
    width = min(5500 if question else 1100, max(1, budget // 2))
    chunks: list[tuple[int, int, str]] = []
    priorities: list[tuple[int, int, int]] = []
    for page, text in enumerate(pages, 1):
        for start in range(0, len(text), width):
            piece = text[start:start + width]
            idx = len(chunks)
            chunks.append((page, start, piece))
            # Include a little overlap in scoring only, for labels at boundaries.
            context = text[max(0, start - 24):start + width + 24]
            rank = query.score(context, page)
            caption = int(bool(_CAPTION.search(context)))
            priorities.append((rank, caption, idx))
    if not chunks:
        return ""
    # Break ties by spreading selections over the document, recursively
    # bisecting intervals. Keep both ends before filling the middle.
    order = [0, len(chunks) - 1]
    intervals = [(0, len(chunks) - 1)]
    for lo, hi in intervals:
        if hi - lo > 1:
            mid = (lo + hi) // 2
            order.append(mid)
            intervals.extend([(lo, mid), (mid, hi)])
    spread = {idx: -pos for pos, idx in enumerate(order)}
    chosen: set[int] = set()
    remaining = budget
    for _, _, idx in sorted(
        priorities, key=lambda x: (x[0], x[2] == 0, x[1], spread[x[2]]), reverse=True
    ):
        page, start, piece = chunks[idx]
        cost = len(piece) + (len(f"[Page {page}]\n") if paged else 0) + 5
        if cost <= remaining:
            chosen.add(idx)
            remaining -= cost
    if not chosen:
        return tagged[:budget]
    parts: list[str] = []
    prev = -2
    for idx in sorted(chosen):
        page, start, piece = chunks[idx]
        if idx != prev + 1 or chunks[prev][0] != page:
            if parts:
                parts.append("\n[…]\n" if idx != prev + 1 else "\n\n")
            if paged:
                parts.append(f"[Page {page}]\n")
        parts.append(piece)
        prev = idx
    return "".join(parts)
