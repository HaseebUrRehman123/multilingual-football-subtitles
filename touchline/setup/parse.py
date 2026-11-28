"""Match setup: parse lineups the fan types / pastes / uploads, build entities,
and (optionally, once before kickoff) ask the LLM for commentator spellings."""
from __future__ import annotations

import csv
import io
import json
import logging
import re

from ..config import ROOT
from ..glossary.lexicon import Entity
from ..langs import LANGS
from ..rag.llm import LLMError, get_llm
from ..store.db import Store

log = logging.getLogger("touchline.setup")

POS_WORDS = {
    "gk": "GK", "goalkeeper": "GK", "keeper": "GK", "por": "GK", "portero": "GK", "gardien": "GK", "torwart": "GK",
    "portiere": "GK", "df": "DF", "def": "DF", "defender": "DF", "cb": "DF", "lb": "DF", "rb": "DF", "lwb": "DF",
    "rwb": "DF", "mf": "MF", "mid": "MF", "midfielder": "MF", "cm": "MF", "dm": "MF", "cdm": "MF", "am": "MF",
    "cam": "MF", "lm": "MF", "rm": "MF", "fw": "FW", "fwd": "FW", "forward": "FW", "st": "FW", "cf": "FW",
    "lw": "FW", "rw": "FW", "striker": "FW", "winger": "FW",
}
COACH_RE = re.compile(r"^\s*(coach|manager|head coach|entrenador|dt|entraîneur|entraineur|trainer|allenatore|"
                      r"المدرب|مدرب)\s*[:\-–]\s*(.+)$", re.I)
BENCH_RE = re.compile(r"^\s*(bench|subs|substitutes|suplentes|remplaçants|ersatzbank|panchina|reserves|الاحتياط|البدلاء)\s*[:\-–]?\s*(.*)$", re.I)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip(" \t-–•*·,;|")).strip()


def _player_from(chunk: str, bench: bool) -> dict | None:
    s = _clean(chunk)
    if not s:
        return None
    number = None
    position = None
    aliases: list[str] = []
    # aliases in square brackets or after "aka"
    m = re.search(r"\[(.+?)\]", s)
    if m:
        aliases = [_clean(a) for a in re.split(r"[,/;]", m.group(1)) if _clean(a)]
        s = _clean(s[:m.start()] + s[m.end():])
    m = re.search(r"\b(?:aka|a\.k\.a\.|alias)\s+(.+)$", s, re.I)
    if m:
        aliases += [_clean(a) for a in re.split(r"[,/;]", m.group(1)) if _clean(a)]
        s = _clean(s[:m.start()])
    # number: leading "10", "10.", "#10", trailing "(10)" or ", 10"
    m = re.match(r"^#?(\d{1,2})[.)\-:\s]+(.+)$", s)
    if m:
        number, s = int(m.group(1)), m.group(2)
    else:
        m = re.search(r"[\s,(#]+#?(\d{1,2})\)?$", s)
        if m:
            number, s = int(m.group(1)), s[:m.start()]
    # position as prefix "GK:" / suffix "- GK" / "(GK)"
    m = re.match(r"^([A-Za-z]{2,10})\s*[:\-–]\s*(.+)$", s)
    if m and m.group(1).lower() in POS_WORDS:
        position, s = POS_WORDS[m.group(1).lower()], m.group(2)
    m = re.search(r"[\s,(\-–]+([A-Za-z]{2,10})\)?$", s)
    if m and m.group(1).lower() in POS_WORDS:
        position, s = POS_WORDS[m.group(1).lower()], s[:m.start()]
    s = _clean(s.strip("()"))
    if not s or len(s) > 60 or not re.search(r"\w", s):
        return None
    return {"name": s, "number": number, "position": position, "bench": bench, "aliases": aliases}


