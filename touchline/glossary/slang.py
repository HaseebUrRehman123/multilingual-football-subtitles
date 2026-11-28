"""Football slang / terminology glossary (one YAML file per source language).

Entry fields
  terms : surface forms as commentators say them (matched after normalisation)
  en    : the English rendering that must appear in the subtitle
  norm  : optional plain source-language paraphrase the MT model translates well
  cat   : event category (goal, yellow, red, penalty, sub, offside, var, ...)
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import yaml

from ..config import GLOSSARY_DIR
from ..textnorm import norm_token


ALWAYS_PROTECT = {"goal", "red", "yellow", "penalty"}
ARTICLES = {"la", "el", "los", "las", "le", "les", "il", "lo", "gli", "die", "der", "das", "den", "the"}


@dataclass
class Term:
    id: str
    terms: list[str]
    en: str
    norm: str | None
    cat: str
    note: str = ""


class Glossary:
    def __init__(self, lang: str, entries: list[Term]):
        self.lang = lang
        self.entries = entries
        self.mt_ok: set[str] | None = None
        self.index: dict[tuple[str, ...], Term] = {}
        self.base_index: dict[tuple[str, ...], Term] = {}
        self.max_len = 1
        for e in entries:
            bare_forms = {norm_token(t, lang) for t in e.terms}
            for t in e.terms:
                words = t.split()
                # "la escuadra" -> match only "escuadra" when the bare form exists, so the
                # article stays in the sentence and MT keeps a natural "in the top corner"
                if len(words) > 1 and words[0].lower() in ARTICLES and norm_token(" ".join(words[1:]), lang) in bare_forms:
                    continue
                key = tuple(x for x in (norm_token(p, lang) for p in words) if x)
                if key:
                    self.index[key] = e
                    self.max_len = max(self.max_len, len(key))
                    if lang == "ar":  # also index the article-free form (العرقله -> عرقله)
                        self.base_index.setdefault(tuple(ar_base(x) for x in key), e)

    def calibrate(self, translate) -> None:
        """Adaptive masking: translate each term on its own with the real MT model.
        Terms the model already renders correctly are left in the source (masking
        them would only cost fluency); only terms it gets wrong are protected.
        Results are cached per language in models/glossary_calib_<lang>.json."""
        import json

        from rapidfuzz import fuzz

        from ..config import MODELS_DIR

        if self.mt_ok is not None:
            return
        path = MODELS_DIR / f"glossary_calib_{self.lang}.json"
        cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        todo = [(e, t) for e in self.entries for t in e.terms if f"{t}=>{e.en}" not in cache]
        if todo:
            outs = translate([t for _, t in todo])
            for (e, t), out in zip(todo, outs):
                o, want = out.lower().strip(" .!"), e.en.lower()
                cache[f"{t}=>{e.en}"] = bool(want in o or fuzz.ratio(o, want) >= 85)
            path.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")
        # event terms (goal / cards / penalty) are always protected: they drive the timeline
        self.mt_ok = {t for e in self.entries for t in e.terms
                      if cache.get(f"{t}=>{e.en}") and e.cat not in ALWAYS_PROTECT}

    def is_mt_ok(self, surface: str) -> bool:
        if not self.mt_ok:
            return False
        key = norm_token(surface, self.lang)
        return any(norm_token(t, self.lang) == key for t in self.mt_ok)

    def match(self, norm_tokens: list[str]) -> list[tuple[int, int, Term]]:
        """Greedy longest-match over normalised tokens -> [(start, end_excl, term)]."""
        out, i = [], 0
        while i < len(norm_tokens):
            hit = None
            for n in range(min(self.max_len, len(norm_tokens) - i), 0, -1):
                key = tuple(norm_tokens[i:i + n])
                if key in self.index:
                    hit = (i, i + n, self.index[key]); break
                if self.base_index:
                    bkey = tuple(ar_base(x) for x in key)
                    if bkey in self.base_index and len(bkey[0]) >= 3:
                        hit = (i, i + n, self.base_index[bkey]); break
            if hit:
                out.append(hit); i = hit[1]
            else:
                i += 1
        return out


def ar_base(t: str) -> str:
    """Strip Arabic clitics + definite article: والعرقله / بالعرقله / للعرقله / العرقله -> عرقله."""
    if len(t) > 4 and t[0] in "وفبك" and t[1:3] == "ال":
        t = t[1:]
    if len(t) > 3 and t.startswith("لل"):
        t = "ال" + t[2:]
    if len(t) > 4 and t[0] == "و":
        t = t[1:]
    if len(t) > 3 and t.startswith("ال"):
        t = t[2:]
    return t


def parse_custom_terms(items) -> list[dict]:
    """Accepts [{"term": .., "en": ..}] or lines "term = English" / "term => English"."""
    out = []
    if isinstance(items, str):
        items = items.splitlines()
    for it in items or []:
        if isinstance(it, dict):
            term, en = (it.get("term") or "").strip(), (it.get("en") or "").strip()
        else:
            parts = [p.strip() for p in str(it).replace("=>", "=").split("=", 1)]
            term, en = (parts + [""])[:2]
        if term and en:
            out.append({"term": term[:80], "en": en[:80]})
    return out[:200]


def glossary_for_match(lang: str, custom: list[dict] | None) -> Glossary:
    """The language glossary plus the fan's own match-specific terms (always protected)."""
    base = load_glossary(lang)
    if not custom:
        return base
    extra = [Term(id=f"user{i}", terms=[c["term"]], en=c["en"], norm=None, cat=c.get("cat", "general"),
                  note="added for this match") for i, c in enumerate(custom)]
    g = Glossary(lang, base.entries + extra)
    if base.mt_ok is not None:
        g.mt_ok = set(base.mt_ok)  # user terms are never in mt_ok -> always masked
    return g


@lru_cache(maxsize=8)
def load_glossary(lang: str) -> Glossary:
    raw: list = []
    # slang_<lang>.yaml (core) + slang_<lang>_*.yaml (positions, phrases, dialects, nicknames ...)
    for path in sorted(GLOSSARY_DIR.glob(f"slang_{lang}*.yaml")):
        raw += yaml.safe_load(path.read_text(encoding="utf-8")) or []
    entries = []
    for i, r in enumerate(raw or []):
        entries.append(Term(
            id=r.get("id") or f"{lang}{i}", terms=list(r["terms"]), en=r["en"],
            norm=r.get("norm"), cat=r.get("cat", "general"), note=r.get("note", "")))
    return Glossary(lang, entries)
