"""Test double for the Whisper engine (integration tests and UI demos only).

Returns the words of a scripted match whose (synthetic) timing falls inside the
audio buffer it is given, with a simulated decode cost. Everything downstream
- LocalAgreement commits, chunking, correction, MT, subtitles, latency
acknowledgements - runs for real. Enable with TL_FAKE_ASR=<script.json>.
It never runs unless that variable is set.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from .streaming import SR, Word


def pick_script(spec: str, lang: str | None = None, match: dict | None = None) -> str:
    """TL_FAKE_ASR may be one script or a folder of scripts: pick the one in the
    match's language, preferring the one whose teams match the setup."""
    p = Path(spec)
    if p.is_file():
        return str(p)
    cands = []
    for f in sorted(p.glob("*.json")):
        s = json.loads(f.read_text(encoding="utf-8"))
        if lang and s.get("lang") != lang:
            continue
        score = 0
        if match:
            title = (match.get("home") or "") + " " + (match.get("away") or "")
            score = sum(1 for t in (s.get("title") or "").split(" v ")[0:1] + [s.get("title", "")] if t and t.split(" (")[0].split(" v ")[0] in title)
        cands.append((score, str(f)))
    if not cands:
        raise FileNotFoundError(f"no scripted test match for language {lang!r} in {spec}")
    return max(cands)[1]


class ScriptedEngine:
    def __init__(self, script_path: str, decode_cost_s: float = 0.35, field: str = "asr"):
        script = json.loads(Path(script_path).read_text(encoding="utf-8"))
        self.model_size = "scripted-test-double"
        self.cost = decode_cost_s
        self.words: list[Word] = []
        self.seg_ends: list[float] = []
        for u in script["utterances"]:
            toks = (u.get(field) or u["src"]).split()
            step = u.get("dur", 4.0) / max(1, len(toks))
            for i, tok in enumerate(toks):
                self.words.append(Word(u["t"] + i * step, u["t"] + (i + 0.8) * step, tok))
            self.seg_ends.append(u["t"] + u.get("dur", 4.0))

    def transcribe(self, audio, lang, prompt="", hotwords="", vad=True, task="transcribe", beam_size=1,
                   offset: float = 0.0, fallback: bool = True, max_new_tokens=None):
        time.sleep(self.cost)
        end = offset + len(audio) / SR
        # the decoder only "hears" words that have finished before the end of the buffer;
        # the very last word is sometimes still uncertain (exercise LocalAgreement)
        out = [Word(w.start - offset, w.end - offset, w.text) for w in self.words
               if w.start >= offset - 0.05 and w.end <= end]
        if out and (end * 10) % 3 < 1:
            out = out[:-1]  # last word not yet recognised in this pass
        # like Whisper: one segment per utterance, ends relative to the buffer
        ends = [e - offset for e in self.seg_ends if offset < e <= end]
        if out and (not ends or ends[-1] < out[-1].end):
            ends.append(out[-1].end)
        return out, ends