def parse_players(text: str) -> dict:
    """Free text -> {"players": [...], "coach": str|None}. One player per line, or a
    comma-separated list; numbers/positions/nicknames are optional."""
    players: list[dict] = []
    coach = None
    bench = False
    for line in text.replace("\r", "").split("\n"):
        if not line.strip():
            continue
        m = COACH_RE.match(line)
        if m:
            coach = _clean(m.group(2)); continue
        m = BENCH_RE.match(line)
        if m:
            bench = True
            line = m.group(2)
            if not line.strip():
                continue
        parts = [line]
        if "," in line or ";" in line:
            parts = []
            for part in re.split(r"[,;]", line):
                # "Lionel Messi, 10" / "Messi, FW": a bare number or position belongs to the previous name
                if parts and re.fullmatch(r"\s*(#?\d{1,2}|[A-Za-z]{2,10})\s*", part) and (
                        part.strip().lstrip("#").isdigit() or part.strip().lower() in POS_WORDS):
                    parts[-1] += " " + part.strip()
                else:
                    parts.append(part)
        for part in parts:
            p = _player_from(part, bench)
            if p:
                players.append(p)
    # de-duplicate by name
    seen, out = set(), []
    for p in players:
        k = p["name"].lower()
        if k not in seen:
            seen.add(k); out.append(p)
    return {"players": out, "coach": coach}


def parse_csv(text: str) -> dict:
    """CSV with header: team,number,name,position,role,aliases  (role: player|coach|bench|referee)."""
    rdr = csv.DictReader(io.StringIO(text.strip()))
    teams: dict[str, dict] = {}
    referee = None
    for row in rdr:
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        name = row.get("name") or row.get("player")
        if not name:
            continue
        role = (row.get("role") or "player").lower()
        if role == "referee":
            referee = name; continue
        team = row.get("team") or "Team"
        t = teams.setdefault(team, {"name": team, "players": [], "coach": None})
        if role == "coach":
            t["coach"] = name; continue
        num = row.get("number") or row.get("no") or ""
        pos = (row.get("position") or row.get("pos") or "").lower()
        t["players"].append({
            "name": name, "number": int(num) if num.isdigit() else None,
            "position": POS_WORDS.get(pos, pos.upper() or None), "bench": role == "bench",
            "aliases": [a.strip() for a in re.split(r"[|;/]", row.get("aliases", "")) if a.strip()]})
    names = list(teams)
    res: dict = {"referee": referee}
    if names:
        res["home"] = teams[names[0]]
    if len(names) > 1:
        res["away"] = teams[names[1]]
    return res


def parse_upload(filename: str, data: bytes) -> dict:
    text = data.decode("utf-8-sig", errors="replace")
    fn = filename.lower()
    if fn.endswith(".json"):
        obj = json.loads(text)
        if isinstance(obj, list):
            return {"home": {"name": "Home", "players": obj}}
        return obj
    if fn.endswith(".csv"):
        return parse_csv(text)
    # plain text: two blocks separated by a blank line or "Team:" headers
    blocks = re.split(r"\n\s*\n", text.strip())
    res: dict = {}
    for key, block in zip(("home", "away"), blocks):
        lines = block.strip().split("\n")
        name = None
        if lines and lines[0].strip().endswith(":") or (lines and len(lines) > 1 and not re.search(r"\d", lines[0])
                                                            and "," not in lines[0]):
            name = lines[0].strip().rstrip(":")
            block = "\n".join(lines[1:])
        parsed = parse_players(block)
        res[key] = {"name": name or key.capitalize(), **parsed}
    return res


def builtin_teams() -> list[dict]:
    path = ROOT / "touchline" / "setup" / "builtin_teams.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def setup_from_builtin(team_ids: list[str], referee: str | None = None) -> dict:
    """Match setup from two built-in squads (demo matches, evaluation)."""
    teams = {t["id"]: t for t in builtin_teams()}
    setup: dict = {}
    for side, tid in zip(("home", "away"), team_ids):
        t = teams[tid]
        setup[side] = {"name": t["name"], "short": t.get("short"), "aliases": [t["ar"]] if t.get("ar") else [],
                       "coach": t.get("coach"), "color": t.get("color"), "accent": t.get("accent"),
                       "players": [{"name": p[1], "number": p[0], "position": p[2], "aliases": p[3],
                                    "bench": False} for p in t["players"]]}
    setup["referee"] = referee
    return setup


