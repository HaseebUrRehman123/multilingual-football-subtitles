"""Correct -> protect -> translate one chunk of committed words.
Shared by the live session and the offline evaluation so both measure the
exact same code path."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass

from ..config import settings
from ..glossary.corrector import Corrector, pieces_text
from ..glossary.lexicon import Lexicon
from ..glossary.slang import Glossary
from ..mt.protect import build_mt_input, drop_team_articles, enforce_names, reinsert, restore, split_sentences
from ..mt.translator import get_translator

_LEFTOVER = re.compile(r"(?<![A-Za-z])[ZX]{1,3}\s?\d+\b")


@dataclass
class ChunkResult:
    src_raw: str
    src: str
    pieces: list
    mt_input: str
    en: str
    fallback: bool
    t_corrected: float
    t_translated: float
    corrections: int


class ChunkProcessor:
    def __init__(self, lang: str, lexicon: Lexicon, glossary: Glossary | None,
                 strategy: str | None = None, use_names: bool = True, use_slang: bool = True,
                 translator=None):
        self.lang = lang
        self.corrector = Corrector(lexicon, glossary, use_names=use_names, use_slang=use_slang)
        self.strategy = strategy or settings.mt_name_strategy
        self.translator = translator or get_translator(lang)
        if glossary is not None and use_slang:
            glossary.calibrate(self.translator.translate)
        self.team_names = sorted({v.latin for v in lexicon.variants if v.entity.kind == "team"} |
                                 {e.name for e in lexicon.entities.values() if e.kind == "team"}, key=len, reverse=True)

    def _mt(self, text: str) -> str:
        return " ".join(self.translator.translate(split_sentences(text)))

    def process(self, words: list[str]) -> ChunkResult:
        src_raw = " ".join(words)
        pieces = self.corrector.correct(words)
        t_corr = time.time()
        mt_in, mapping, names = build_mt_input(pieces, self.strategy, self.lang)
        en, missing = restore(self._mt(mt_in), mapping)
        fallback = False
        if missing and self.strategy != "none":
            # retry with names injected in Latin script (terms stay masked)
            fallback = True
            mt_in2, mapping2, _ = build_mt_input(pieces, "latin", self.lang)
            en2, missing2 = restore(self._mt(mt_in2), mapping2)
            if len(missing2) < len(missing):
                en, mt_in, mapping, missing = en2, mt_in2, mapping2, missing2
            if missing:
                en = reinsert(en, mt_in, missing, mapping)
        en = _LEFTOVER.sub("", en)
        en = enforce_names(en, names)
        en = drop_team_articles(en, self.team_names)
        en = re.sub(r"\s+([,.!?;:])", r"\1", re.sub(r"\s+", " ", en)).strip()
        if en[:1].islower():
            en = en[0].upper() + en[1:]
        t_mt = time.time()
        return ChunkResult(
            src_raw=src_raw, src=pieces_text(pieces), pieces=[p.to_dict() for p in pieces], mt_input=mt_in,
            en=en, fallback=fallback, t_corrected=t_corr, t_translated=t_mt,
            corrections=sum(1 for p in pieces if p.heard))
