"""Strip model reasoning blocks before TTS and UI (defense in depth)."""

import re

_RE_REDACTED_BLOCK = re.compile(
    r"<redacted_thinking\b[^>]*>.*?</redacted_thinking\s*>",
    re.DOTALL | re.IGNORECASE,
)
_RE_THINKING_BLOCK = re.compile(
    r"<thinking\b[^>]*>.*?</thinking\s*>",
    re.DOTALL | re.IGNORECASE,
)
_RE_REASONING_BLOCK = re.compile(
    r"<reasoning\b[^>]*>.*?</reasoning\s*>",
    re.DOTALL | re.IGNORECASE,
)

_CLOSE_REDACTED_THINKING = "</" + "redacted_thinking" + ">"

_REASONING_CLOSE = re.compile(
    r"</\s*(?:redacted_)?thinking\s*>|</\s*reasoning\s*>",
    re.IGNORECASE,
)
_LEAK_TAGS = re.compile(
    r"<[^>]*(?:redacted_)?thinking[^>]*>|</[^>]*(?:redacted_)?thinking[^>]*>|</?\s*reasoning\b[^>]*>",
    re.IGNORECASE,
)


def strip_thinking_blocks(text: str) -> str:
    if not text:
        return text
    t = text
    t = _strip_tag_pair(t, "<redacted_thinking", _CLOSE_REDACTED_THINKING)
    t = _strip_tag_pair(t, "<thinking", "</thinking>")
    t = _strip_tag_pair(t, "<reasoning", "</reasoning>")
    for _ in range(8):
        prev = t
        t = _RE_REDACTED_BLOCK.sub("", t)
        t = _RE_THINKING_BLOCK.sub("", t)
        t = _RE_REASONING_BLOCK.sub("", t)
        if t == prev:
            break
    t = re.sub(r"<[^>]*(?:redacted_)?thinking[^>]*>", "", t, flags=re.IGNORECASE)
    t = re.sub(r"</[^>]*(?:redacted_)?thinking[^>]*>", "", t, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", t).strip()


def clean_assistant_reply(raw: str) -> str:
    """Text safe for UI and TTS: no thinking tags."""
    if not raw:
        return ""
    s = raw.strip()
    closes = list(_REASONING_CLOSE.finditer(s))
    if closes:
        tail = s[closes[-1].end() :].strip()
        if tail:
            s = tail
    t = strip_thinking_blocks(s)
    if _LEAK_TAGS.search(t) or re.search(r"<[^>]*thinking", t, re.IGNORECASE):
        t = _LEAK_TAGS.sub("", t)
        t = re.sub(r"\s+", " ", t).strip()
    return t if t else raw.strip()


def _strip_tag_pair(text: str, open_prefix: str, close_tag: str) -> str:
    out = text
    close_lower = close_tag.lower()
    while True:
        low = out.lower()
        start = low.find(open_prefix.lower())
        if start == -1:
            break
        end_open = out.find(">", start)
        if end_open == -1:
            out = out[:start]
            break
        close_idx = low.find(close_lower, end_open)
        if close_idx == -1:
            out = out[:start] + out[end_open + 1 :]
            continue
        end_close = close_idx + len(close_tag)
        out = out[:start] + out[end_close:]

    return out
