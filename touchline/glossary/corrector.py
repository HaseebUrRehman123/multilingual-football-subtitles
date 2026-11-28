"""Name + slang correction applied to committed ASR text BEFORE translation.

Pipeline for one chunk of committed words:
  1. slang/terminology: exact match on normalised n-grams (glossary YAML);
  2. names: every 1-3 token span is scored against every lexicon variant with
     character similarity (rapidfuzz), a phonetic key (metaphone / Arabic
     consonant skeleton), a context-cue bonus ("pase de", "tor von", "من" ...)
     and a common-word guard (wordfreq) that stops ordinary words being
     "corrected" into names;
  3. non-overlapping best spans win (longest, then highest score).

The result is a list of `Piece`s, which the MT stage turns into an input
string (with names protected) and the UI renders with highlights.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from rapidfuzz import fuzz

from ..textnorm import AR_PROCLITICS, norm_token
from .lexicon import Lexicon, Variant, phonetic
from .slang import Glossary, Term

try:
    from wordfreq import zipf_frequency
except Exception:  # pragma: no cover - optional dependency
    zipf_frequency = None

CUES = {
    "es": {"de", "para", "a", "pase", "tiro", "gol", "remate", "centro", "falta", "entra", "sale"},
    "fr": {"de", "pour", "a", "passe", "tir", "but", "frappe", "centre", "faute", "entre", "sort"},
    "de": {"von", "fur", "an", "auf", "zu", "pass", "schuss", "tor", "flanke", "foul", "kommt", "geht"},
    "it": {"di", "per", "a", "passaggio", "tiro", "gol", "cross", "fallo", "entra", "esce", "da"},
    "ar": {"من", "الي", "لـ", "تمريره", "تسديده", "هدف", "عرضيه", "خطا", "يدخل", "يخرج", "اللاعب", "النجم"},
}
_ELISION = re.compile(r"^((?:l|d|j|n|s|c|qu|un|dell|all|nell|dall|sull|lorsqu|jusqu)['’])(.+)$", re.I)
_EDGE = re.compile(r"^([\"'¡¿«(\[]*)(.*?)([\"'.,!?;:»)\]…،؛؟]*)$", re.S)


@dataclass
class Piece:
    text: str                 # display text (corrected)
    kind: str = "word"        # word | name | term
    heard: str | None = None  # what ASR produced (if changed)
    entity: str | None = None
    latin: str | None = None
    en: str | None = None
    norm: str | None = None
    cat: str | None = None
    score: float | None = None
    pre: str = ""             # leading punctuation / proclitic
    post: str = ""            # trailing punctuation
    keep: bool = False        # glossary term the MT model already translates correctly

    def surface(self) -> str:
        return f"{self.pre}{self.text}{self.post}"

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, "")}


@dataclass
class Candidate:
    start: int
    end: int
    variant: Variant
    score: float
    proclitic: str = ""


def _threshold(nchars: int) -> float:
    if nchars <= 3:
        return 101.0  # exact only (handled separately)
    if nchars <= 5:
        return 90.0
    if nchars <= 7:
        return 84.0
    return 80.0


class Corrector:
    def __init__(self, lexicon: Lexicon, glossary: Glossary | None, use_names: bool = True,
                 use_slang: bool = True):
        self.lex = lexicon
        self.glossary = glossary
        self.lang = lexicon.lang
        self.use_names = use_names
        self.use_slang = use_slang
        self.cues = CUES.get(self.lang, set())

    # ------------------------------------------------------------------
    def _common(self, word: str) -> float:
        if zipf_frequency is None or not word:
            return 0.0
        try:
            return zipf_frequency(word, self.lang)
        except Exception:
            return 0.0

    def _edge_common(self, tok: str, v: Variant) -> bool:
        return tok not in v.norm.split() and self._common(tok) >= 5.0

    def _score(self, span_norm: str, span_nospace: str, v: Variant) -> float:
        if span_norm == v.norm or span_nospace == v.nospace:
            return 100.0
        if v.exact_only:
            return 0.0
        a, b = span_nospace, v.nospace
        if abs(len(a) - len(b)) / max(len(a), len(b)) > 0.34:
            return 0.0
        s = fuzz.ratio(a, b)
        if s >= 68 and phonetic(span_norm) == v.phon and v.phon:
            s = max(s, 90.0)
        return s

    def _candidates(self, norms: list[str], taken: set[int]) -> list[Candidate]:
        out: list[Candidate] = []
        n_tok = len(norms)
        for i in range(n_tok):
            for n in (1, 2, 3):
                j = i + n
                if j > n_tok or any(k in taken for k in range(i, j)):
                    break
                span = norms[i:j]
                if not all(span):
                    break
                forms = [("", " ".join(span))]
                if self.lang == "ar" and len(span[0]) > 3 and span[0][0] in AR_PROCLITICS:
                    forms.append((span[0][0], " ".join([span[0][1:], *span[1:]])))
                cue = i > 0 and norms[i - 1] in self.cues
                for procl, s in forms:
                    s_ns = s.replace(" ", "")
                    if s_ns.isdigit():
                        continue
                    best: Candidate | None = None
                    for v in self.lex.variants:
                        if v.ntoks > n + 1 or n > v.ntoks + 1:
                            continue
                        sc = self._score(s, s_ns, v)
                        if sc <= 0:
                            continue
                        thr = _threshold(len(v.nospace)) - (4 if cue else 0)
                        if sc < 100 and sc < thr:
                            continue
                        if sc < 97 and n == 1 and self._common(s) >= 3.8 and not (cue and sc >= 85):
                            continue  # ordinary word ("diez", "kein") unless a cue says a name follows ("entra Rodrigo")
                        if sc < 100 and n >= 2 and n >= v.ntoks and (
                                self._edge_common(span[0], v) or self._edge_common(span[-1], v)):
                            continue  # "del Madrid" must not swallow the article into "Real Madrid"
                        if best is None or sc > best.score:
                            best = Candidate(i, j, v, sc, procl)
                    if best:
                        out.append(best)
        return out

    # ------------------------------------------------------------------
    def correct(self, words: list[str]) -> list[Piece]:
        # split edge punctuation off every token
        core, pre, post = [], [], []
        for w in words:
            m = _EDGE.match(w)
            p, c, q = (m.group(1), m.group(2), m.group(3)) if m else ("", w, "")
            if self.lang in ("fr", "it"):
                el = _ELISION.match(c)
                if el and len(el.group(2)) > 1:
                    p, c = p + el.group(1), el.group(2)
            core.append(c); pre.append(p); post.append(q)
        norms = [norm_token(c, self.lang) for c in core]
        spans: dict[int, tuple[int, Piece]] = {}
        taken: set[int] = set()

        if self.use_slang and self.glossary:
            for s, e, term in self.glossary.match(norms):
                piece = self._term_piece(core[s:e], term, pre[s], post[e - 1])
                piece.keep = self.glossary.is_mt_ok(piece.text)
                spans[s] = (e, piece)
                taken.update(range(s, e))

        if self.use_names and self.lex.variants:
            cands = self._candidates(norms, taken)
            # longest span first (a fuzzy full name beats an exact surname inside it),
            # but a span longer than its variant only counts when it is near-exact
            cands.sort(key=lambda c: (-(c.end - c.start) if (c.end - c.start) <= c.variant.ntoks or c.score >= 92 else 0,
                                      -c.score))
            for c in cands:
                if any(k in taken for k in range(c.start, c.end)):
                    continue
                taken.update(range(c.start, c.end))
                heard = " ".join(core[c.start:c.end])
                # correct to the matched variant's own spelling ("Juv" -> "Juve", "Mbapé" ->
                # "Mbappé", full name -> full name); generated transliterations map to the
                # known Arabic spelling instead
                fixed = self._display(c.variant) if c.variant.generated else c.variant.surface
                procl = c.proclitic
                if procl == "ل" and fixed.startswith("ال"):
                    procl, fixed = "ل", fixed[1:]  # ل + ال -> لل (للزمالك)
                piece = Piece(text=fixed, kind="name", entity=c.variant.entity.id, latin=c.variant.latin,
                              score=round(c.score, 1), pre=pre[c.start] + procl,
                              post=post[c.end - 1])
                if heard.replace(" ", "") != (procl + fixed).replace(" ", ""):
                    piece.heard = heard
                spans[c.start] = (c.end, piece)

        pieces: list[Piece] = []
        i = 0
        while i < len(words):
            if i in spans:
                end, piece = spans[i]
                pieces.append(piece)
                i = end
            else:
                pieces.append(Piece(text=core[i], pre=pre[i], post=post[i]))
                i += 1
        return pieces

    def _display(self, v: Variant) -> str:
        """Canonical spelling to show in the corrected source transcript."""
        if v.surface and (self.lang != "ar" or re.search(r"[؀-ۿ]", v.surface)):
            # prefer the canonical form of the same variant type
            e = v.entity
            if self.lang != "ar":
                return e.name if v.ntoks >= len(e.name.split()) else v.latin
            ar = [a for a in [*e.aliases, *e.llm_aliases] if re.search(r"[؀-ۿ]", a)]
            if ar:
                full_like = [a for a in ar if len(a.split()) >= 2]
                short_like = [a for a in ar if len(a.split()) == 1]
                if v.ntoks >= 2 and full_like:
                    return full_like[0]
                if short_like:
                    return short_like[0]
            return v.surface
        return v.latin

    @staticmethod
    def _term_piece(core: list[str], term: Term, pre: str, post: str) -> Piece:
        return Piece(text=" ".join(core), kind="term", en=term.en, norm=term.norm, cat=term.cat,
                     entity=term.id, pre=pre, post=post)


def pieces_text(pieces: list[Piece]) -> str:
    return " ".join(p.surface() for p in pieces)
