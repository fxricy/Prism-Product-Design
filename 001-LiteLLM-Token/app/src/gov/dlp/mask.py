"""片段脱敏：只保留命中上下文，命中子串首 4 末 4（架构 8.6）。"""

from __future__ import annotations

from gov.common.security import mask_hit

CONTEXT_CHARS = 40
SNIPPET_MAX = 500


def build_snippet(text: str, start: int, end: int) -> str:
    hit = text[start:end]
    before = text[max(0, start - CONTEXT_CHARS) : start]
    after = text[end : end + CONTEXT_CHARS]
    snippet = f"{before}{{{{ {mask_hit(hit)} }}}}{after}".replace("{{ ", "{{").replace(" }}", "}}")
    snippet = snippet.replace("\n", " ")
    if len(snippet) > SNIPPET_MAX:
        snippet = snippet[:SNIPPET_MAX] + "…"
    return snippet


def mask_text(text: str, limit: int = SNIPPET_MAX) -> str:
    cleaned = (text or "").replace("\n", " ").strip()
    return cleaned[:limit] + ("…" if len(cleaned) > limit else "")
