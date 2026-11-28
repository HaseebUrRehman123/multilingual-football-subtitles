# Touchline: live English subtitles for football commentary

[![tests](https://github.com/HaseebUrRehman123/multilingual-football-subtitles/actions/workflows/tests.yml/badge.svg)](https://github.com/HaseebUrRehman123/multilingual-football-subtitles/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Touchline listens to football commentary in **Arabic, Spanish, French, German or Italian** and shows
**stable English subtitles** with a delay of a few seconds. It fixes player names and slang from the
match lineup *before* translating, saves every subtitle, and answers questions such as "who scored first?"
from what has been said so far. Speech recognition and translation run on your own computer. A question model
(Gemini, or a local model through Ollama) is used only for questions and setup, never for subtitles.

```
browser (file / tab / mic) ──16 kHz PCM──▶ Whisper (local, LocalAgreement) ─▶ names + glossary ─▶ OPUS-MT (local) ─▶ 2-line subtitles
                                                                         └──▶ transcript store ─▶ events + search ─▶ Gemini / Ollama Q&A (slow path)
```

![Live subtitles, score and timeline](report/figures/03_live_subtitles_timeline.png)

## Results

Held-out matches (written after the glossary was frozen, never used for tuning), Whisper `small` on CPU, audio
rendered with neural TTS over synthetic crowd noise:

| Language | WER: plain → with lineup hints | Names right in the English subtitle: raw ASR → Touchline | Translation (chrF++): Touchline vs Whisper translate |
|---|---|---|---|
| Arabic (MSA + Gulf) | 50.6% → **30.1%** | 22% → **100%** | **54.4** vs 19.3 |
| German | 28.9% → **18.4%** | 47% → **89%** | **47.1** vs 36.3 |
| Spanish | 14.6% → **13.2%** | 68% → **79%** | **42.9** vs 38.0 |
| French | 43.4% → **24.2%** | 28% → **94%** | **48.2** vs 28.2 |
| Italian | 27.0% → **15.3%** | 37% → **95%** | **44.5** vs 34.1 |

- **Correcting names before translation beats end-to-end speech translation** in all 10 test clips (+4.9 to +35.1 chrF++).
- **No wrong corrections:** 0 false name fixes in 215 mentions.
- **Stable subtitles:** every cue fits in two lines of at most 42 characters, in all five languages.
- **Grounded Q&A:** it says "not mentioned yet" in 100% of the cases where it should, and never answered an
  unanswerable question.

Limits, measured and discussed in the report:
- **Delay:** on a thermally throttled 4-core laptop, Whisper `small` runs 10–25 s behind live. Automatic fallback to
  a smaller model brings Spanish, French, German and Italian to 2–7 s.
- **Arabic:** dialects remain the hardest case; Gulf Arabic is at 37.5% WER even with lineup hints.

Full method, ablations, failure analysis and design trade-offs: [report/REPORT.md](report/REPORT.md).

## Quick start (Windows)

```bat
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python scripts\setup_models.py      :: one-time download, about 1.2 GB (needs internet)
copy .env.example .env                              :: then paste your GEMINI_API_KEY (optional)
run.bat                                             :: open http://127.0.0.1:8000
```

You can also paste the Gemini key in the app: click the status pill at the top right.
**No key, no internet, or quota used up?** If [Ollama](https://ollama.com) is running with `qwen3.5:4b` pulled
(`ollama pull qwen3.5:4b`, about 3.3 GB), questions are answered by that local model instead. On a laptop CPU an
answer takes about half a minute. `TL_LLM=ollama` uses only the local model; `TL_LLM=gemini` uses only Gemini.
With neither available, answers come from the offline rule-based answerer.

## Using it

0. **No audio at hand?** On the home page, *Try a demo match* (one per language) builds a match from scripted
   commentary through the real correction, glossary, translation and storage code. You can replay its subtitles,
   browse the timeline and transcript, and ask questions.
1. **Set up a match:** pick the commentary language, then enter both teams. You can type players, paste a
   lineup ("10 Kylian Mbappé FW [KM10]"), upload a CSV, JSON or TXT file, or start from a built-in squad shortcut
   and edit it. Starters appear on a tactics board. Nicknames and the referee help recognition. You can also add
   *words this commentator uses* (`term = English`), which are recognised and protected for that match only.
2. **Choose a source:**
   - **Recording:** open a video or audio file. It plays inside Touchline and subtitles stay in sync. Rewinding replays the stored subtitles.
   - **Browser tab:** share the tab that plays the stream, and tick *Share tab audio*.
   - **Microphone:** listen to a TV or radio in the room.
3. **Watch:** two-line roll-up subtitles. *Pop out subtitles* floats them over any other window (Chrome/Edge 116+).
4. **Ask:** "Who scored first?", "What did the commentator say about the red card?" Answers cite timestamps.
   If something hasn't been said yet, the answer says so.
5. **Timeline, Transcript, Delay:** detected key moments, the full transcript with name fixes highlighted,
   and live per-stage delay measurements.

## Project layout

| Path | What |
|---|---|
| `touchline/asr/streaming.py` | faster-whisper + LocalAgreement-2 streaming, buffer trimming, pause commit |
| `touchline/glossary/` | lineup lexicon, Arabic transliteration, phonetic name matcher, slang glossaries (`data/slang_<lang>*.yaml`, about 95 to 105 entries per language, including Egyptian, Gulf and Levantine Arabic) |
| `touchline/mt/` | OPUS-MT on CTranslate2, name/term protection (placeholders, fallbacks) |
| `touchline/pipeline/` | chunker (audio-time phrase boundaries), subtitle layout, live session threads |
| `touchline/store/db.py` | SQLite transcript store (FTS5 + embeddings), events, Q&A log |
| `touchline/rag/` | hybrid retrieval, event timeline, grounded Q&A with abstention, Gemini and Ollama REST clients behind one router |
| `touchline/setup/` | lineup parsing (text/CSV/JSON), built-in squads |
| `touchline/server.py` | Starlette REST + WebSocket server |
| `web/` | the UI (vanilla JS, no build step) |
| `eval/` | evaluation harness, scripted test matches, TTS renderer |
| `tests/` | unit tests (`python -m pytest -q`) |
| `report/REPORT.md` | project report |

## Evaluation

```bat
.venv\Scripts\python -m eval.run --text --rag --pipeline   :: names, glossary, MT, Q&A, live pipeline in all 5 languages (no speech model)
.venv\Scripts\python eval\make_tts.py             :: render the scripted matches to audio (internet, once)
.venv\Scripts\python -m eval.run --audio --no-stream   :: WER, hotword biasing, names on real ASR, Whisper-translate baseline
.venv\Scripts\python scripts\latency_sweep.py          :: real-time delay per Whisper size (streams clips at 1x)
.venv\Scripts\python -m eval.run --rag --llm ollama    :: Q&A with the local Ollama model (kept next to the Gemini results)
```

There are 10 scripted matches, two per language. The *dev* set was used while building the glossary. The *held-out test*
set was written afterwards and is never used for tuning; it gives the headline numbers. Results are written to `eval/results/summary.json` and `eval/results/tables.md`, and are shown on the Evaluation page.
To evaluate your own clips (only clips you have the right to use), add `eval/data/audio/<name>.wav` (16 kHz mono)
and `<name>.timing.json`, next to a script `eval/data/scripts/<name>.json` with the reference transcript.

## Platform notes

* CPU only (no CUDA). Whisper `small` int8 is the default. `scripts\setup_models.py` also fetches `base`; `tiny` can
  be added with `python scripts\setup_models.py --asr tiny`. When a Spanish, French, German or Italian session
  falls more than 8 s behind, Touchline switches to the next smaller model by itself and says so
  (`TL_ASR_AUTO_DOWNGRADE=0` turns this off). Arabic stays on `small`, because smaller models were unusable for
  Arabic in our tests. `TL_ASR_MAX_LAG` (default 4 s) bounds how far subtitles may drift behind before words are
  committed after a single pass.
* Windows Application Control blocks some unsigned binaries (PyTorch, pydantic-core, lxml, mmh3). The project
  avoids all of them: there is no PyTorch at runtime, it uses Starlette instead of FastAPI and the Gemini REST API
  instead of its SDK, and the MT models come pre-converted to CTranslate2.
* `TL_FAKE_ASR=<script.json or eval\data\scripts>` swaps Whisper for a scripted test double. This is for integration tests and UI
  demos only, and the UI shows "scripted test double".
* Gemini: the default model is `gemini-3.5-flash`. If a model is withdrawn or overloaded, the client falls back to
  other Flash models and, as a last resort, asks the API which models exist. Free-tier keys have a daily quota.
  When it runs out, Touchline switches to the local Ollama model if one is running (and retries Gemini after
  5 minutes); otherwise answers come from the offline rule-based answerer, and the app says so under each answer.
* Ollama: with a local model, the background event check that re-reads the whole transcript is off by default,
  because on this CPU it takes minutes and slows Whisper down (`TL_LOCAL_LLM_EVENTS=1` turns it on).
* Touchline never downloads a model by itself. Use `scripts\setup_models.py`, or set `TL_ALLOW_DOWNLOAD=1` to let a
  live session fetch a missing Whisper model.

## Author

**Haseeb Ur Rehman**

## License

The code is released under the [MIT License](LICENSE). The models it downloads are not part of this repository and
keep their own licences:
- Whisper weights, run through faster-whisper: MIT.
- OPUS-MT translation models by Helsinki-NLP (University of Helsinki): CC BY 4.0, which requires attribution.
- bge-small-en-v1.5 embeddings by BAAI: MIT.
- The optional local question model through Ollama: see that model's own licence.
