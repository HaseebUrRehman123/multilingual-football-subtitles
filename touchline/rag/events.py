"""Match-event timeline extracted from the transcript (slow path).

1. Rules (instant, offline): English patterns on the subtitle + glossary
   categories on the corrected source (so a mistranslated "golazo" still
   counts). Repeats ("GOAL! GOAL! GOAL!") within a window merge into one event.
2. LLM check (optional, async, batched): Gemini re-reads recent transcript
   and returns structured events with segment citations; these are stored as
   source='llm' and preferred by the Q&A when present.
"""
from __future__ import annotations

import logging
import re
import threading
import time

from ..config import settings
from ..glossary.lexicon import Lexicon
from ..store.db import Store
from .llm import LLMError, get_llm

log = logging.getLogger("touchline.events")

PATTERNS: dict[str, list[str]] = {
    "goal": [r"\bgo+a+l+\b", r"\bscor(es|ed|ing)\b", r"\bback of the net\b", r"\bfinds the net\b",
             r"\bequali[sz](es|er|ed)\b", r"\bnets\b", r"\bopens the scoring\b", r"\bit'?s in\b"],
    "yellow": [r"\byellow card\b", r"\byellow for\b", r"\bbooked\b", r"\bbooking\b", r"\bcautioned\b"],
    "red": [r"\bred card\b", r"\bsent off\b", r"\bsending off\b", r"\bsecond yellow\b", r"\bexpelled\b"],
    "penalty": [r"\bpenalty\b(?! (area|box|spot\b(?! kick)))", r"\bspot kick\b"],
    "sub": [r"\bsubstitution\b", r"\bcomes on\b", r"\breplac(es|ed|ing)\b", r"\bcoming on\b", r"\bgoes off\b"],
    "offside": [r"\boffside\b"],
    "var": [r"\bvar\b", r"\bvideo (review|referee)\b"],
    "save": [r"\bsaves?\b", r"\bgreat stop\b", r"\bdenied by\b", r"\bkeeper (stops|denies)\b"],
    "injury": [r"\binjur(y|ed)\b", r"\bstretcher\b"],
    "corner": [r"(?<!top )(?<!bottom )(?<!far )(?<!near )(?<!left )(?<!right )\bcorner\b(?! flag)"],
    "halftime": [r"\bhalf[- ]time\b", r"\bend of the first half\b"],
    "fulltime": [r"\bfull[- ]time\b", r"\bfinal whistle\b", r"\bit'?s all over\b"],
}
GOAL_EXCLUDE = re.compile(r"goal ?(kick|keeper|keepers|line|post|posts|mouth|area|scorer)s?|"
                          r"(on|at|towards|toward|in front of|near|wide of|over the|disallowed|no) goal", re.I)
MERGE_WINDOW = {"goal": 20.0, "red": 30.0, "yellow": 25.0, "penalty": 40.0, "var": 40.0,
                "halftime": 120.0, "fulltime": 120.0}
KEY_TYPES = ("goal", "red", "yellow", "penalty", "sub", "var", "injury", "halftime", "fulltime")
CAT_MAP = {"goal": "goal", "yellow": "yellow", "red": "red", "penalty": "penalty", "sub": "sub",
           "offside": "offside", "var": "var", "save": "save", "corner": "corner"}


def detect_types(en: str, pieces: list[dict]) -> list[str]:
    low = en.lower()
    found: list[str] = []
    for typ, pats in PATTERNS.items():
        for p in pats:
            if re.search(p, low):
                if typ == "goal" and GOAL_EXCLUDE.search(low) and not re.search(r"\bgo+a+l+!|\bscor", low):
                    continue
                found.append(typ)
                break
    for p in pieces:
        if p.get("kind") == "term" and CAT_MAP.get(p.get("cat", "")):
            t = CAT_MAP[p["cat"]]
            if t not in found:
                found.append(t)
    if ("fulltime" in found or "halftime" in found) and "goal" in found:
        found.remove("goal")  # "wins by two goals to one" is a recap, not a new goal
    return found


