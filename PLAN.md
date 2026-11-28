# Touchline: build plan and status

Course Project 3: speech recognition and live English subtitles for football commentary in ar, es, fr, de and it.

## Requirement check

| Requirement (brief) | Where | Status |
|---|---|---|
| Streaming ASR + MT, 5 languages, local ASR | `asr/streaming.py`, `mt/`, `pipeline/session.py` | Built and measured with Whisper on audio in all 5 languages (report 6.5–6.6). Bounded lag and automatic model fallback added after real-time measurements. |
| Stable subtitles, ≤ 2 lines, no flicker | LocalAgreement commits, `pipeline/segmenter.py`, `web/js/subtitles.js` | Built and tested. Every cue in every language fits in 2 lines; the optional original-language line counts toward the 2. |
| Delay spoken word → subtitle, per stage | `session.py` stamps, browser paint acks, Delay tab | Built. Measured end to end with the scripted recogniser. |
| Glossary + slang + lineup, before translation | `glossary/` (494 entries, 1,075 forms), corrector, placeholders | Built and evaluated, with a held-out set. |
| Setup: type, paste or upload; built-in list optional; own names always possible | `setup/parse.py`, setup wizard | Built. Also has match-specific words and a review step. |
| Recorded file + live source | file, browser tab, microphone | Built. File mode tested end to end. |
| Transcript store with timestamps; Q&A from transcript + setup; abstains | `store/db.py`, `rag/` | Built. Gemini mode evaluated (dev); local Ollama fallback (qwen3.5 4B) evaluated on dev and held-out; offline rule-based answerer last. |
| Evaluation: WER per language, MT score, delay per stage, name accuracy before/after, failures | `eval/run.py`, `scripts/latency_sweep.py`, report §6–7 | Done. Only the held-out Gemini Q&A run is pending (API quota). |
| ASR local, LLM out of the fast path | architecture | Done. |
| Report with Critical Analysis | `report/REPORT.md` | Done. |

## Remaining steps

1. When the Gemini quota resets: `python -m eval.run --rag --split test --llm gemini`, then copy the held-out Gemini
   row into `report/REPORT.md` §6.3. (The local-model rows are done; `--llm ollama` keeps them separate.)
2. Optional: on a machine at full speed (or with a GPU), `python -m eval.run --audio --stream-only` for per-clip
   real-time delay with Whisper `small`.
3. Optional: add real clips you have the rights to (`eval/data/audio/`).
