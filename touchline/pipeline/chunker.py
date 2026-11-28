"""Groups committed ASR words into translation units.

Shorter units -> lower delay but less context for MT; longer units -> better
translations but subtitles lag. Boundaries are decided in *audio time*, not
wall-clock time: the ASR updates only every ~1-2 s on a laptop CPU, so a
wall-clock idle timer would cut phrases between two updates ("Of the").

A unit is closed when any of these fire:
  * sentence-final punctuation;
  * clause punctuation once the unit has >= `min_clause_words` words;
  * a speech gap >= `gap_s` between consecutive words;
  * a real pause: the decoder has heard >= `pause_s` past the last word and
    holds no tentative words (the speaker stopped);
  * the unit spans >= `max_span_s` of audio (latency cap) or `max_words` words;
  * safety net: no new words for `stall_s` of wall-clock time.
"""
from __future__ import annotations

import time

from ..asr.streaming import Word
from ..langs import CLAUSE_END, SENT_END


class Chunker:
    def __init__(self, max_words: int = 14, max_span_s: float = 5.0, pause_s: float = 0.6,
                 gap_s: float = 0.8, min_clause_words: int = 5, min_words: int = 4, stall_s: float = 3.0):
        self.max_words = max_words
        self.max_span_s = max_span_s
        self.pause_s = pause_s
        self.gap_s = gap_s
        self.min_clause_words = min_clause_words
        self.min_words = min_words
        self.stall_s = stall_s
        self.words: list[Word] = []
        self.t_last = 0.0

    def add(self, w: Word, now: float | None = None) -> list[list[Word]]:
        now = now if now is not None else time.perf_counter()
        ready: list[list[Word]] = []
        if self.words and w.start - self.words[-1].end >= self.gap_s:
            ready.append(self._take())
        self.words.append(w)
        self.t_last = now
        last = w.text[-1:] if w.text else ""
        if (last in SENT_END
                or (last in CLAUSE_END and len(self.words) >= self.min_clause_words)
                or len(self.words) >= self.max_words):
            ready.append(self._take())
        return ready

    def poll(self, audio_t: float | None = None, tentative: bool = True,
             now: float | None = None) -> list[list[Word]]:
        """audio_t: stream time the decoder has processed; tentative: words pending agreement."""
        now = now if now is not None else time.perf_counter()
        if not self.words:
            return []
        if audio_t is not None:
            if not tentative and audio_t - self.words[-1].end >= self.pause_s:
                return [self._take()]
            if self.words[-1].end - self.words[0].start >= self.max_span_s and len(self.words) >= self.min_words:
                return [self._take_at_clause()]
        if now - self.t_last >= self.stall_s:
            return [self._take()]
        return []

    def flush(self) -> list[list[Word]]:
        return [self._take()] if self.words else []

    def _take_at_clause(self) -> list[Word]:
        """Latency cap hit mid-sentence: cut after the last comma if there is one,
        keep the rest for the next unit."""
        for i in range(len(self.words) - 1, self.min_words - 2, -1):
            if self.words[i].text[-1:] in CLAUSE_END and i + 1 < len(self.words):
                out, self.words = self.words[:i + 1], self.words[i + 1:]
                return out
        return self._take()

    def _take(self) -> list[Word]:
        out, self.words = self.words, []
        return out
