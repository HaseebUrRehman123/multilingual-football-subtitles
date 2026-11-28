"""Local streaming speech recognition.

faster-whisper (CTranslate2, int8 on CPU) is a batch model, so streaming is
built on top of it with the LocalAgreement-2 policy (Machacek et al., 2023,
"Turning Whisper into Real-Time Transcription System"):

* audio accumulates in a rolling buffer that is re-decoded every ~1 s;
* a word is *committed* only when two consecutive hypotheses agree on it, so a
  committed word is never revised -> the subtitles downstream never flicker;
* the buffer is trimmed at the end of a completed segment that lies before the
  last committed word, keeping decode cost bounded;
* committed text that has scrolled out of the buffer is fed back as the
  decoding prompt, and the match lineup is passed as `hotwords` (biasing).

Extra: a *pause commit* - when the decoder sees >= `pause_commit_s` of trailing
non-speech after the last word, the tentative tail is committed immediately
instead of waiting for a second agreeing pass. This cuts latency at the end of
every phrase, which is when subtitles matter most.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

import numpy as np

from ..config import MODELS_DIR, settings
from ..textnorm import norm_token

log = logging.getLogger("touchline.asr")
SR = 16000

# Phrases Whisper hallucinates on music / crowd noise / silence.
HALLUCINATIONS = {
    "subtitles by the amara.org community", "thank you for watching", "thanks for watching",
    "sous-titres réalisés para la communauté d'amara.org", "sous-titrage st' 501",
    "untertitel im auftrag des zdf", "untertitel der amara.org-community",
    "sottotitoli creati dalla comunità amara.org", "subtítulos realizados por la comunidad de amara.org",
    "اشتركوا في القناة", "ترجمة نانسي قنقر", "شكرا للمشاهدة",
}


@dataclass
class Word:
    start: float  # seconds, stream time (absolute)
    end: float
    text: str
    prob: float = 1.0
    t_commit: float = 0.0  # server wall clock (time.time()) when committed

    def key(self) -> str:
        return norm_token(self.text, "xx")


def collapse_repeats(words: list["Word"], keep: int = 3) -> list["Word"]:
    """Safety net for decoder loops: at most `keep` identical words in a row
    ("Tor! Tor! Tor!" survives, "Kein, Kein, Kein, Kein, ..." does not)."""
    out: list[Word] = []
    run = 0
    for w in words:
        if out and w.key() == out[-1].key():
            run += 1
            if run >= keep:
                continue
        else:
            run = 0
        out.append(w)
    return out


class ASREngine:
    """Process-wide faster-whisper model (loading takes seconds; share it)."""

    _instances: dict[str, "ASREngine"] = {}
    _guard = threading.Lock()

    def __init__(self, model_size: str):
        from faster_whisper import WhisperModel

        t0 = time.perf_counter()
        self.model_size = model_size
        import os

        # The app never downloads silently: models come from scripts/setup_models.py
        # (set TL_ALLOW_DOWNLOAD=1 to let the app fetch a missing model itself).
        self.model = WhisperModel(
            model_size,
            device="cpu",
            compute_type=settings.asr_compute_type,
            cpu_threads=settings.asr_threads,
            download_root=str(MODELS_DIR / "asr"),
            local_files_only=os.environ.get("TL_ALLOW_DOWNLOAD") != "1",
        )
        self.lock = threading.Lock()
        log.info("ASR model %s loaded in %.1fs", model_size, time.perf_counter() - t0)

    @classmethod
    def get(cls, model_size: str | None = None, lang: str | None = None, match: dict | None = None) -> "ASREngine":
        import os

        if os.environ.get("TL_FAKE_ASR"):  # integration-test double, see asr/fake.py
            from .fake import ScriptedEngine, pick_script
            return ScriptedEngine(pick_script(os.environ["TL_FAKE_ASR"], lang, match))  # type: ignore[return-value]
        model_size = model_size or settings.asr_model
        with cls._guard:
            if model_size not in cls._instances:
                cls._instances[model_size] = cls(model_size)
            return cls._instances[model_size]

    def transcribe(self, audio: np.ndarray, lang: str, prompt: str = "", hotwords: str = "",
                   vad: bool = True, task: str = "transcribe", beam_size: int = 1, offset: float = 0.0,
                   fallback: bool = True, max_new_tokens: int | None = None):
        """Returns (words, segment_end_times), times relative to the start of `audio`."""
        with self.lock:
            segments, _info = self.model.transcribe(
                audio,
                language=lang,
                task=task,
                beam_size=beam_size,
                best_of=1,
                # greedy first; a window whose text compresses suspiciously well (a repetition loop,
                # e.g. "Kein, Kein, Kein, ..." after the hotword "Kane") is re-decoded at T=0.4
                temperature=(0.0, 0.4) if fallback else 0.0,
                compression_ratio_threshold=2.4,
                # a loop on crowd noise otherwise runs to 448 tokens (5-9 s per update on this CPU)
                max_new_tokens=max_new_tokens,
                # crowd noise lowers the decoder's confidence; with these two checks on, Whisper
                # skipped whole 30 s windows of clear speech as "silence". Silero VAD already
                # removes real silence, so they are off.
                log_prob_threshold=None,
                no_speech_threshold=None,
                word_timestamps=True,
                condition_on_previous_text=False,
                initial_prompt=prompt or None,
                hotwords=hotwords or None,
                vad_filter=vad,
                vad_parameters={"min_silence_duration_ms": 500, "speech_pad_ms": 200},
            )
            words: list[Word] = []
            ends: list[float] = []
            for seg in segments:
                if seg.text.strip().lower().strip(" .!") in HALLUCINATIONS:
                    continue
                if seg.compression_ratio > 3.0:
                    continue  # still looping after the fallback: drop rather than subtitle it
                ends.append(seg.end)
                for w in seg.words or []:
                    txt = w.word.strip()
                    if txt:
                        words.append(Word(w.start, w.end, txt, w.probability))
        return collapse_repeats(words), ends


class HypothesisBuffer:
    """LocalAgreement-2 bookkeeping (commit the longest agreeing prefix)."""

    def __init__(self) -> None:
        self.committed_in_buffer: list[Word] = []
        self.buffer: list[Word] = []
        self.new: list[Word] = []
        self.last_committed_time = 0.0

    def insert(self, new: list[Word], offset: float) -> None:
        new = [Word(w.start + offset, w.end + offset, w.text, w.prob) for w in new]
        self.new = [w for w in new if w.start > self.last_committed_time - 0.1]
        if self.new and abs(self.new[0].start - self.last_committed_time) < 1.0 and self.committed_in_buffer:
            # drop an n-gram (n<=5) at the head that repeats the committed tail
            cn, nn = len(self.committed_in_buffer), len(self.new)
            for i in range(1, min(cn, nn, 5) + 1):
                tail = [w.key() for w in self.committed_in_buffer[-i:]]
                head = [w.key() for w in self.new[:i]]
                if tail == head:
                    del self.new[:i]
                    break

    def flush(self) -> list[Word]:
        commit: list[Word] = []
        while self.new and self.buffer and self.new[0].key() == self.buffer[0].key():
            w = self.new.pop(0)
            self.buffer.pop(0)
            commit.append(w)
            self.last_committed_time = w.end
        self.buffer = self.new
        self.new = []
        self.committed_in_buffer.extend(commit)
        return commit

    def commit_tentative(self) -> list[Word]:
        commit, self.buffer = self.buffer, []
        if commit:
            self.last_committed_time = commit[-1].end
            self.committed_in_buffer.extend(commit)
        return commit

    def pop_committed(self, t: float) -> None:
        while self.committed_in_buffer and self.committed_in_buffer[0].end <= t:
            self.committed_in_buffer.pop(0)


class StreamingASR:
    """Feed 16 kHz float32 audio; call `process_iter()` to get newly committed words."""

    def __init__(self, engine: ASREngine, lang: str, hotwords: str = "",
                 min_chunk_s: float | None = None, trim_s: float | None = None,
                 pause_commit_s: float = 1.0, max_lag_s: float | None = None):
        self.engine = engine
        self.lang = lang
        self.hotwords = hotwords
        self.min_chunk = min_chunk_s or settings.asr_min_chunk_s
        self.trim_s = trim_s or settings.asr_buffer_trim_s
        self.pause_commit_s = pause_commit_s
        self.max_lag_s = settings.asr_max_lag_s if max_lag_s is None else max_lag_s
        self.lag_commits = 0
        self.audio = np.zeros(0, dtype=np.float32)
        self.offset = 0.0  # stream time of audio[0]
        self.total_samples = 0
        self.processed_samples = 0
        self.hyp = HypothesisBuffer()
        self.committed: list[Word] = []
        self.last_iter_s = 0.0
        self.iters = 0

    # -- audio -------------------------------------------------------------
    def insert_audio(self, chunk: np.ndarray) -> None:
        self.audio = np.concatenate([self.audio, chunk.astype(np.float32, copy=False)])
        self.total_samples += len(chunk)

    def ready(self) -> bool:
        return self.total_samples - self.processed_samples >= self.min_chunk * SR

    @property
    def buffer_s(self) -> float:
        return len(self.audio) / SR

    @property
    def stream_time(self) -> float:
        return self.total_samples / SR

    def tentative(self) -> list[Word]:
        return list(self.hyp.buffer)

    # -- decoding ----------------------------------------------------------
    def _prompt(self) -> str:
        # committed words that already left the audio buffer
        outside = [w.text for w in self.committed if w.end <= self.offset]
        return " ".join(outside)[-200:]

    def process_iter(self) -> list[Word]:
        t0 = time.perf_counter()
        self.processed_samples = self.total_samples
        # live path: greedy only and a hard token cap - a looping decode is cut short and filtered
        # instead of re-decoded (latency matters more here than rescuing a noisy window)
        words, seg_ends = self.engine.transcribe(self.audio, self.lang, self._prompt(), self.hotwords,
                                                 offset=self.offset, fallback=False, max_new_tokens=128)
        self.hyp.insert(words, self.offset)
        new = self.hyp.flush()
        # pause commit: trailing silence -> tentative tail is final
        if self.hyp.buffer and words:
            trailing = self.buffer_s - words[-1].end
            if trailing >= self.pause_commit_s:
                new.extend(self.hyp.commit_tentative())
        # bounded lag: when decoding is slower than real time, waiting for a second agreeing pass
        # makes the subtitles drift further and further behind (24-41 s on a throttled CPU).
        # Past `max_lag_s`, words heard once are committed and the buffer jumps forward.
        self.last_iter_s = time.perf_counter() - t0
        last_end = self.committed[-1].end if self.committed else self.offset
        if new:
            last_end = new[-1].end
        lag = self.stream_time - last_end
        if self.max_lag_s and lag > self.max_lag_s and self.hyp.buffer:
            new.extend(self.hyp.commit_tentative())
            self.lag_commits += 1
        now = time.time()
        for w in new:
            w.t_commit = now
        self.committed.extend(new)
        self._trim(seg_ends, had_speech=bool(words))
        if self.max_lag_s and self.buffer_s > self.max_lag_s + 2.0 and self.committed:
            # keep the decode window short so the next pass is fast enough to catch up
            self._chunk_at(max(self.committed[-1].end, self.offset + self.buffer_s - self.max_lag_s))
        self.iters += 1
        return new

    def _trim(self, seg_ends: list[float], had_speech: bool) -> None:
        if not had_speech and self.buffer_s > 4.0:
            self._chunk_at(self.offset + self.buffer_s - 1.0)  # silence / noise only
            return
        if self.buffer_s <= self.trim_s or not self.committed:
            return
        last = self.committed[-1].end
        cands = [self.offset + e for e in seg_ends[:-1] if self.offset + e <= last]
        if cands:
            self._chunk_at(cands[-1])
        elif self.buffer_s > 2 * self.trim_s:
            self._chunk_at(last)  # hard cap: never let decode cost run away

    def _chunk_at(self, t: float) -> None:
        if t <= self.offset:
            return
        self.hyp.pop_committed(t)
        cut = int((t - self.offset) * SR)
        self.audio = self.audio[cut:]
        self.offset = t

    def finish(self) -> list[Word]:
        """Flush at end of stream: whatever is tentative becomes final."""
        if self.total_samples > self.processed_samples:
            self.process_iter()
        tail = self.hyp.commit_tentative()
        now = time.time()
        for w in tail:
            w.t_commit = now
        self.committed.extend(tail)
        return tail
