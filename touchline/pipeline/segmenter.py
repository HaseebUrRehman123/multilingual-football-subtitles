"""Subtitle line layout: <= 2 lines per cue, <= 42 characters per line,
balanced breaks preferring punctuation / before conjunctions & prepositions."""
from __future__ import annotations

BREAK_BEFORE = {"and", "but", "or", "with", "to", "for", "from", "of", "in", "on", "after", "before",
                "who", "which", "that", "because", "while", "as", "into", "past", "against"}


def _cost(left: str, right: str, words_left: list[str], words_right: list[str], max_chars: int) -> float:
    if len(left) > max_chars or len(right) > max_chars:
        return 1e9
    c = abs(len(left) - len(right))  # balance
    if words_left and words_left[-1][-1:] in ",.;:!?":
        c -= 12
    if words_right and words_right[0].lower() in BREAK_BEFORE:
        c -= 6
    if len(words_left) == 1 or len(words_right) == 1:
        c += 8  # orphans
    return c


def split_two(text: str, max_chars: int) -> list[str]:
    words = text.split()
    best, best_c = None, 1e9
    for i in range(1, len(words)):
        l, r = " ".join(words[:i]), " ".join(words[i:])
        c = _cost(l, r, words[:i], words[i:], max_chars)
        if c < best_c:
            best, best_c = [l, r], c
    return best if best and best_c < 1e9 else []


def wrap(text: str, max_chars: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        if len(w) > max_chars:
            w = w[: max_chars - 1] + "…"
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= max_chars:
            cur += " " + w
        else:
            lines.append(cur); cur = w
    if cur:
        lines.append(cur)
    return lines


def layout(text: str, max_chars: int = 42) -> list[list[str]]:
    """Return a list of cues; each cue is 1-2 lines."""
    text = " ".join(text.split())
    if not text:
        return []
    if len(text) <= max_chars:
        return [[text]]
    if len(text) <= 2 * max_chars:
        two = split_two(text, max_chars)
        if two:
            return [two]
    # long: wrap, then rebalance consecutive pairs
    lines = wrap(text, max_chars)
    cues = []
    for i in range(0, len(lines), 2):
        pair = " ".join(lines[i:i + 2])
        two = split_two(pair, max_chars) if len(pair) > max_chars else [pair]
        cues.append(two or lines[i:i + 2])
    return cues
