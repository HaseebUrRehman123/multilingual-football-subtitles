"""Entity lexicon built from the user's match setup.

Every player / team / coach / referee becomes an `Entity`; each entity expands
into surface `Variant`s (full name, surname with particles, nickname, shirt
number phrase, Arabic-script spellings, LLM-suggested commentator spellings).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..textnorm import is_arabic, norm_token, normalize_arabic, strip_accents
from .translit import latin_to_arabic

GENERIC_TEAM_WORDS = {"real", "city", "united", "club", "sporting", "athletic", "atletico", "atlético",
                      "olympique", "borussia", "saint", "germain", "racing", "deportivo", "union", "unión",
                      "hotspur", "rovers", "wanderers", "county", "football", "calcio", "sport", "dynamo",
                      "inter", "internazionale", "paris", "milan"}
PARTICLES = {"de", "da", "di", "del", "della", "van", "von", "der", "den", "dos", "das", "do",
             "du", "le", "la", "el", "al", "ter", "ten", "mac", "mc", "st", "bin", "ben", "abu"}


@dataclass
class Entity:
    id: str
    name: str                     # canonical display name (as the user typed it)
    kind: str = "player"          # player | team | coach | referee | other
    team: str | None = None       # team entity id for players/coaches
    team_name: str | None = None
    number: int | None = None
    position: str | None = None
    aliases: list[str] = field(default_factory=list)       # user-provided nicknames
    llm_aliases: list[str] = field(default_factory=list)   # setup-time LLM spellings
    short: str = ""                                        # how commentators usually say it

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in
                ("id", "name", "kind", "team", "team_name", "number", "position", "aliases", "llm_aliases", "short")}


@dataclass
class Variant:
    entity: Entity
    surface: str      # surface form in source script
    norm: str         # normalised, space-joined
    nospace: str
    ntoks: int
    latin: str        # Latin form injected into MT input / English output
    phon: str         # phonetic key (metaphone or Arabic consonant skeleton)
    exact_only: bool  # short / ambiguous variants must match exactly
    generated: bool = False  # rule-based transliteration (not a known-correct spelling)


NAME_SUFFIXES = {"junior", "júnior", "jr", "jr.", "filho", "neto", "sobrinho", "ii", "iii"}


def short_name(full: str) -> str:
    toks = full.split()
    if len(toks) >= 2 and toks[-1].lower() in NAME_SUFFIXES:
        toks = toks[:-1]  # "Vinícius Júnior" is "Vinícius" on air
        if len(toks) == 1:
            return toks[0]
    if len(toks) <= 1:
        return full
    # keep particles attached: "Kevin De Bruyne" -> "De Bruyne"
    i = len(toks) - 1
    while i - 1 >= 1 and toks[i - 1].lower() in PARTICLES:
        i -= 1
    return " ".join(toks[i:])


_AR_FOLD = str.maketrans({"ص": "س", "ز": "س", "ث": "س", "ذ": "س", "ظ": "س", "ط": "ت", "ض": "د",
                          "ق": "ك", "غ": "ج", "ء": "", "ع": ""})


def arabic_skeleton(s: str) -> str:
    """Consonant skeleton with the letter confusions typical of transliterated
    foreign names folded together (Wirtz: فيرتز / فيرتس, g: غ / ج, ...)."""
    s = normalize_arabic(s).translate(_AR_FOLD)
    s = re.sub(r"^ال", "", s)
    s = re.sub(r"[اويه\s]", "", s)
    return re.sub(r"(.)\1+", r"\1", s)


_PHON_RULES = [
    (r"ph", "f"), (r"ck", "k"), (r"sch", "s"), (r"sh", "s"), (r"ch", "s"), (r"gh", "g"),
    (r"qu", "k"), (r"gu(?=[ei])", "g"), (r"c(?=[eiy])", "s"), (r"c", "k"), (r"q", "k"),
    (r"x", "ks"), (r"z", "s"), (r"v", "b"), (r"w", "b"), (r"y", "i"), (r"j", "i"),
    (r"ll", "i"), (r"gn", "ni"), (r"h", ""),
]


def latin_phonetic(s: str) -> str:
    """Language-agnostic sound key for Latin-script names (a light metaphone):
    folds spellings that Whisper confuses across es/fr/de/it - c/k/q, s/z,
    b/v/w, i/y/j, silent h, doubled letters - then drops inner vowels."""
    s = re.sub(r"[^a-z]", "", strip_accents(s.lower()))
    if not s:
        return ""
    for pat, rep in _PHON_RULES:
        s = re.sub(pat, rep, s)
    s = re.sub(r"(.)\1+", r"\1", s)
    if not s:
        return ""
    head, tail = s[0], re.sub(r"[aeiou]", "", s[1:])
    return head + tail


def phonetic(s: str) -> str:
    if is_arabic(s):
        return arabic_skeleton(s)
    return latin_phonetic(s)


def _norm_phrase(s: str, lang: str) -> str:
    return " ".join(t for t in (norm_token(x, lang) for x in s.split()) if t)


class Lexicon:
    def __init__(self, entities: list[Entity], lang: str):
        self.lang = lang
        self.entities = {e.id: e for e in entities}
        self.variants: list[Variant] = []
        self._build()

    def _add(self, e: Entity, surface: str, latin: str, exact_only: bool = False, generated: bool = False) -> None:
        n = _norm_phrase(surface, self.lang)
        if not n:
            return
        if any(v.entity.id == e.id and v.norm == n for v in self.variants):
            return
        self.variants.append(Variant(
            entity=e, surface=surface, norm=n, nospace=n.replace(" ", ""), ntoks=len(n.split()),
            latin=latin, phon=phonetic(n), exact_only=exact_only or len(n.replace(" ", "")) <= 3,
            generated=generated))

    def _build(self) -> None:
        ar = self.lang == "ar"
        for e in self.entities.values():
            full = e.name.strip()
            short = e.short or (short_name(full) if e.kind in ("player", "coach", "referee") else full)
            e.short = short
            forms = [(full, full), (short, short)]
            for a in e.aliases:
                forms.append((a, a if not is_arabic(a) else (full if len(a.split()) >= 2 else short)))
            for latin_surface, latin in forms:
                if is_arabic(latin_surface):
                    self._add(e, latin_surface, latin)
                    continue
                if not ar:
                    self._add(e, latin_surface, latin)
                else:
                    # Arabic commentary: names appear in Arabic script, sometimes Latin
                    self._add(e, latin_surface, latin, exact_only=True)
                    for v in latin_to_arabic(latin_surface):
                        self._add(e, v, latin, generated=True)
            for a in e.llm_aliases:
                if ar and not is_arabic(a):
                    continue
                self._add(e, a, full if len(a.split()) >= 2 else short)
            # Team names also match without "FC"/"CF"/"AC" decorations, and by their
            # distinctive single word ("Bayern", "Madrid", "Juventus")
            if e.kind == "team":
                bare = re.sub(r"\b(FC|CF|AC|SC|SSC|AS|SL|CD|RC|1\.)\b\.?", "", full).strip()
                if bare and bare != full:
                    self._add(e, bare, bare)
                if not ar:
                    for tok in re.split(r"[\s\-]+", bare or full):
                        if len(tok) >= 5 and tok.lower() not in GENERIC_TEAM_WORDS:
                            self._add(e, tok, tok)

    # helpers used by prompts / UI ------------------------------------------
    def hotwords(self, max_chars: int = 320) -> str:
        """Names for Whisper biasing in the script the commentator will use."""
        out, seen = [], set()
        prio = sorted(self.entities.values(), key=lambda e: (e.kind != "team", e.kind != "player"))
        for e in prio:
            if self.lang == "ar":
                ar_known = [a for a in [*e.aliases, *e.llm_aliases] if is_arabic(a)]
                short_ar = [a for a in ar_known if len(a.split()) == 1]
                cands = (short_ar or ar_known)[:1] or latin_to_arabic(e.short)[:1]
            else:
                cands = [e.short]
            for c in cands:
                if c and c not in seen:
                    seen.add(c); out.append(c)
        s = ", ".join(out)
        return s[:max_chars].rsplit(",", 1)[0] if len(s) > max_chars else s

    def players_by_team(self) -> dict[str, list[Entity]]:
        res: dict[str, list[Entity]] = {}
        for e in self.entities.values():
            if e.kind in ("player", "coach"):
                res.setdefault(e.team_name or "?", []).append(e)
        return res

    def describe(self) -> str:
        """Compact lineup text for LLM prompts."""
        lines = []
        for e in self.entities.values():
            if e.kind == "team":
                lines.append(f"TEAM: {e.name}")
        for team, ps in self.players_by_team().items():
            body = ", ".join(
                f"{p.name}{' #' + str(p.number) if p.number else ''}{' (' + p.position + ')' if p.position else ''}"
                f"{' [coach]' if p.kind == 'coach' else ''}" for p in ps)
            lines.append(f"{team}: {body}")
        for e in self.entities.values():
            if e.kind in ("referee", "other"):
                lines.append(f"{e.kind.upper()}: {e.name}")
        return "\n".join(lines)
