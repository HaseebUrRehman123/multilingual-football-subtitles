"""Rule-based Latin -> Arabic-script transliteration of player names.

Arabic commentators (and therefore Whisper's Arabic output) write foreign
names in Arabic script: Mbappe -> مبابي, Haaland -> هالاند. The user types the
lineup in Latin script, so without this the corrector could never match.
This is the offline fallback; when a Gemini key is configured, the setup step
also asks the LLM (once, before kickoff) for the spellings commentators really
use, and both sets of variants are kept.
"""
from __future__ import annotations

import re

from ..textnorm import strip_accents

_DIGRAPHS = [
    ("sch", "ش"), ("tch", "تش"), ("ch", "ش"), ("sh", "ش"), ("kh", "خ"), ("th", "ث"), ("ph", "ف"),
    ("gh", "غ"), ("dj", "ج"), ("zh", "ج"), ("ou", "و"), ("oo", "و"), ("ee", "ي"), ("ie", "ي"),
    ("ei", "اي"), ("ai", "اي"), ("ay", "اي"), ("au", "او"), ("aa", "ا"), ("qu", "ك"), ("ck", "ك"),
    ("gn", "ني"), ("ll", "ل"), ("ss", "س"), ("tt", "ت"), ("pp", "ب"), ("nn", "ن"), ("mm", "م"),
    ("rr", "ر"), ("ff", "ف"), ("zz", "ز"), ("cc", "ك"), ("bb", "ب"), ("dd", "د"), ("gg", "غ"),
]
_SINGLE = {
    "a": "ا", "b": "ب", "c": "ك", "d": "د", "e": "ي", "f": "ف", "g": "غ", "h": "ه", "i": "ي",
    "j": "ج", "k": "ك", "l": "ل", "m": "م", "n": "ن", "o": "و", "p": "ب", "q": "ك", "r": "ر",
    "s": "س", "t": "ت", "u": "و", "v": "ف", "w": "و", "x": "كس", "y": "ي", "z": "ز",
}


def _word(w: str, g_letter: str = "غ", drop_inner_e: bool = False) -> str:
    w = strip_accents(w.lower())
    w = re.sub(r"[^a-z]", "", w)
    out, i = [], 0
    while i < len(w):
        # c/g before e/i soften
        if w[i] == "c" and i + 1 < len(w) and w[i + 1] in "ei":
            out.append("س"); i += 1; continue
        if w[i] == "g" and i + 1 < len(w) and w[i + 1] in "ei":
            out.append("ج"); i += 1; continue
        for dg, ar in _DIGRAPHS:
            if w.startswith(dg, i):
                out.append(ar); i += len(dg); break
        else:
            ch = w[i]
            if ch == "g":
                out.append(g_letter)
            elif ch == "e" and drop_inner_e and 0 < i < len(w) - 1:
                pass  # short inner vowel usually not written
            elif ch == "h" and i == len(w) - 1:
                out.append("ه")
            else:
                out.append(_SINGLE.get(ch, ""))
            i += 1
    s = "".join(out)
    s = re.sub(r"(.)\1+", r"\1", s)  # collapse doubled letters
    return s


def latin_to_arabic(name: str) -> list[str]:
    """Return a few plausible Arabic spellings (most likely first)."""
    words = [w for w in re.split(r"[\s\-]+", name) if w]
    if not words:
        return []
    variants = []
    for g, drop in (("غ", False), ("غ", True), ("ج", False)):
        variants.append(" ".join(_word(w, g, drop) for w in words))
    seen, out = set(), []
    for v in variants:
        if v and v not in seen:
            seen.add(v); out.append(v)
    return out