class EventTracker:
    """Rule-based timeline + optional LLM verification for one match."""

    def __init__(self, store: Store, mid: str, lexicon: Lexicon, notify=None):
        self.store = store
        self.mid = mid
        self.lex = lexicon
        self.notify = notify or (lambda ev: None)
        self.last: dict[str, dict] = {}
        self.recent: list[dict] = []
        self.pending_llm: list[int] = []
        self.llm_busy = False
        self.last_llm = 0.0

    def _who(self, seg: dict, types: list[str] | None = None) -> tuple[str | None, str | None]:
        player, team = self._names_in(seg)
        # a goal phrase names its scorer itself (or in the next phrase); borrowing the previous
        # phrase's player credited a booked defender with a goal whose scorer was misheard
        if not player and "goal" not in (types or []):
            # "...foul by Tchouaméni on Yamal," | "yellow card."  -> look back a few seconds
            for prev in reversed(self.recent):
                if seg["t_start"] - prev["t_end"] > 5:
                    break
                p2, t2 = self._names_in(prev)
                if p2:
                    return p2, team or t2
        return player, team

    def _names_in(self, seg: dict) -> tuple[str | None, str | None]:
        player = team = None
        for p in seg.get("pieces") or []:
            if p.get("kind") != "name":
                continue
            e = self.lex.entities.get(p.get("entity"))
            if not e:
                continue
            if e.kind == "player" and not player:
                player, team = e.name, e.team_name
            elif e.kind == "team" and not team:
                team = e.name
        return player, team

    def on_segment(self, seg: dict) -> list[dict]:
        types = detect_types(seg.get("en", ""), seg.get("pieces") or [])
        out = []
        player, team = self._who(seg, types)
        # "Goal! Stunning goal" | "from Mbappé!" -> the name arrives in the next phrase
        named, named_team = self._names_in(seg)
        if named:
            for prev in self.last.values():
                if not prev.get("player") and prev["type"] in KEY_TYPES and 0 <= seg["t_start"] - prev["t"] <= 8:
                    prev["player"], prev["team"] = named, prev.get("team") or named_team
                    self.store.update_event(prev["id"], player=named, team=prev["team"])
                    out.append(dict(prev, updated=True))
        for typ in types:
            prev = self.last.get(typ)
            win = MERGE_WINDOW.get(typ, 15.0)
            if prev and seg["t_start"] - prev["t"] <= win:
                if not prev.get("player") and player and seg["t_start"] - prev["t"] <= 20:
                    prev["player"], prev["team"] = player, team or prev.get("team")
                    self.store.update_event(prev["id"], player=player, team=prev["team"])
                    out.append(dict(prev, updated=True))
                continue
            ev = {"type": typ, "t": seg["t_start"], "team": team, "player": player,
                  "detail": seg.get("en", "")[:160], "segment_id": seg["id"], "source": "rule",
                  "confidence": 0.5}
            ev["id"] = self.store.add_event(self.mid, typ, ev["t"], team, player, ev["detail"], seg["id"],
                                            "rule", 0.5)
            self.last[typ] = ev
            out.append(ev)
        self.recent = (self.recent + [seg])[-3:]
        for ev in out:
            self.notify(ev)
        if any(e["type"] in KEY_TYPES for e in out):
            self.pending_llm.append(seg["id"])
        return out

    # ---- LLM verification ----------------------------------------------------
    def maybe_llm_pass(self, force: bool = False) -> None:
        llm = get_llm()
        if not llm.available or self.llm_busy:
            return
        if llm.local and not settings.local_llm_events:
            return  # a local model would take minutes here and slow Whisper down (see config)
        if not force and (not self.pending_llm or time.time() - self.last_llm < 20):
            return
        self.llm_busy = True
        self.pending_llm.clear()
        threading.Thread(target=self._llm_pass, daemon=True).start()

    def _llm_pass(self) -> None:
        try:
            segs = self.store.segments(self.mid)
            if not segs:
                return
            text = "\n".join(f"[S{s['id']} {fmt_t(s['t_start'])}] {s['en']}  ||  {s['src']}" for s in segs[-220:])
            schema = {"type": "OBJECT", "properties": {"events": {"type": "ARRAY", "items": {
                "type": "OBJECT", "properties": {
                    "type": {"type": "STRING", "enum": list(KEY_TYPES)},
                    "segment": {"type": "STRING"}, "player": {"type": "STRING"},
                    "team": {"type": "STRING"}, "detail": {"type": "STRING"}},
                "required": ["type", "segment", "detail"]}}}, "required": ["events"]}
            res = get_llm().generate_json(
                "You extract match events from live football commentary transcripts (machine-translated, "
                "may contain ASR errors). Only report events the commentary clearly states actually happened "
                "(not chances, not replays of the same event, not hypotheticals). One entry per real event. "
                "Use player/team names from the lineup when possible.",
                f"LINEUP:\n{self.lex.describe()}\n\nTRANSCRIPT (id, stream time, English || source):\n{text}\n\n"
                "Return the list of events with the id of the segment where each one happens.",
                schema)
            by_id = {f"S{s['id']}": s for s in segs}
            self.store.delete_events(self.mid, "llm")
            for ev in res.get("events", []):
                seg = by_id.get(ev.get("segment", "").strip())
                if not seg:
                    continue
                self.store.add_event(self.mid, ev["type"], seg["t_start"], ev.get("team") or None,
                                     ev.get("player") or None, ev.get("detail", "")[:200], seg["id"], "llm", 0.85)
            self.notify({"type": "_refresh"})
        except LLMError as e:
            log.warning("LLM event pass failed: %s", e)
        except Exception:  # pragma: no cover
            log.exception("LLM event pass crashed")
        finally:
            self.last_llm = time.time()
            self.llm_busy = False


def fmt_t(t: float) -> str:
    t = max(0, int(t))
    return f"{t // 60:02d}:{t % 60:02d}"
