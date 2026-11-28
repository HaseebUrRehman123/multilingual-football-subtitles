"""One live subtitle session (one WebSocket / one audio source).

Threads
  asr  : audio queue -> StreamingASR (LocalAgreement) -> committed words
  mt   : words -> Chunker -> ChunkProcessor (correct + protect + MT) -> subtitle
         layout -> store -> emit cue                      (FAST PATH, no LLM)
  slow : stored segment -> embedding, event rules, batched LLM event check
                                                          (SLOW PATH, may be slow)
Latency is stamped at every stage on the server wall clock; the browser acks
the moment each cue is painted, on its own clock, and an NTP-style ping keeps
the offset so spoken-word -> on-screen delay is measured end to end.
"""
from __future__ import annotations

import bisect
import logging
import queue
import statistics
import threading
import time

import numpy as np

from ..asr.streaming import SR, ASREngine, StreamingASR, Word
from ..config import settings
from ..glossary.lexicon import Lexicon
from ..glossary.slang import glossary_for_match
from ..rag.events import EventTracker
from ..setup.parse import build_entities
from ..store.db import Store
from .chunker import Chunker
from .processor import ChunkProcessor
from .segmenter import layout

log = logging.getLogger("touchline.session")
STAGES = ("asr", "wait", "correct", "mt", "deliver", "e2e")


def match_lexicon(match: dict) -> Lexicon:
    setup = match.get("setup") or {}
    return Lexicon(build_entities(setup, setup.get("_aliases") or {}), match["lang"])


class Timeline:
    """Maps stream sample index -> (client wall clock, media time)."""

    def __init__(self) -> None:
        self.ends: list[int] = []
        self.walls: list[float] = []
        self.medias: list[float] = []

    def add(self, end_sample: int, wall_end: float, media_end: float) -> None:
        self.ends.append(end_sample); self.walls.append(wall_end); self.medias.append(media_end)

    def at(self, t_stream: float) -> tuple[float, float]:
        s = int(t_stream * SR)
        if not self.ends:
            return 0.0, t_stream
        i = min(bisect.bisect_left(self.ends, s), len(self.ends) - 1)
        back = (self.ends[i] - s) / SR
        return self.walls[i] - back, self.medias[i] - back


class LatencyStats:
    def __init__(self) -> None:
        self.data: dict[str, list[float]] = {k: [] for k in STAGES}
        self.lock = threading.Lock()

    def add(self, **vals: float) -> None:
        with self.lock:
            for k, v in vals.items():
                if v is not None and k in self.data and -1 < v < 120:
                    self.data[k].append(v)

    def summary(self) -> dict:
        with self.lock:
            out = {}
            for k, xs in self.data.items():
                if xs:
                    s = sorted(xs)
                    out[k] = {"p50": round(statistics.median(s), 3),
                              "p95": round(s[min(len(s) - 1, int(0.95 * len(s)))], 3),
                              "mean": round(sum(s) / len(s), 3), "n": len(s)}
            return out


