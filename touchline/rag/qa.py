"""Grounded question answering over the stored transcript + match setup.

Contract: answers come ONLY from the commentary heard so far (`as_of`) and the
user's match setup. Every factual answer must cite segment ids; an answer
without a valid citation is downgraded to "not mentioned yet". If nothing
relevant was said, the model must say so instead of guessing.
"""
from __future__ import annotations

import re
import time

from rapidfuzz import fuzz

from ..glossary.lexicon import GENERIC_TEAM_WORDS, PARTICLES, Lexicon
from ..textnorm import is_arabic, strip_accents
from ..store.db import Store
from .events import fmt_t
from .llm import LLMError, get_llm
from .retriever import Retriever

SYSTEM = """You are the match assistant inside a live football subtitle app.
You answer a fan's question using ONLY the material provided:
  * SETUP - teams and lineups the fan entered before the match;
  * EVENTS - an automatically extracted timeline (may be incomplete or noisy);
  * TRANSCRIPT - commentary heard so far: English machine translation || original language.
Rules:
1. Never use outside knowledge about real matches, players or results. If the commentary so far does not
   contain the answer, set status "not_mentioned" and say plainly that it has not been mentioned in the
   commentary yet (up to the given stream time). Do not guess.
2. The transcript is speech recognition + machine translation and can contain errors; prefer the original-language
   text when the English looks wrong, and say "the commentator seemed to say" when uncertain.
3. Cite the ids you used (e.g. "S12", "E3", "SETUP") in `citations`. Questions about who plays / positions /
   shirt numbers can be answered from SETUP.
4. "First"/"last"/"latest" refer to chronological order of stream time.
5. Be concise: 1-3 sentences, mention stream time like (12:34) when relevant.
6. status: "answered" (fully supported), "partial" (some support, uncertain), "not_mentioned"."""

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "status": {"type": "STRING", "enum": ["answered", "partial", "not_mentioned"]},
        "answer": {"type": "STRING"},
        "citations": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": ["status", "answer", "citations"],
}

EVENT_NAME = {"goal": "Goal", "yellow": "Yellow card", "red": "Red card", "sub": "Substitution", "penalty": "Penalty",
              "var": "VAR check", "injury": "Injury", "halftime": "Half-time", "fulltime": "Full-time", "save": "Save",
              "offside": "Offside", "corner": "Corner"}
STOP_CAPS = {"var", "what", "who", "when", "where", "how", "did", "has", "was", "the", "real", "first", "half",
             "has", "any", "is", "are", "and", "fc", "ac"}
EVENT_WORDS = {
    "goal": ["score", "goal", "scorer", "net", "equali"],
    "save": ["save", "saved", "keeper deni"],
    "yellow": ["yellow", "booked", "booking", "caution"],
    "red": ["red card", "sent off", "red", "dismiss", "expel"],
    "sub": ["substitut", "replace", "came on", "come on", "subbed", "sub "],
    "penalty": ["penalt", "spot kick"],
    "var": ["var", "video"],
    "injury": ["injur", "hurt", "stretcher"],
}


def _entity_ids(lex: Lexicon, question: str) -> list[str]:
    """Entities named in an English question: full names, surnames, nicknames and
    the distinctive word of a club name ("Marseille", "Zamalek's")."""
    q = strip_accents(question.lower())
    words = re.findall(r"\w+", q)
    ids = []
    for e in lex.entities.values():
        names = {e.name, e.short, *[a for a in e.aliases if not is_arabic(a)]}
        toks = set()
        if e.kind == "team":
            for n in names:
                toks |= {t for t in re.findall(r"\w+", strip_accents(n.lower()))
                         if len(t) >= 4 and t not in GENERIC_TEAM_WORDS and t not in PARTICLES}
        hit = False
        for name in names:
            if not name:
                continue
            n = strip_accents(name.lower())
            if re.search(rf"\b{re.escape(n)}\b", q) or (len(n) > 5 and any(fuzz.ratio(n, w) > 88 for w in words)):
                hit = True
                break
        if hit or toks & set(words):
            ids.append(e.id)
    return ids


