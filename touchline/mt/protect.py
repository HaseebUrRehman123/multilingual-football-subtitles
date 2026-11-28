"""Keep names and glossary terms intact through machine translation.

Strategies (compared in the evaluation; `auto` picks the per-language winner):
  none        - corrected source text goes to MT unchanged
  latin       - every name span is replaced by its canonical Latin spelling
                (MT models copy Latin proper nouns well, even inside Arabic)
  placeholder - names / masked terms become opaque tokens restored after MT;
                if MT drops a token the chunk is re-translated with `latin`
Glossary terms: if the entry has a `norm` paraphrase it is substituted in the
source (MT translates plain language well); otherwise the term is masked and
its English rendering is restored after MT.
"""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from ..glossary.corrector import Piece
from ..textnorm import strip_accents

# Token shape chosen empirically (scripts/probe_placeholders.py): "ZZ{n}" survived
# 30/30 across the five OPUS-MT models; "XX{n}" 29/30 (the Arabic model shortened it
# to "X3" or turned it into the Roman numeral "XXIV"). Restore tolerates both shapes.
PH_FMT = "ZZ{n}"
# tolerant: the Arabic model sometimes shortens "XX3" to "X3"
_PH_RE = re.compile(r"(?<![A-Za-z])[ZX]{1,3}\s?(\d+)")
_SENT_SPLIT = re.compile(r"(?<=[.!?؟…])\s+")


def split_sentences(text: str) -> list[str]:
    """Marian models are trained on single sentences and tend to drop short
    exclamations ("Goal!") inside multi-sentence input -> translate per sentence."""
    parts = [p for p in _SENT_SPLIT.split(text.strip()) if p.strip()]
    return parts or [text]


def reinsert(en: str, mt_input: str, missing: list[str], mapping: dict[str, str]) -> str:
    """Last resort when MT drops a protected token: put its English value back
    at the same relative position, so a name / 'goal' is never silently lost."""
    src_words = mt_input.split()
    out = en.split()
    for tok in missing:
        pos = next((i for i, w in enumerate(src_words) if tok in w), None)
        if pos is None:
            continue
        rel = pos / max(1, len(src_words) - 1)
        k = round(rel * len(out))
        out.insert(k, mapping[tok])
    return " ".join(out)

# Best strategy per language. Placeholders survived in all five OPUS-MT models, while Latin injection let the
# German model turn "Bayern" into "Bavaria" and the Arabic model drop names.
AUTO = {"es": "placeholder", "fr": "placeholder", "de": "placeholder", "it": "placeholder", "ar": "placeholder"}


def build_mt_input(pieces: list[Piece], strategy: str, lang: str) -> tuple[str, dict[str, str], list[str]]:
    if strategy == "auto":
        strategy = AUTO.get(lang, "latin")
    out: list[str] = []
    mapping: dict[str, str] = {}
    names: list[str] = []
    n = 0
    for p in pieces:
        if p.pre and re.search(r"[؀-ۿ]$", p.pre) and p.kind != "word":
            p = Piece(**{**p.__dict__, "pre": p.pre + " "})  # Arabic proclitic: keep it apart
        if p.kind == "name":
            names.append(p.latin or p.text)
            if strategy == "latin":
                out.append(f"{p.pre}{p.latin or p.text}{p.post}")
            elif strategy == "placeholder":
                n += 1
                tok = PH_FMT.format(n=n)
                mapping[tok] = p.latin or p.text
                out.append(f"{p.pre}{tok}{p.post}")
            else:
                out.append(p.surface())
        elif p.kind == "term":
            if p.keep:
                out.append(p.surface())
            elif p.norm:
                out.append(f"{p.pre}{p.norm}{p.post}")
            elif p.en and strategy != "none":
                n += 1
                tok = PH_FMT.format(n=n)
                mapping[tok] = p.en
                out.append(f"{p.pre}{tok}{p.post}")
            else:
                out.append(p.surface())
        else:
            out.append(p.surface())
    text = " ".join(out)
    text = re.sub(r"\s+([,.!?;:،؛؟])", r"\1", text)
    return text, mapping, names


def restore(en: str, mapping: dict[str, str]) -> tuple[str, list[str]]:
    """Put protected values back; returns (text, missing_tokens)."""
    if not mapping:
        return en, []
    found: set[str] = set()

    def sub(m: re.Match) -> str:
        tok = PH_FMT.format(n=m.group(1))
        if tok in mapping:
            found.add(tok)
            return mapping[tok]
        return m.group(0)

    text = _PH_RE.sub(sub, en)
    missing = [t for t in mapping if t not in found]
    # some models "helpfully" turn XX4 into the Roman numeral XXIV (= 20 + 4)
    for tok in list(missing):
        roman = _roman(20 + int(tok[2:]))
        if re.search(rf"\b{roman}\b", text):
            text = re.sub(rf"\b{roman}\b", mapping[tok], text, count=1)
            missing.remove(tok)
    return text, missing


def _roman(n: int) -> str:
    vals = [(40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    out = ""
    for v, s in vals:
        while n >= v:
            out += s; n -= v
    return out


def enforce_names(en: str, names: list[str]) -> str:
    """Snap near-miss spellings in the English output back to the canonical name
    (e.g. MT writes 'Mbappe' or 'Mbape' -> 'Mbappé')."""
    if not names:
        return en
    words = en.split()
    for name in set(names):
        k = len(name.split())
        if re.search(re.escape(name), en, re.IGNORECASE):
            continue
        best, best_i = 0.0, -1
        for i in range(len(words) - k + 1):
            cand = " ".join(words[i:i + k]).strip(".,!?;:'\"()")
            s = fuzz.ratio(strip_accents(cand.lower()), strip_accents(name.lower()))
            if s > best:
                best, best_i = s, i
        if best >= 75 and best_i >= 0:
            orig = " ".join(words[best_i:best_i + k])
            m = re.match(r"^(\W*)(.*?)(\W*)$", orig)
            words[best_i:best_i + k] = [f"{m.group(1)}{name}{m.group(3)}"]
    return " ".join(words)


def drop_team_articles(en: str, teams: list[str]) -> str:
    """Romance languages put an article before club names ("la Juve", "el Madrid");
    English does not: "the Juve" -> "Juve"."""
    for t in teams:
        en = re.sub(rf"\b[Tt]he ({re.escape(t)})\b", r"\1", en)
    return en