# ---------------------------------------------------------------------------
def build_entities(setup: dict, alias_map: dict[str, list[str]] | None = None) -> list[Entity]:
    alias_map = alias_map or {}
    ents: list[Entity] = []
    for side in ("home", "away"):
        team = setup.get(side) or {}
        tname = (team.get("name") or side.capitalize()).strip()
        tid = f"{side}"
        ents.append(Entity(id=tid, name=tname, kind="team",
                           aliases=list(team.get("aliases") or []) + ([team["short"]] if team.get("short") else []),
                           llm_aliases=alias_map.get(tname, [])))
        for i, p in enumerate(team.get("players") or []):
            name = (p.get("name") or "").strip()
            if not name:
                continue
            ents.append(Entity(id=f"{side}-{i}", name=name, kind="player", team=tid, team_name=tname,
                               number=p.get("number"), position=p.get("position"),
                               aliases=list(p.get("aliases") or []), llm_aliases=alias_map.get(name, [])))
        if team.get("coach"):
            c = team["coach"].strip()
            ents.append(Entity(id=f"{side}-coach", name=c, kind="coach", team=tid, team_name=tname,
                               llm_aliases=alias_map.get(c, [])))
    if setup.get("referee"):
        r = setup["referee"].strip()
        ents.append(Entity(id="ref", name=r, kind="referee", llm_aliases=alias_map.get(r, [])))
    return ents


def all_names(setup: dict) -> list[str]:
    names = []
    for side in ("home", "away"):
        t = setup.get(side) or {}
        if t.get("name"):
            names.append(t["name"])
        names += [p["name"] for p in t.get("players") or [] if p.get("name")]
        if t.get("coach"):
            names.append(t["coach"])
    if setup.get("referee"):
        names.append(setup["referee"])
    return names


def generate_aliases(store: Store, lang: str, names: list[str]) -> dict[str, list[str]]:
    """Ask Gemini (once, before kickoff, cached) how commentators in `lang`
    write each name. Arabic: Arabic-script spellings. Never on the fast path."""
    result: dict[str, list[str]] = {}
    todo = []
    for n in names:
        cached = store.get_aliases(lang, n)
        if cached is not None:
            result[n] = cached
        else:
            todo.append(n)
    llm = get_llm()
    if not todo or not llm.available:
        return result
    lname = LANGS[lang]["name"]
    script = ("in Arabic script, as Arabic sports commentators and newspapers write them (include the common "
              "variant spellings, and the commonly used short form e.g. surname)") if lang == "ar" else \
        (f"as {lname}-speaking commentators say/write them (short forms, common nicknames, and the spelling a "
         f"{lname} speech recogniser would likely produce if different)")
    schema = {"type": "OBJECT", "properties": {"items": {"type": "ARRAY", "items": {
        "type": "OBJECT", "properties": {"name": {"type": "STRING"},
                                         "variants": {"type": "ARRAY", "items": {"type": "STRING"}}},
        "required": ["name", "variants"]}}}, "required": ["items"]}
    for i in range(0, len(todo), 40):
        batch = todo[i:i + 40]
        try:
            res = llm.generate_json(
                "You help a football subtitle system recognise names. Return at most 4 variants per name. "
                "Do not invent nicknames that are not commonly used.",
                f"Give the variants of each name {script}.\nNames:\n" + "\n".join(batch), schema,
                temperature=0.0, max_tokens=4096)
            got = {it["name"].strip(): [v.strip() for v in it.get("variants", []) if v.strip()][:4]
                   for it in res.get("items", [])}
            for n in batch:
                vs = got.get(n, [])
                store.put_aliases(lang, n, vs)
                result[n] = vs
        except LLMError as e:
            log.warning("alias generation failed: %s", e)
            break
    return result