def _ctx_time(store: Store, mid: str, as_of: float | None) -> float:
    if as_of is not None:
        return as_of
    m = store.get_match(mid)
    return float(m.get("stream_pos") or 0.0) if m else 0.0


class QA:
    def __init__(self, store: Store):
        self.store = store
        self.retriever = Retriever(store)

    def answer(self, mid: str, question: str, lex: Lexicon, as_of: float | None = None,
               use_llm: bool = True) -> dict:
        t0 = time.perf_counter()
        now = _ctx_time(self.store, mid, as_of)
        eids = _entity_ids(lex, question)
        segs = self.retriever.search(mid, question, upto=now, k=8, entity_ids=eids)
        all_segs = self.store.segments(mid, upto=now)
        recent = all_segs[-6:]
        events = self.store.events(mid, upto=now)
        llm_events = [e for e in events if e["source"] == "llm"]
        events = llm_events or events
        seen = {s["id"] for s in segs}
        segs += [s for s in recent if s["id"] not in seen]
        segs.sort(key=lambda s: (s["t_start"], s["id"]))

        llm = get_llm()
        if use_llm and llm.available:
            try:
                res = self._llm_answer(question, lex, segs, events, now)
                res["mode"] = "llm"
                res["model"] = llm.model_in_use
            except LLMError as e:
                res = self._offline_answer(question, lex, segs, events, now, all_segs)
                res["mode"] = "offline"
                res["note"] = f"LLM unavailable ({str(e)[:80]}); rule-based answer."
        else:
            res = self._offline_answer(question, lex, segs, events, now, all_segs)
            res["mode"] = "offline"
        res["as_of"] = now
        res["latency"] = round(time.perf_counter() - t0, 3)
        res["retrieved"] = [s["id"] for s in segs]
        self.store.log_qa(mid, now, question, res, res["latency"])
        return res

    # ------------------------------------------------------------------
    def _llm_answer(self, question: str, lex: Lexicon, segs: list[dict], events: list[dict], now: float) -> dict:
        ev_txt = "\n".join(
            f"[E{e['id']} {fmt_t(e['t'])}] {e['type']}"
            f"{' - ' + e['player'] if e.get('player') else ''}{' (' + e['team'] + ')' if e.get('team') else ''}"
            f" [from S{e['segment_id']}] ({e['source']})" for e in events) or "(none detected yet)"
        tr_txt = "\n".join(f"[S{s['id']} {fmt_t(s['t_start'])}] {s['en']}  ||  {s['src']}" for s in segs) \
            or "(no commentary yet)"
        prompt = (f"CURRENT STREAM TIME: {fmt_t(now)}\n\nSETUP:\n{lex.describe()}\n\nEVENTS:\n{ev_txt}\n\n"
                  f"TRANSCRIPT EXCERPTS (chronological):\n{tr_txt}\n\nQUESTION: {question}")
        out = get_llm().generate_json(SYSTEM, prompt, SCHEMA, temperature=0.0, max_tokens=1024)
        valid = {f"S{s['id']}" for s in segs} | {f"E{e['id']}" for e in events} | {"SETUP"}
        # accept "S12", "[S12 03:41]", "S12, S14" - smaller models decorate the ids
        found = [m.upper() for c in out.get("citations", []) or [] if isinstance(c, str)
                 for m in re.findall(r"\b(?:[SE]\d+|SETUP)\b", c, flags=re.I)]
        cites = list(dict.fromkeys(c for c in found if c in valid))
        status = out.get("status", "partial")
        answer = out.get("answer", "").strip()
        if status in ("answered", "partial") and not cites:
            status = "not_mentioned"
            answer = f"I can't find that in the commentary so far (up to {fmt_t(now)})."
        return self._package(status, answer, cites, segs, events)

    def _offline_answer(self, question: str, lex: Lexicon, segs: list[dict], events: list[dict], now: float,
                        all_segs: list[dict]) -> dict:
        """Rule-based fallback when no LLM is reachable: question intent + event
        timeline + entity filters, answering with a quote of the commentary."""
        q = question.lower()
        seen = {s["id"] for s in segs}
        pool = segs + [s for s in all_segs if s["id"] not in seen]
        seg_by = {s["id"]: s for s in all_segs}
        nm = f"in the commentary so far (up to {fmt_t(now)})"

        def pkg(status, answer, cites):
            return self._package(status, answer, cites, pool, events)

        def quote(e):
            s = seg_by.get(e["segment_id"])
            return f' The commentator: "{s["en"]}"' if s else ""

        def say(e):
            who = f" by {e['player']}" if e.get("player") else ""
            team = f" ({e['team']})" if e.get("team") else ""
            return f"{EVENT_NAME.get(e['type'], e['type'])}{who}{team} at {fmt_t(e['t'])}.{quote(e)}"

        eids = _entity_ids(lex, question)
        people = [lex.entities[i] for i in eids if lex.entities[i].kind in ("player", "coach", "referee")]
        teams = [lex.entities[i] for i in eids if lex.entities[i].kind == "team"]
        # a name the lineup does not know and the commentary never said -> not mentioned
        caps = re.findall(r"(?<=\s)([A-ZÀ-ÝĀ-ſ][\w'’-]{2,})", " " + question[1:] if question else "")
        unknown = [c for c in caps if c.lower() not in STOP_CAPS and not _entity_ids(lex, c)]
        if unknown and not any(c.lower() in (s["en"] + " " + s["src"]).lower() for c in unknown for s in all_segs):
            return pkg("not_mentioned", f"{unknown[0]} hasn't been mentioned {nm}.", [])

        want = [t for t, words in EVENT_WORDS.items() if any(w in q for w in words)]
        if re.search(r"\b(opened the scoring|winner|winning goal|equali[sz])", q):
            want = ["goal"]
        if re.search(r"\b(score|scoreline)\b", q) and not re.search(r"\bwho\b|\bdid\b|\bhow\b", q) and "goal" not in q:
            upto = now
            if "half" in q:
                ht = [e for e in events if e["type"] == "halftime"]
                upto = ht[0]["t"] if ht else now
            home = next((e for e in lex.entities.values() if e.id == "home"), None)
            away = next((e for e in lex.entities.values() if e.id == "away"), None)
            goals = [e for e in events if e["type"] == "goal" and e["t"] <= upto]
            h = sum(1 for g in goals if home and g.get("team") == home.name)
            a = sum(1 for g in goals if away and g.get("team") == away.name)
            return pkg("partial", f"{home.name if home else 'Home'} {h}-{a} {away.name if away else 'Away'}, counting the "
                                  f"goals detected in the commentary up to {fmt_t(upto)}.",
                       [f"E{g['id']}" for g in goals][:4])
        if "penalty" in want and re.search(r"took|taker|the penalty\?|from the penalty|from the spot|convert", q):
            want = ["penalty"]
        if want:
            typ = want[0]
            # penalty taker: the goal that follows the penalty
            if typ == "penalty" and re.search(r"took|taker|the penalty\?|from the penalty|from the spot|convert", q):
                pens = [e for e in events if e["type"] == "penalty"]
                if not pens:
                    return pkg("not_mentioned", f"No penalty has been mentioned {nm}.", [])
                p = pens[-1]
                after = [e for e in events if e["type"] == "goal" and 0 < e["t"] - p["t"] <= 60]
                if after:
                    g = after[0]
                    return pkg("partial", f"The penalty at {fmt_t(p['t'])} was followed by a goal"
                                          f"{' by ' + g['player'] if g.get('player') else ''} at {fmt_t(g['t'])}.{quote(g)}",
                               [f"E{p['id']}", f"E{g['id']}", f"S{g['segment_id']}"])
                nxt = [s for s in all_segs if 0 < s["t_start"] - p["t"] <= 30]
                extra = f' Next, the commentator said: "{nxt[0]["en"]}"' if nxt else ""
                return pkg("partial", f"No, no goal is reported straight after the penalty at {fmt_t(p['t'])}.{extra}",
                           [f"E{p['id']}"] + ([f"S{nxt[0]['id']}"] if nxt else []))
            evs = [e for e in events if e["type"] == typ]
            if teams:
                tn = {t.name for t in teams}
                mine_t = [e for e in evs if e.get("team") in tn]
                # goals whose team is unknown (scorer misheard, club called by a nickname) still count
                evs = mine_t or [e for e in evs if not e.get("team")] or ([] if typ == "goal" else evs)
            if people:
                pn = {p.name for p in people}
                mine = [e for e in evs if e.get("player") in pn]
                if q.startswith(("did ", "has ", "was ", "is ")) and not mine:
                    return pkg("not_mentioned", f"No {EVENT_NAME[typ].lower()} for {people[0].name} has been mentioned {nm}.", [])
                evs = mine or evs
            if not evs:
                return pkg("not_mentioned", f"No {EVENT_NAME.get(typ, typ).lower()} has been mentioned {nm}.", [])
            if re.search(r"equali[sz]", q) and typ == "goal":
                eq = [e for e in evs if re.search(r"equali[sz]|level|one-all|1-1", e.get("detail") or "", re.I)]
                pick = (eq or evs)[0]
            elif re.search(r"\b(last|latest|recent|just|winner|winning|final)\b", q):
                pick = evs[-1]
            elif re.search(r"\bsecond\b", q):
                pick = evs[min(1, len(evs) - 1)]
            elif re.search(r"\bthird\b", q):
                pick = evs[min(2, len(evs) - 1)]
            else:
                pick = evs[0]
            more = f" {len(evs)} so far." if len(evs) > 1 and not people else ""
            return pkg("partial", say(pick) + more, [f"E{pick['id']}", f"S{pick['segment_id']}"])
        # extractive: what was said about a player/team, or the best retrieved line
        if people or teams:
            ids = {e.id for e in people + teams}
            hits = [s for s in all_segs if any(p.get("entity") in ids for p in s.get("pieces") or [])]
            if not hits:
                return pkg("not_mentioned", f"{(people + teams)[0].name} hasn't been mentioned {nm}.", [])
            best = hits[-3:]
            return pkg("partial", " ".join(f'({fmt_t(s["t_start"])}) "{s["en"]}"' for s in best),
                       [f"S{s['id']}" for s in best])
        scored = sorted([s for s in segs if s.get("_score", 0) > 0], key=lambda s: -s["_score"])
        if not scored:
            return pkg("not_mentioned", f"I can't find that {nm}.", [])
        best = scored[0]
        return pkg("partial", f'Closest commentary ({fmt_t(best["t_start"])}): "{best["en"]}"', [f"S{best['id']}"])

    @staticmethod
    def _package(status: str, answer: str, cites: list[str], segs: list[dict], events: list[dict]) -> dict:
        seg_by = {f"S{s['id']}": s for s in segs}
        ev_by = {f"E{e['id']}": e for e in events}
        sources = []
        for c in cites:
            if c in seg_by:
                s = seg_by[c]
                sources.append({"id": c, "kind": "segment", "t": s["t_start"], "en": s["en"], "src": s["src"]})
            elif c in ev_by:
                e = ev_by[c]
                sources.append({"id": c, "kind": "event", "t": e["t"], "type": e["type"],
                                "player": e.get("player"), "team": e.get("team")})
            elif c == "SETUP":
                sources.append({"id": c, "kind": "setup"})
        return {"status": status, "answer": answer, "citations": cites, "sources": sources}