class LiveSession:
    def __init__(self, match: dict, store: Store, emit, asr_engine: ASREngine | None = None,
                 use_names: bool = True, use_slang: bool = True, hotwords: bool | None = None):
        self.match = match
        self.mid = match["id"]
        self.lang = match["lang"]
        self.store = store
        self.emit = emit  # thread-safe callable(dict)
        self.lexicon = match_lexicon(match)
        self.processor = ChunkProcessor(self.lang, self.lexicon,
                                        glossary_for_match(self.lang, (match.get("setup") or {}).get("terms")),
                                        use_names=use_names, use_slang=use_slang)
        self.engine = asr_engine or ASREngine.get(lang=self.lang, match=match)
        use_hot = settings.asr_use_hotwords if hotwords is None else hotwords
        self.hotwords = self.lexicon.hotwords() if use_hot else ""
        self.asr = self._new_asr()
        self.chunker = Chunker(max_words=settings.chunk_max_words, max_span_s=settings.chunk_max_span_s)
        self.timeline = Timeline()
        self.clock_offset = 0.0  # server_wall - client_wall
        self.lat = LatencyStats()
        self.events = EventTracker(store, self.mid, self.lexicon, notify=self._on_event)
        self.audio_q: queue.Queue = queue.Queue()
        self.word_q: queue.Queue = queue.Queue()
        self.slow_q: queue.Queue = queue.Queue()
        self.running = True
        self.samples_in = 0
        self.cues_out = 0
        self.pending: dict[int, dict] = {}
        self.last_hyp = ""
        self.last_stats = 0.0
        self.min_media = float(match.get("stream_pos") or 0.0)
        self.behind_count = 0
        self.threads = [threading.Thread(target=f, daemon=True, name=f"tl-{n}")
                        for n, f in (("asr", self._asr_loop), ("mt", self._mt_loop), ("slow", self._slow_loop))]
        for t in self.threads:
            t.start()

    def _new_asr(self) -> StreamingASR:
        return StreamingASR(self.engine, self.lang, hotwords=self.hotwords)

    # ---- input from the socket ------------------------------------------------------
    def feed(self, pcm16: bytes, media_end: float, client_wall_end: float) -> None:
        samples = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
        self.audio_q.put((samples, media_end, client_wall_end))

    def seek(self) -> None:
        """Playback jumped (file mode): finish what we have and start a fresh ASR buffer."""
        self.audio_q.put("SEEK")

    def ping(self, client_t: float, server_t_sent: float) -> None:
        now = time.time()
        rtt = now - server_t_sent
        self.clock_offset = (server_t_sent + rtt / 2) - client_t

    def ack(self, cue_id: int, shown_client: float) -> None:
        info = self.pending.pop(cue_id, None)
        if not info:
            return
        shown = shown_client + self.clock_offset
        deliver = shown - info["emitted"]
        e2e = shown - info["spoken_mean"]
        e2e_last = shown - info["spoken_last"]
        self.lat.add(deliver=deliver, e2e=e2e)
        if info.get("seg_id"):
            self.store.update_latency(info["seg_id"], displayed=shown, deliver=round(deliver, 3),
                                      e2e=round(e2e, 3), e2e_last=round(e2e_last, 3))

    def stop(self) -> None:
        self.audio_q.put(None)

    # ---- ASR thread -----------------------------------------------------------------
    def _asr_loop(self) -> None:
        try:
            while True:
                try:
                    item = self.audio_q.get(timeout=0.05)
                except queue.Empty:
                    item = False
                stop = item is None
                while item not in (False, None):
                    if item == "SEEK":
                        self.word_q.put(self.asr.finish())
                        self.word_q.put("FLUSH")
                        self.asr = self._new_asr()
                        self.samples_in = 0
                        self.timeline = Timeline()
                    else:
                        samples, media_end, wall_end = item
                        self.asr.insert_audio(samples)
                        self.samples_in += len(samples)
                        self.timeline.add(self.samples_in, wall_end + self.clock_offset, media_end)
                    try:
                        item = self.audio_q.get_nowait()
                    except queue.Empty:
                        item = False
                    if item is None:
                        stop = True
                        item = False
                if stop:
                    self.word_q.put(self.asr.finish())
                    self.word_q.put(None)
                    return
                if self.asr.ready():
                    new = self.asr.process_iter()
                    if new:
                        self.word_q.put(new)
                    # tell the chunker how far the decoder has listened (audio-time phrase boundaries)
                    self.word_q.put(("T", self.asr.stream_time, bool(self.asr.tentative())))
                    hyp = " ".join(w.text for w in self.asr.tentative())
                    if hyp != self.last_hyp:
                        self.last_hyp = hyp
                        self.emit({"type": "hyp", "text": hyp})
                    self._maybe_stats()
                    self._maybe_downgrade()
        except Exception as e:  # pragma: no cover
            log.exception("ASR loop crashed")
            self.emit({"type": "error", "message": f"ASR error: {e}"})
            self.word_q.put(None)

    # Measured on the throttled laptop CPU (report 6.6): small keeps quality but can fall 10-20 s
    # behind; tiny keeps es/fr/de/it near live (about 5 s) at a WER cost; for Arabic every model below
    # small was unusable (WER 93-106%), so Arabic never downgrades.
    DOWNGRADE = {"large-v3": "medium", "medium": "small", "small": "base", "base": "tiny"}

    def _maybe_downgrade(self) -> None:
        if self.lang == "ar" or not settings.asr_auto_downgrade:
            return
        size = getattr(self.engine, "model_size", "")
        if not self.asr.committed:
            return
        # what the viewer feels: wall-clock time since the last committed word was spoken
        # (counts audio still waiting in the queue, unlike buffer-relative lag)
        spoken_wall = self.timeline.at(self.asr.committed[-1].end)[0]
        behind = time.time() - spoken_wall > 8.0
        self.behind_count = self.behind_count + 1 if behind else 0
        nxt = self.DOWNGRADE.get(size)
        if self.behind_count < 2 or not nxt:
            return
        try:
            engine = ASREngine.get(nxt)
        except Exception as e:  # smaller model not downloaded: stay
            log.info("no faster model to fall back to: %s", e)
            self.DOWNGRADE = {**self.DOWNGRADE, size: None}
            return
        log.warning("ASR falling behind with %s; switching to %s", size, nxt)
        self.engine = engine
        self.asr.engine = engine
        self.behind_count = 0
        self.emit({"type": "notice", "message": f"Recognition was falling behind on this computer, so Touchline "
                                                f"switched from Whisper {size} to the faster {nxt} model. "
                                                f"Subtitles will be closer to live but less accurate."})

    def _maybe_stats(self) -> None:
        now = time.time()
        if now - self.last_stats < 1.0:
            return
        self.last_stats = now
        chunk = self.asr.min_chunk
        self.emit({"type": "stats", "asr_iter": round(self.asr.last_iter_s, 3),
                   "rtf": round(self.asr.last_iter_s / chunk, 2), "buffer": round(self.asr.buffer_s, 1),
                   "backlog": self.audio_q.qsize(), "lat": self.lat.summary(), "cues": self.cues_out,
                   "model": self.engine.model_size})

    # ---- MT thread (fast path) ------------------------------------------------------
    def _mt_loop(self) -> None:
        try:
            while True:
                try:
                    batch = self.word_q.get(timeout=0.1)
                except queue.Empty:
                    batch = []
                if batch is None:
                    for ch in self.chunker.flush():
                        self._process(ch)
                    self.slow_q.put(None)
                    self.emit({"type": "stopped", "lat": self.lat.summary()})
                    return
                if batch == "FLUSH":
                    for ch in self.chunker.flush():
                        self._process(ch)
                    continue
                ready = []
                if isinstance(batch, tuple):
                    _, audio_t, tentative = batch
                    ready += self.chunker.poll(audio_t, tentative)
                else:
                    for w in batch:
                        ready += self.chunker.add(w)
                    ready += self.chunker.poll()
                for ch in ready:
                    self._process(ch)
        except Exception as e:  # pragma: no cover
            log.exception("MT loop crashed")
            self.emit({"type": "error", "message": f"Translation error: {e}"})

    def _process(self, words: list[Word]) -> None:
        if not words:
            return
        t_flush = time.time()
        spoken = [self.timeline.at(w.end) for w in words]
        spoken_walls = [s[0] for s in spoken]
        media_start = self.timeline.at(words[0].start)[1]
        media_end = spoken[-1][1]
        res = self.processor.process([w.text for w in words])
        asr_d = [w.t_commit - sw for w, sw in zip(words, spoken_walls)]
        commit_mean = sum(w.t_commit for w in words) / len(words)
        lat = {
            "spoken_mean": sum(spoken_walls) / len(words), "spoken_last": spoken_walls[-1],
            "asr": round(sum(asr_d) / len(asr_d), 3), "wait": round(t_flush - commit_mean, 3),
            "correct": round(res.t_corrected - t_flush, 4), "mt": round(res.t_translated - res.t_corrected, 4),
            "fallback": res.fallback,
        }
        self.lat.add(asr=lat["asr"], wait=lat["wait"], correct=lat["correct"], mt=lat["mt"])
        cues = layout(res.en, settings.line_max_chars) or [[res.en]]
        seg_id = self.store.add_segment(self.mid, round(media_start, 2), round(media_end, 2), res.src_raw,
                                        res.src, res.en, res.pieces, cues, lat)
        emitted = time.time()
        for k, lines in enumerate(cues):
            cue_id = seg_id * 10 + k
            self.pending[cue_id] = {"emitted": emitted, "spoken_mean": lat["spoken_mean"],
                                    "spoken_last": lat["spoken_last"], "seg_id": seg_id if k == 0 else None}
            self.emit({"type": "cue", "id": cue_id, "seg": seg_id, "part": k, "lines": lines,
                       "en": res.en, "src": res.src, "src_raw": res.src_raw,
                       "pieces": res.pieces if k == 0 else None, "t_start": round(media_start, 2),
                       "t_end": round(media_end, 2), "lat": {k2: v for k2, v in lat.items()
                                                              if not k2.startswith("spoken")},
                       "server_t": emitted})
        self.cues_out += len(cues)
        self.slow_q.put(seg_id)

    # ---- slow path ------------------------------------------------------------------
    def _on_event(self, ev: dict) -> None:
        self.emit({"type": "event", "event": {k: v for k, v in ev.items()}})

    def _slow_loop(self) -> None:
        from ..rag.retriever import Embedder

        try:
            emb = Embedder.get()
        except Exception as e:  # embeddings optional (keyword search still works)
            log.warning("embeddings unavailable: %s", e)
            emb = None
        while True:
            sid = self.slow_q.get()
            if sid is None:
                self.events.maybe_llm_pass(force=True)
                return
            try:
                seg = self.store.segment(sid)
                if not seg:
                    continue
                if emb is not None:
                    self.store.set_embedding(sid, emb.embed([seg["en"]])[0])
                self.events.on_segment(seg)
                self.events.maybe_llm_pass()
            except Exception:  # pragma: no cover
                log.exception("slow path failed for segment %s", sid)
