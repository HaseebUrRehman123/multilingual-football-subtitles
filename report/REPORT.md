# Touchline: real-time English subtitles for foreign-language football commentary

**Haseeb Ur Rehman**

**Course final project, Project 3 (Speech Recognition + Subtitles)**

> **Status of the numbers in this report.** Everything was measured on the development laptop (4-core CPU, no GPU).
> Without the speech-recognition model:
> - name correction and glossary
> - translation quality
> - stage timings of the text path
> - question answering, offline and with Gemini (dev set), and with a local LLM through Ollama (dev and held-out)
> - the end-to-end live pipeline in all five languages, with a scripted stand-in for the recogniser
>
> All of these are reported on a **held-out test set** that was written after the glossary was frozen and never
> used for tuning, next to the development set used while building it (§5.1).
>
> Also measured, with real speech recognition (Whisper on audio rendered from the scripts): word error rate per
> language and per Arabic dialect, the effect of lineup hotwords, name accuracy on real recognition output, the
> Whisper speech-translation baseline, and real-time delay on this laptop (§6.5–6.6).
>
> **Not measured:** Gemini question answering on the held-out set. The API key's free-tier quota ran out before
> that run (§6.3). The held-out questions were answered by the local model (qwen3.5 4B through Ollama) and the
> rule-based answerer instead; those results are reported as such and do not stand in for a Gemini number. No
> value in this report has been estimated or invented.

---

## 1. What we built

Touchline is a local web app for a fan who watches a match with commentary in **Arabic, Spanish, French, German
or Italian** and wants to follow it in English. The fan:

1. **Sets up the match.** They choose the commentary language and enter both teams by typing, pasting a lineup,
   uploading a CSV/JSON/TXT file, or starting from a built-in squad and editing it. Starters appear on a tactics board.
2. **Plays the match** from a **recorded file** (played inside the app, subtitles in sync, rewinding replays stored
   subtitles), a **live browser tab** (screen-share with tab audio) or a **microphone**.
3. **Reads stable, two-line English subtitles.** They can also float them over any window with Picture-in-Picture.
4. **Asks questions** at any time, for example "Who scored first?" or "What did the commentator say about the red card?".
   Answers come only from the commentary heard so far and the setup, cite timestamps, and say *not mentioned yet*
   instead of guessing.
5. **Inspects** a timeline of key moments, the full transcript with every name correction highlighted, and a live
   per-stage delay panel. The scorebug shows the score, counted from the goals detected in the commentary.

Two more features help a fan, or an examiner, get started:
- **Match-specific words.** In setup, the fan can add local nicknames or slang as `term = English` (e.g. *la Pulga =
  the Flea*). They are recognised and protected through translation for that match only.
- **Demo matches.** One click per language builds a match from scripted commentary through the real correction,
  glossary, translation, storage and event code. No audio is needed: its subtitles can be replayed in real time, and
  the timeline, transcript and Q&A work as in a real match.

| Home: one live example per language, next to what plain MT produces | Setup: tactics board and lineup editor |
|---|---|
| ![home](figures/01_home.png) | ![setup](figures/02_setup_lineups.png) |

| Setup: review before kick-off | Live: subtitles, score and timeline (Spanish demo) |
|---|---|
| ![review](figures/02_setup_review.png) | ![live](figures/03_live_subtitles_timeline.png) |

| Asking about the match | Arabic transcript: name fixes and glossary terms highlighted |
|---|---|
| ![ask](figures/04_live_ask.png) | ![ar](figures/08_arabic_transcript.png) |

The live screenshots were taken with demo matches or the **scripted ASR test double** (§5.4), because the Whisper
model was not yet downloaded. Everything except the recogniser is the production code path.

---

## 2. Architecture

```
                         FAST PATH: subtitles (local only, no LLM, no network)
 Browser                                                                                Browser
 file / tab / mic ──16 kHz PCM──▶ faster-whisper ──committed──▶ names + ──▶ phrase ──▶ OPUS-MT ──▶ 2-line ──▶ paint
 (AudioWorklet)   +timestamps     (int8, CPU)        words     glossary    grouping   (CT2 int8)   layout     + ack
                                  LocalAgreement-2              fix         (audio-                  │
                                  hotwords = lineup                         time)                    ▼
                         ───────────────────────────────────────────────────────────── transcript store (SQLite)
                         SLOW PATH: may be slow, never blocks the fast path                          │
                          embeddings (bge-small ONNX) · event rules · batched Gemini event check ◀──┘
                          Q&A: hybrid retrieval (BM25 + dense + entity boost) + events + lineup ─▶ Gemini ─▶ cited answer / abstain
                                                       (no key / quota / offline: local Ollama model ─┘, then rule-based answerer)
                          SETUP TIME (once, before kickoff): Gemini lists commentator spellings of every name (cached)
```

* **Process model:** one Starlette server. Each live session runs three threads (ASR, MT, slow path) connected by
  queues. Model calls (CTranslate2, ONNX Runtime) release the GIL. The browser talks to the server over a WebSocket.
  Audio goes up as binary frames that carry media time and capture time. Subtitles, partial hypotheses, events and
  stats come down as JSON.
* **Rule compliance:**
  * Speech recognition is local (faster-whisper on CPU).
  * Translation is local (OPUS-MT). The assignment allows an API here, but local keeps the path deterministic and network-free.
  * The LLM (Gemini, or the local Ollama model) appears only in the slow path and at setup time. A slow or failed
    LLM call cannot delay a subtitle; it changes only what the Ask panel says.

---

## 3. Core modules

### 3.1 Live subtitle pipeline (Module 1)

**Audio capture.** An AudioWorklet mixes to mono, box-filter-decimates to 16 kHz and posts 100 ms Int16 frames.
Each frame carries two timestamps:
- the **media time**, so subtitles line up with the video;
- the **capture wall-clock time**, so we can measure delay from the spoken word.

**Streaming recognition.** Whisper is a batch model. We make it streaming with **LocalAgreement-2**
(Macháček et al., 2023):
- About every second, the growing audio buffer is re-decoded.
- A word is **committed only when two consecutive hypotheses agree on it.**
- Committed words are never revised, which gives **no flicker by construction** (unit-tested).
- Committed text that has left the buffer becomes the decoding prompt.
- The buffer is trimmed at the end of a completed segment, which bounds decode cost.

Two additions of ours:
- **Pause commit.** When the decoder sees at least 1 s of silence after the last word, the tentative tail is
  committed immediately instead of waiting for another agreeing pass. This cuts delay at the end of every phrase.
- **Hotwords.** The match lineup in the commentator's script is passed to Whisper as `hotwords` and biases
  decoding toward the right names. For Arabic, these are the Arabic spellings.

**Keeping up in real time.** Measurements on audio (§6.5–6.6) led to three more mechanisms:
- **Decoder settings.** Whisper's own no-speech skip is off, because Silero VAD handles silence; with it on, crowd
  noise made Whisper drop whole windows of clear speech. Each live update is capped at 128 tokens, and runs of
  more than three identical words are collapsed. Both stop the decoder looping on noise.
- **Bounded lag.** Once the recogniser is more than 4 s behind, words heard once are committed without waiting
  for a second agreeing pass, and the buffer jumps forward. Subtitles stay near live instead of drifting.
- **Automatic fallback.** If a Spanish, French, German or Italian session stays more than 8 s behind, it switches
  to the next smaller local model (`small` → `base` → `tiny`) and tells the viewer. Arabic never falls back,
  because the smaller models were unusable for it.

A Silero VAD filter (built into faster-whisper) and a hallucination blocklist ("Subtitles by the Amara.org
community", "اشتركوا في القناة", …) stop noise from turning into text.

**Phrase grouping.** Committed words are grouped into translation units. All boundaries are decided in **audio
time**:
- sentence punctuation;
- a comma after at least 5 words;
- a gap of 0.8 s or more between words;
- a *real* pause: the decoder has heard 0.6 s past the last word *and* holds no tentative words;
- a 5 s span cap or 14 words, cutting at the last comma.

A wall-clock timer is used only as a 3 s stall safety net. Our first version used a 0.7 s wall-clock idle timer.
It fired *between* ASR updates, which arrive every ~1.3 s on this CPU, and produced fragments such as "Of the"
(Figure 5). Moving to audio-time boundaries fixed that. This is a good example of a component interaction that only
shows up end to end.

**Translation.**
- **Model:** Helsinki-NLP OPUS-MT `{ar,es,fr,de,it}→en` Marian models, run with CTranslate2 and int8 quantisation
  at load time.
- **Sentence-level input:** text is split into sentences before translation. Marian is sentence-trained and
  silently dropped short exclamations ("¡Gol!") inside multi-sentence input.
- **Speed:** median MT time per phrase is **126 to 160 ms** on the laptop CPU (§6.2).

**Subtitle layout.**
- Each cue has **at most two lines of at most 42 characters**, with balanced breaks that prefer punctuation and
  avoid orphans (property-tested).
- The browser shows a **roll-up** display: committed text only ever scrolls up and is never rewritten.
- Lines are paced for reading (0.6 to 2.2 s per line by length) and speed up automatically when a backlog builds.

**Delay measurement.** Every phrase is stamped on the server's wall clock at each stage:
- spoken (word end, converted from the browser's capture clock)
- committed
- grouped
- corrected
- translated
- emitted

The browser acknowledges the frame in which each cue is **actually painted** (two `requestAnimationFrame`s after
insertion). An NTP-style ping keeps the clock offset. We store per-stage delays for every subtitle and show the
median and 95th percentile live in the Delay tab:

| Stage reported | Meaning |
|---|---|
| ASR | word spoken → word committed by LocalAgreement (includes the agreement wait) |
| Phrase grouping | committed → phrase closed |
| Names and glossary | correction time |
| Translation | MT time, including fallback re-translation |
| Delivery to screen | emitted → painted (WebSocket + reading-pace queue) |
| End to end | spoken word → painted, averaged over all words of the phrase |

### 3.2 Football glossary and name handling (Module 2)

Names and slang are handled **before** translation, at three points.

**(a) The lineup lexicon.** Every player, coach, team and the referee becomes an entity with surface variants:
- full name;
- the surname as said on air, with particles kept and suffixes dropped ("De Bruyne", "Vinícius" for "Vinícius Júnior");
- nicknames;
- the distinctive word of a club name ("Bayern", "Marseille"), with generic words such as *Real* or *City* excluded;
- **Arabic-script spellings**, from three sources:
  1. curated aliases;
  2. a rule-based Latin→Arabic transliterator (Haaland → هالاند);
  3. optionally, the spellings that Gemini lists *once at setup* (cached per name).

**(b) Recognition biasing.** The lineup is passed to Whisper as hotwords (§3.1).

**(c) Correction of committed text.**
- **Candidates:** every 1 to 3-word span is scored against every variant using character similarity (rapidfuzz)
  and a **phonetic key**. The key is our own light metaphone that folds c/k/q, s/z, b/v/w and i/y/j across the
  four Latin-script languages; for Arabic it is a consonant skeleton that folds the letter confusions typical of
  transliterated names (ز/س/ص, ت/ط, ق/ك, غ/ج).
- **Arabic proclitics:** وَ/فَ/بِ/لِ/كَ are split off, including on multi-word names ("لمحمد صلاح"), and ل + ال
  contracts correctly (للزمالك).
- **Safety guards** stop the corrector from breaking good text:
  - A frequent word (wordfreq Zipf ≥ 3.8) is never fuzzily turned into a name unless a context cue precedes it,
    such as "entra Rodrigo" → Rodrygo. So "con **diez**" (ten) stays and does not become *Díaz*, and German
    "**Kein**" stays and does not become *Kane*. That second case is a deliberate miss; see §7.
  - A multi-word match may not start or end on a function word, so "**del** Madrid" is not rewritten to "Real Madrid".
- **Output:** the matched variant's own correct spelling. Exact alias matches keep their form ("Juve" stays
  "Juve"); fuzzy ones are corrected ("Mbapé" → "Mbappé").

**Protecting names through MT.** Correcting the source is not enough, because the MT model mangles correct names
too. We compared three strategies (§6.2):

| Strategy | Behaviour |
|---|---|
| `none` | Plain MT. German "Bayern" → "**Bavaria**", Arabic "الزمالك" → "**your wife**", whole name phrases dropped. |
| `latin` | Inject the Latin spelling into the source. Still "Bavaria"; Italian "Barella" → "**Stretcher**" (*barella* = stretcher). |
| `placeholder` (default) | Replace the name by an opaque token (`XX3`) and restore it after MT. |

The token shape was chosen by a probe (`scripts/probe_placeholders.py`): `ZZ{n}` survived 30 of 30 cases across
all five models. Our first choice, `XX{n}`, survived 29 of 30. The Arabic model shortened it to `X3`, and once
turned `XX4` into the Roman numeral **XXIV**. Switching tokens raised chrF++ by up to 1.3 and removed every
fallback re-translation. The restorer still tolerates both shapes.

If a token is still lost, the phrase is re-translated with `latin`. As a last resort, the value is reinserted at the
same relative position, so a name or "goal" is never silently lost. A final pass snaps near-miss spellings in the
English to the canonical name and removes Romance-language articles before club names ("the Juve" → "Juve").

**Slang and terminology.** We built hand-made YAML glossaries: **93 to 105 entries per language, 494 entries and
1,075 surface forms in total**. Each language has a core file plus a phrases file (positions, set pieces, VAR,
shoot-outs, match phrases), and Arabic has a dialect file. They cover:
- **shared football vocabulary:** *escuadra/lucarne/Kreuzeck/incrocio/المقص* = top corner, *larguero/Latte/traversa* =
  crossbar, *Elfmeter/rigore/بلنتي* = penalty;
- **commentator slang:** *golazo, la clava, caviar, Bude, sassata*;
- **Arabic commentator dialects:** Egyptian *جول/جون* (goal), *كوبري* (nutmeg), *في التسعين* (top corner), *بيدي*
  (passes it); Gulf *قون/قول* (goal); Levantine *بينالتي* (penalty);
- **club nicknames:** *los blancos, la Vecchia Signora, die Schwarz-Gelben, les Phocéens, المارد الأحمر, الزعيم*.

Every entry also has an event category that feeds the timeline. The browsable glossary is in the app (Figure 6).
Two design details matter for quality:

* **Adaptive masking.** Each term is translated on its own by the real MT model once, and the result is cached. Terms
  the model already gets right are *left in the source*; only terms it gets wrong are protected. Masking everything
  had made Italian translation *worse* than plain MT: sentences that were mostly placeholders ("XX1 XX2 per un XX3
  su XX4") lost the context the model needs. Event terms (goal, cards, penalty) are always protected, because the
  timeline depends on them. This costs about 1 chrF point in three languages.
* Articles stay outside the matched span ("la **escuadra**"), so the MT model produces "in **the** top corner".
* **Arabic matching is article- and clitic-aware.** و/ف/ب/ك/ل and ال are stripped before lookup, and لل is
  handled. A live test exposed the need: "بعد **العرقلة**" (after the trip) had become "after **sweating**", because
  عرق means sweat. The glossary held عرقلة, but not with the article attached.

### 3.3 Match setup (Module 3)

- **Wizard:** language, then teams and lineups, then audio source. Lineups can be typed, pasted, uploaded, or started
  from a built-in squad shortcut.
- **Paste parser** accepts any of these:
  - `"10 Kylian Mbappé FW"`
  - `"Mbappé (10)"`
  - `"GK: Courtois"`
  - nicknames in `[brackets]`
  - `Coach:` and `Subs:` sections
  - comma-separated lists, where a trailing bare number such as `"Messi, 10"` attaches to the name
- **Uploads:** CSV (template downloadable), JSON or two-block TXT.
- **Built-in shortcut:** 15 clubs with squads and Arabic spellings, picked as a 4-3-3 by position. It is labelled
  "may be out of date"; the user can always type their own teams.
- **Live tactics board:** shows the starting XI in kit colours.
- **Match-specific words** (`term = English`) extend the glossary for this match. They are always protected through MT.
- **Review step** before kick-off: both XIs, bench, coach, language, referee and extra words on one screen.
- **Audio sources:** recorded file and live sources (tab, microphone) are all supported. **Mark kick-off** switches
  every timestamp to the match minute.

### 3.4 Transcript store and RAG (Module 4)

**Store.** SQLite (WAL) holds, for every subtitle:
- start and end media time;
- raw and corrected source text;
- English text;
- the correction pieces (what was heard and what it became);
- per-stage latency;
- an embedding.

An FTS5 index provides BM25 search. We also store events, a Q&A log and the alias cache.

**Retrieval.** We fuse keyword (BM25 with football query expansion: "booked" → yellow card, "woodwork" →
post/crossbar) and dense similarity (bge-small-en-v1.5, ONNX, int8) with reciprocal-rank fusion. Segments that name
an entity mentioned in the question get a boost. Results are expanded by ±1 neighbouring segment and always include
the last six segments.

**Events.**
- **Rules:** English patterns plus glossary categories from the *source* (so a mistranslated *golazo* still counts),
  with these refinements:
  - "goal kick" and "goalkeeper" are excluded;
  - "top corner" is not a corner;
  - recap lines at full-time do not create goals;
  - repeats within 30 s merge;
  - the scorer is filled in from the previous or next phrase when the event phrase has no name.
- **LLM check:** an optional batched Gemini pass replaces rule events with checked, cited events. The Q&A prefers
  the checked events when present.

**Answering.** Gemini gets the following, and returns JSON (`status`, `answer`, `citations`) under a strict system
prompt:
- the current stream time;
- the setup;
- the event timeline;
- the retrieved transcript (English and original);
- the question.

The prompt rules are: commentary and setup only, no outside knowledge, prefer the original-language text when the
English looks wrong, and say "not mentioned yet" when unsupported. **Code then enforces the contract:** citations
are validated against the provided IDs, and an answer without a valid citation is downgraded to *not mentioned yet*.
The store is time-filtered (`as_of`), so in file mode the system cannot spoil what the fan hasn't heard.

**Robust Gemini client.** It uses the REST API through httpx, because the SDK's binary dependency is blocked on
this machine. It falls back through model aliases on 404, retries on 429/5xx, and retries *without* the response
schema (describing the JSON in the prompt instead) if a model version rejects the schema dialect. It also extracts
JSON from fenced or chatty replies.

**Local LLM fallback (Ollama).** A router sits in front of two backends (`TL_LLM`: `auto`, `gemini` or `ollama`).
In `auto` mode it asks Gemini first. If Gemini fails (quota used up, no internet), the question goes to a local model
served by Ollama (default `qwen3.5:4b`, Q4, with thinking off), and Gemini is skipped for 5 minutes, so later
questions don't pay for a failing network call first. The local model gets the same prompt and the same JSON
schema (converted to standard JSON Schema), and the same citation check applies. Small models decorate citation ids
("[S7 00:52]"), so the check now extracts the ids instead of requiring an exact match. Two limits come from the CPU:
- **Speed:** about 50–65 s per answer, against about 3 s for Gemini (§6.3).
- **The whole-transcript event check is off** for the local model. It would take minutes per pass and compete with
  Whisper for the four cores during a live match, so the timeline keeps the rule-based events
  (`TL_LOCAL_LLM_EVENTS=1` switches it on).

**Offline answerer.** When no LLM is reachable, a rule-based answerer takes over. It handles question intent
(first, last or winning, *n*th, team and player filters, "did X …?", score at half-time, penalty taker) over the
event timeline and quotes the commentary, so the feature degrades instead of failing.

### 3.5 Evaluation (Module 5)

The harness (`eval/run.py`) has four modes, reports the **dev** and **held-out test** splits separately, and writes `summary.json`, `tables.md` and the in-app Evaluation page:

| Mode | What it measures | Needs |
|---|---|---|
| `--text` | Name accuracy before and after correction; false corrections; chrF++/BLEU of plain MT vs glossary MT on the reference transcript and on ASR-like text; name-protection strategy ablation; text-path timings. Runs every utterance through the **exact production code path** (`ChunkProcessor`). | MT models |
| `--rag` | Replays each match into a fresh store and asks its questions at given points in time; scores correctness and abstention. | embeddings (+ Gemini key for LLM mode) |
| `--pipeline` | Streams every match, in every language, through the **real live session** (LocalAgreement, audio-time phrase grouping, correction, MT, layout, events) with a scripted stand-in for Whisper. Checks the 2-line limit on every cue and scores the streamed translation. | MT models |
| `--audio` | WER/CER (plain vs hotwords, MSA vs dialect for Arabic); names on real ASR output; **Whisper's own `task=translate` as a baseline**; streaming at real-time speed through the live session for per-stage latency; check that every cue has ≤2 lines of ≤42 chars. | Whisper model + audio |

---

## 4. Setup and running

**Machine:**
- Windows 11 laptop with an Intel i5-8250U (4 cores / 8 threads), Intel UHD 620 (**no CUDA**) and 16 GB RAM
- Python 3.14

Windows Application Control blocked several unsigned native wheels: PyTorch, pydantic-core, lxml and mmh3. The
design avoids all of them:

| Usual choice | What we use instead |
|---|---|
| FastAPI | Starlette |
| Gemini SDK | Gemini REST via httpx |
| converting MT models ourselves with PyTorch | MT models pre-converted to CTranslate2 (identical OPUS-MT weights) |
| fastembed | ONNX Runtime directly |
| jellyfish | own phonetic key |

```bat
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python scripts\setup_models.py     :: Whisper small+base, 5 MT models, embeddings
run.bat                                            :: http://127.0.0.1:8000
.venv\Scripts\python -m pytest -q                  :: 28 unit tests
```

Configuration is in `.env` (see `.env.example`): Whisper size, threads, hotwords on/off, name strategy, grouping
limits, Gemini key and model.

---

## 5. Data

### 5.1 Clips, rights and the dev / held-out split
The brief allows only clips we have the right to use, so we wrote the test material ourselves: **ten scripted
matches, two per language**, of realistic commentary with goals, cards, penalties, substitutions, VAR and slang.

| Split | Matches | Utterances | Name mentions | Questions (unanswerable) | Use |
|---|---|---|---|---|---|
| **dev** | Clásico, Classique, Klassiker, Derby d'Italia, Cairo derby (MSA + Egyptian) | 73 | 122 | 38 (11) | Inspected while building the glossary, corrector and answerer |
| **held-out test** | Madrid v Bayern, PSG v Liverpool, Dortmund v City, Milan v Juventus, Riyadh derby (MSA + **Gulf**) | 57 | 93 | 31 (10) | Written after the glossary was frozen; never used for tuning |

The split exists because we caught ourselves adding glossary phrases taken from dev-set outputs. Dev scores are
therefore optimistic, and **the held-out scores are the headline numbers**. The two Arabic matches cover two
dialects (Egyptian in dev, Gulf in test). Each utterance is tagged MSA, Egyptian or Gulf.

### 5.2 References
Each utterance has:
- a reference transcript;
- a reference English translation (single reference, written by the team);
- the list of names mentioned.

Each match also has 6 to 10 questions, with the time they are asked and the expected outcome. About 30% of the
questions are designed to be **unanswerable at that time** (asked before the event happened, or about a player who
never features).

### 5.3 Simulated recognition errors (text mode)
Each utterance also has an `asr` field containing *simulated* Whisper-style errors:
- misspelled names (Mbapé, Levandoski, Curtois, Kimich, Girassi, "Kein" for Kane, "Noir" for Neuer);
- lost accents;
- Arabic letter variants.

The text-mode name and translation results therefore measure the **correction and translation stages in
isolation**. They are not a measurement of Whisper. The simulated error rate is 3.5% (ar) to 12% (es) WER.

### 5.4 Audio
`eval/make_tts.py` renders each script with neural TTS. It uses an Egyptian voice for dialect lines and a faster
speaking rate for goals. It mixes in a synthetic crowd bed (filtered noise with swells on goals) at about 12 dB SNR
and records exact utterance timings.

Egyptian lines use an Egyptian voice; MSA and Gulf lines use a Saudi voice. TTS is cleaner and more regular than a real commentator, so WER on it is a **lower bound**. The harness also accepts
real clips (16 kHz WAV, timing JSON and script) for any material the group has the rights to.

For UI and integration testing without Whisper, a clearly labelled **scripted test double**
(`TL_FAKE_ASR=<script or folder>`; with a folder, it picks the script matching the match's language and teams) returns the script's words according to the audio time it receives, with a simulated decode
cost. Everything downstream runs for real.

---

## 6. Results

All numbers come from `python -m eval.run --text --rag --pipeline`. Unless stated otherwise they are on the
**held-out test set** (§5.1). Dev-set numbers are given for comparison; they are higher, as expected, because the
glossary was built while looking at the dev matches. The first held-out run is frozen in
`eval/results/summary_heldout_first_run.json`. Where we fixed bugs after looking at held-out errors (§6.3), we
report both values and mark the second "after error analysis".

### 6.1 Name accuracy (text mode, simulated ASR errors)

Name accuracy is the share of name mentions spelled exactly as in the lineup. It is accent-sensitive for Latin
script; for Arabic it uses normalised spelling.

| Held-out | Mentions | ASR-like input | After correction | English, plain MT | **English, Touchline** | Correct fixes | False fixes |
|---|---|---|---|---|---|---|---|
| Arabic | 18 | 94.4% | 100% | **16.7%** | **100%** | 4 | 0 |
| German | 19 | 47.4% | 78.9% | 47.4% | **78.9%** | 7 | 0 |
| Spanish | 19 | 36.8% | 89.5% | 31.6% | **89.5%** | 11 | 0 |
| French | 18 | 66.7% | 88.9% | 55.6% | **88.9%** | 5 | 0 |
| Italian | 19 | 47.4% | 100% | 47.4% | **100%** | 10 | 0 |
| *Dev (for comparison)* | 122 | 37–96% | 92–100% | 8–52% | 92–100% | 69 | 0 |

**Name accuracy before vs after the glossary** in the subtitle rises from 17 to 56% to 79 to 100% on matches the
system had never seen, with **zero false corrections in 215 mentions** across both sets. Every held-out miss is
one of these mishearings:
- a **common word** the corrector deliberately leaves alone ("**Holland**" for *Haaland*, "**Kein**" for *Kane*,
  "**Bayer**" for *Beier*);
- a mishearing just under the similarity threshold ("**Wirz**", "**Issac**", "**Belingan**").

Loosening the thresholds would recover some of these, at the price of the false corrections the dev set showed
("diez" → Díaz, "del Madrid" → Real Madrid). §7 and §8.4 discuss this.

### 6.2 Translation quality (text mode)

chrF++ / BLEU against one human reference.

| Held-out | Plain MT on reference | + names & glossary | Plain MT on ASR-like text | **Touchline on ASR-like text** | Gain |
|---|---|---|---|---|---|
| Arabic | 37.8 / 16.4 | 65.5 / 39.4 | 29.3 / 4.3 | **58.0 / 24.6** | +28.7 |
| German | 49.7 / 22.7 | 59.7 / 28.4 | 39.6 / 9.3 | **53.6 / 19.4** | +14.0 |
| Spanish | 44.3 / 14.0 | 51.7 / 20.4 | 37.0 / 11.3 | **45.9 / 15.7** ¹ | +8.9 |
| French | 53.3 / 33.1 | 61.2 / 35.6 | 45.5 / 21.2 | **56.7 / 30.6** | +11.2 |
| Italian | 48.2 / 17.3 | 54.9 / 28.9 | 40.1 / 10.7 | **51.8 / 22.3** | +11.7 |
| *Dev* | 34–54 | 59–69 | 29–47 | 54–63 | +13 to +28 |

¹ 44.1 in the first held-out run; 45.9 after adding two generic card terms (*amarilla*, *roja*) during error analysis.

- The glossary and protection layer gains **+9 to +29 chrF++** on held-out ASR-like text and **+5 to +28** on the
  reference transcript.
- Arabic gains most, because the generic Arabic model knows least football Arabic or dialect. On the dev Cairo
  derby, Egyptian-dialect lines score 63.4 and MSA lines 52.6, because the dialect glossary was built on them. On
  the held-out Riyadh derby (MSA + Gulf), MSA lines score 64.5.
- Spanish gains least on held-out (+8.9). Its held-out phrasing ("cambia de orientación", "se inventa un caño",
  "le saca la mano") is idiomatic and mostly outside the glossary.

**Name-protection ablation** (held-out; chrF++ / names correct in English, Touchline on ASR-like text):

| | none | latin | placeholder (default) |
|---|---|---|---|
| Arabic | 37.6 / 66.7% | **58.1** / 100% | 58.0 / 100% |
| German | 44.7 / 78.9% | **53.7** / 78.9% | 53.6 / 78.9% |
| Spanish | 42.1 / 89.5% | **48.2** / 89.5% | 45.9 / 89.5% |
| French | 47.7 / 72.2% | 51.9 / 77.8% | **56.7 / 88.9%** |
| Italian | 44.9 / 100% | **51.9** / 100% | 51.8 / 100% |

Placeholders never lose a name that the other strategies keep, and they win clearly in French (+4.8 chrF, +11
points of names). Latin injection is marginally better elsewhere (≤ 0.1 chrF) and better in Spanish (+2.3). We keep
placeholders: they are the only strategy that protects names that are also common words ("Bayern" → "Bavaria",
"Barella" → "Stretcher", الزمالك → "my family" or "your wife"), and a wrong name is a worse subtitle error than a
less fluent phrase. Choosing the strategy per language (Latin for Spanish) is a one-line change we did *not* make,
because it would be tuning on the held-out set.

**Text-path stage time** (held-out, median per phrase, i5-8250U):

| | ar | de | es | fr | it |
|---|---|---|---|---|---|
| Names and glossary | 2.1 ms | 2.6 ms | 2.8 ms | 4.9 ms | 2.4 ms |
| Translation | 254 ms | 232 ms | 231 ms | 198 ms | 315 ms |

These include the occasional cold model load; the live pipeline's steady-state medians are in §6.4.

### 6.3 Questions about the match (RAG)

Each match is replayed into a fresh store; questions are asked at a given time, including **before** the event
happened. Gemini (`gemini-3.5-flash`) answers with citations; the local model (`qwen3.5:4b` through Ollama) and the
offline rule-based answerer are evaluated on the same questions.

| | Questions (unanswerable) | Correct | Answerable correct | Says "not mentioned" when it should | Answers it should not have given |
|---|---|---|---|---|---|
| Held-out, Gemini | 31 (10) | *not measured: the free-tier quota ran out (HTTP 429) before this run* | | | |
| Held-out, local LLM (qwen3.5 4B via Ollama, all 31 answered by the model) | 31 (10) | 80.6% | 71.4% (15/21) | 100% (10/10) | 0% |
| Held-out, offline, first run | 31 (10) | 80.6% | 71.4% | 100% | 0% |
| Held-out, offline, after error analysis | 31 (10) | 87.1% | 81.0% | 100% | 0% |
| **Dev, Gemini** (31 answered by Gemini, 7 fell back during a network drop) | 38 (11) | **97.4%**; Gemini-answered 30/31 | **100%** (22/22 Gemini-answered) | 8/9 Gemini-answered ¹ | 1/9 ¹ |
| Dev, local LLM (qwen3.5 4B via Ollama, all 38 answered by the model) | 38 (11) | 94.7% | 92.6% (25/27) | 100% (11/11) | 0% |
| Dev, offline | 38 (11) | 97.4% | 96.3% | 100% | 0% |

Median answer time, including retrieval: Gemini **2.9 s** (dev); local model **52 s** (dev) and **64 s** (held-out)
on this laptop CPU. Both run in the slow path, so the subtitles are unaffected. The local runs used the same setup
as the app: rule-based events only, no LLM event check (§3.4). The local model was chosen and configured on the dev set only; nothing
was changed after the held-out run.

¹ The single "wrong" Gemini answer is arguably right. Asked "Did Zizo score?", it replied *"No, Zizo did not score. He had a strong shot saved by Mohamed Awad at 00:24, while Al Ahly's goals were scored by Trezeguet and Afsha"*, which is grounded in the commentary. Our label expected "not mentioned". We keep the strict label in the numbers.

**Error analysis (offline answerer, held-out).** The first run exposed four genuine bugs, which would also hit real
matches. We fixed them and re-measured, and we disclose that this contaminates the held-out set for these rows:
1. A goal phrase whose scorer was misheard borrowed the *previous* phrase's player, crediting a booked defender with
   a goal. Goals no longer borrow names backwards.
2. "Amarilla para…" alone was not recognised as a card.
3. Two goals exactly 30 s apart were merged as one "restatement". The merge window is now 20 s.
4. "Who equalised for X?" picked X's *later* goal, and returned "not mentioned" when the goal's team was unknown.

The remaining misses all trace back to a misheard scorer (Holland, Belingan, Kein, Wirz). Gemini's answers on dev were more complete than the offline answerer's (e.g. *"The only card reported was a yellow card for Nico Schlotterbeck at 00:37"*), and it never invented a scorer. Gemini was not measured on the held-out set, because the free-tier quota ran out; the command to measure it is `python -m eval.run --rag --split test --llm gemini`.

**Error analysis (local model).** The local model never answered a question it should have declined (21 of 21
"not mentioned" cases right across both sets). Its mistakes are of two kinds:
- **Dev: too cautious (2 misses).** It found the fact, then labelled it "not mentioned". *"The transcript does not
  explicitly state who scored the penalty; it only mentions that Waldemar Anton took the penalty … and that it was
  converted."*
- **Held-out: confident wrong names (6 misses).** This is the more serious failure, because the answers look right:
  - Three times it named the **player who gave the penalty away** as the taker: Íñigo Martínez, Van Dijk, Gatti.
    The commentary plainly said who scored from the spot (Milinković-Savić, Dembélé, Pulisic), and the offline
    answerer got all three right.
  - Twice it named the **player who gave the assist** as the scorer: Foden for Haaland, Frimpong for Wirtz.
  - Once it gave the *first* goal's time with the *third* goal's scorer (Valverde instead of Bellingham).

  In three of the six the scorer's name had been misheard (*Holland*, *Wirz*, *Belingan*), and the offline answerer
  failed on those too. The other three are pure reading errors by a 4B model on a transcript that had the answer.

So on held-out data the local model is **no better than the rule-based answerer** (80.6% for both on the first
run), while answering about twenty times slower than Gemini. Its value is wording: free-form questions ("what did
the commentator say about…") get a sentence rather than a quote, and the feature keeps working without internet or
quota. A better local setup, such as checking a named "who" answer against the event timeline, would have to be
designed on the dev set and tested on new held-out matches; we did not tune it on these ones.

### 6.4 Live pipeline in all five languages

Every match was streamed through the **real live session**: LocalAgreement commits, audio-time phrase grouping,
correction, MT, 2-line layout and events. Speech recognition was replaced by the scripted stand-in
(`TL_FAKE_ASR`, 0.35 s simulated decode, fed at 4× speed). This checks every stage after recognition in every
language.

| Held-out | Subtitles | All cues ≤ 2 lines × 42 chars | chrF++ streamed | chrF++ whole utterances | Glossary p50 | MT p50 / p95 |
|---|---|---|---|---|---|---|
| Arabic | 23 | yes | 51.8 | 58.0 | 1.0 ms | 50 / 126 ms |
| German | 21 | yes | 50.6 | 53.6 | 1.0 ms | 55 / 109 ms |
| Spanish | 25 | yes | 43.7 | 44.1 | 1.0 ms | 70 / 154 ms |
| French | 24 | yes | 53.8 | 56.7 | 1.0 ms | 42 / 109 ms |
| Italian | 22 | yes | 50.2 | 51.8 | 1.0 ms | 60 / 119 ms |

- All 115 held-out cues (and all 148 dev cues) respect the two-line limit.
- Streaming costs 0.4 to 6.2 chrF++ against translating whole utterances, because phrase grouping sometimes cuts a
  sentence ("el pase | de la muerte"). That cost is the price of a subtitle 2 to 3 s after the words instead of
  after the full sentence.
- Steady-state MT is **42 to 70 ms median** per phrase.

**Live session in the browser** (German, scripted recogniser, real time, measured by paint acknowledgements in the
Delay tab):

| Stage | Median |
|---|---|
| ASR incl. agreement | 2.11 s |
| Phrase grouping | 1.42 s |
| Names and glossary | 4 ms |
| Translation | 0.17 s |
| Delivery to screen | 58 ms |
| **End to end** | **3.9 s** (p95 4.4 s) |

The agreement wait and phrase grouping dominate. Real Whisper `small` on this CPU will add its decode time to the
ASR stage.

### 6.5 Speech recognition on audio (Whisper `small`, CPU)

The ten scripted matches were rendered to audio with neural TTS (Egyptian voice for Egyptian lines, Saudi voice for
MSA and Gulf), over a synthetic crowd at about 12 dB SNR, and recognised by faster-whisper `small` (int8) on the
laptop CPU. WER uses per-utterance decoding (the standard protocol) and normalised text, with numbers spelled out
on both sides ("1:0" = "eins zu null"). TTS is cleaner and more regular than a real commentator, so these WERs are
a lower bound for live football.

**Held-out test set**

| Language | WER plain | **WER + lineup hotwords** | CER | Names: ASR → + hotwords → + correction → **English** | chrF++ Touchline | chrF++ Whisper translate | BLEU Touchline / Whisper |
|---|---|---|---|---|---|---|---|
| Arabic (MSA + Gulf) | 50.6% | **30.1%** | 7.4% | 22% → 83% → 100% → **100%** | **54.4** | 19.3 | 28.5 / 1.4 |
| German | 28.9% | **18.4%** | 6.7% | 47% → 79% → 89% → **89%** | **47.1** | 36.3 | 12.0 / 9.2 |
| Spanish | 14.6% | **13.2%** | 4.3% | 68% → 68% → 79% → **79%** | **42.9** | 38.0 | 12.6 / 10.3 |
| French | 43.4% | **24.2%** | 6.5% | 28% → 94% → 94% → **94%** | **48.2** | 28.2 | 26.6 / 4.2 |
| Italian | 27.0% | **15.3%** | 6.9% | 37% → 84% → 95% → **95%** | **44.5** | 34.1 | 14.7 / 5.4 |

**Dev set**

| Language | WER plain | WER + hotwords | CER | Names: ASR → **English** | chrF++ Touchline | chrF++ Whisper translate |
|---|---|---|---|---|---|---|
| Arabic (MSA + Egyptian) | 30.4% | 22.6% | 6.1% | 50% → 88% | 47.0 | 20.2 |
| German | 24.4% | 11.9% | 5.2% | 36% → 72% | 54.9 | 31.6 |
| Spanish | 15.2% | 10.5% | 4.3% | 59% → 81% | 49.9 | 31.4 |
| French | 29.1% | 25.8% | 7.6% | 48% → 90% | 52.1 | 35.1 |
| Italian | 38.1% | 25.4% | 4.7% | 57% → 91% | 43.8 | 25.3 |

**Arabic by variety** (WER plain → + hotwords): MSA 47.1% → 25.5% and **Gulf 56.2% → 37.5%** (held-out); MSA 24.7%
→ 21.9% and **Egyptian 40.5% → 23.8%** (dev). Dialect is clearly the hardest condition, as the brief warned:
before biasing, Gulf lines have about twice the error rate of the Spanish clips. Character error rates stay at
6–7%, so many "word errors" are spelling variants of the right word (يتصد for يتصدى, عقله for عرقله).

**What the audio run shows:**
- **Lineup hotwords cut WER in every one of the 10 clips**, by 1.4 to 20.5 points, and raise raw name accuracy from
  22–68% to 68–94%.
- **Correction then adds up to 17 points of names on top of hotwords.** In English, 79–100% of names are spelled
  exactly as in the lineup (held-out).
- **Touchline beats Whisper's own speech translation in all 10 clips:** +4.9 to +35.1 chrF++, and by far the most
  for Arabic (54.4 vs 19.3). End-to-end speech translation would have been the simplest design (§8.3); this is the
  measurement behind rejecting it.
- Whisper-translate is sometimes the more *fluent* English ("Champions League night in Bernabéu"). Touchline's
  advantage comes from names and football terms, not from a better translation model.

**First-run failures we fixed (the first run is kept in `eval/results/summary_audio_first_run.json`).** The first
audio run transcribed each 2.5–4-minute file in one pass. Two clips broke in ways typical of Whisper long-form
decoding:
- **German, with hotwords:** a **repetition loop**, "Kein, Kein, Kein, …" (the hotword *Kane*), from 84 s to the
  end. WER was 83%.
- **Italian, without hotwords:** Whisper's built-in no-speech check **discarded whole 30 s windows of clear
  speech**, because crowd noise lowered the decoder's confidence. WER was 74%.

We switched to per-utterance decoding for the WER protocol (the live system never decodes long-form). We also
changed the decoder settings, in the app as well:
- Whisper's own silence skipping is off, because Silero VAD already handles silence;
- the temperature fallback is back for loops (offline);
- each live update is capped at 128 tokens;
- runs of more than three identical words are collapsed.

These are standard Whisper settings, but we found them by looking at held-out audio, so we disclose it.

### 6.6 Real-time delay on this laptop

Every clip was streamed through the live session at **real-time speed (1×)**. Delay is measured from the end of
each spoken word to the moment its subtitle is emitted; browser paint adds about 60 ms (§6.4).

**With bounded lag** (commit after one pass once 4 s behind), held-out clips, real time:

| Live model | Spanish: delay p50 / p95 | Spanish: streamed WER / chrF++ | Arabic: delay p50 / p95 | Arabic: streamed WER / chrF++ |
|---|---|---|---|---|
| `small` | 22.3 s / 26.6 s | 20.1% / 42.3 | 22.8 s / 34.8 s | 39.8% / **50.8** |
| `base` | 17.2 s / 22.9 s | 32.6% / 41.4 | 19.4 s / 29.2 s | 106% / 25.0 |
| `tiny` | **5.2 s / 9.3 s** | 35.4% / 35.8 | 11.7 s / 12.4 s | 92.8% / 10.3 (4 subtitles) |

**Automatic fallback** (§3.1, `eval/results/fallback_demo_log.txt`). Held-out Spanish, starting on `small`:
- At 44 s the session switched to `base`, and at 68 s to `tiny`. Each time the viewer was told why.
- Per-subtitle delay went from **25.8 s** (first subtitle) to about 15 s (`base`), then to **2.0–7.3 s** for the rest
  of the clip (`tiny`).
- The cost is visible in the text: "Quina takes advantage of rejection" (*Kane … rechace*) and "The bar checks a
  possible Rüdiger hands" (*VAR* heard as *bar*).


**Without bounded lag** (first sweep, held-out Spanish, real time; earlier in the session, CPU less throttled):

| Live model | Audio buffer | **End-to-end p50 / p95** | ASR p50 | WER of the streamed text | chrF++ streamed |
|---|---|---|---|---|---|
| `small` | 12 s | 10.5 s / 14.7 s | 10.3 s | **10.4%** | **44.8** |
| `small` | 6 s | 9.5 s / 17.4 s | 9.4 s | 13.9% | 43.1 |
| `base` | 12 s | 10.7 s / 16.1 s | 10.5 s | 35.4% | 40.9 |
| `base` | 6 s | 11.1 s / 14.6 s | 10.8 s | 29.2% | 41.1 |

**Why the delay is about 10 s here, and what it depends on.** The delay is almost entirely the ASR stage
(correction, MT and delivery together add about 0.3 s). Instrumenting the stream showed that each LocalAgreement
update takes **5 to 9 s** on this machine. The decoder works on a fixed 30 s window, and word-timestamp alignment
adds more on top. Because a word is only committed after two agreeing updates, the delay is about twice the update
time.

During these runs the CPU was **thermally throttled, at a median of 60% of rated performance (10th–90th percentile 41–132%; below 70% in two thirds of the 48 samples) of its rated performance** (Windows
"processor performance" counter, logged every 30 s in `eval/results/cpu_perf_during_stream.txt`). It was measured
after several hours of continuous full load. Under the same conditions an hour earlier, the same model decoded
3–4× faster (offline RTF 0.14 vs 0.3–0.4).

What follows from these measurements:
1. **On this laptop, under sustained load, Whisper `small` cannot run live.** It falls 10–25 s behind, and without
   bounded lag the delay keeps growing (24.6 s median, 41 s p95 on the dev Arabic clip).
2. **Smaller models trade accuracy for liveness only in the four European languages.** `tiny` brings Spanish within
   about 5 s; for Arabic, `base` and `tiny` are unusable (WER 93–106%). Hence the design:
   - start on `small`;
   - bound the lag;
   - let es/fr/de/it fall back automatically to faster models, and keep Arabic on `small`.
3. The 2–4 s delay measured with a fast recogniser (§6.4) shows the rest of the pipeline is ready. Reaching it with
   Whisper `small` needs faster decoding than this throttled CPU gives: a machine at full speed, a GPU, or a
   streaming-native recogniser. We report this as the main open limitation rather than hide it.

### 6.7 Subtitle stability
- **No flicker:** committed words are immutable (unit test), and the renderer only scrolls lines up.
- **Two-line limit:** the layout never produces more than two lines of 42 characters (property test, plus every
  streamed cue in §6.4). With "show the original" switched on, the English rolls one line at a time, so the box
  never exceeds two lines in total.

---

## 7. What fails

Each item was observed in our runs.

1. **Common-word mishearings of names are not fixed, by design.** German "**Kein** verwandelt" (for *Kane*) and
   "**Noir** hält" (for *Neuer*) stay wrong. *kein* is one of the most frequent German words, and allowing such
   corrections caused false fixes ("diez" → Díaz, "del Madrid" → Real Madrid) in earlier versions. One consequence:
   the Q&A cannot say who took the German penalty.
2. **Arabic MT is weak even when names are right.** OPUS-MT ar→en drops exclamation-only sentences, garbles
   colloquial verbs ("ماسك الكورة وبيدي" → "Grab the ball and Beddy"), and turned الزمالك into "your wife" without
   protection. With the dialect glossary, Arabic went from the lowest-scoring language to the highest on
   held-out text (58.0 chrF++). That gain comes from the glossary and protection layer, not the model; Arabic
   phrasing the glossary has never seen is still translated poorly.
3. **Dialect.** Our dialect lines are written Egyptian and Gulf Arabic, and the glossary covers common commentator
   dialect terms. But Whisper `small` is trained mostly on MSA-like text, so we expect clearly higher WER on dialect
   lines (measured separately once audio runs). Unseen dialect slang falls through to plain MT. The article-less
   form of a glossary term was missed until the matcher became clitic-aware: العرقلة (the trip) became "sweating".
4. **Literal word-by-word MT.** "abre a la banda" → "opens the band" until we added a glossary entry, and "Reacts
   Barça". Phrase-level slang outside the glossary is translated literally.
5. **Chunk boundaries hurt translation.** Splitting "el pase | de la muerte" gave "Of death." The audio-time
   grouper and the comma-aware span cap reduced this, but a 5 s latency cap must sometimes cut a long sentence.
6. **Model output quirks we had to engineer around:** placeholders shortened (`X3`), converted to Roman numerals
   (`XXIV`) or dropped; articles before club names ("the Juve"). Each fix is a heuristic that could misfire on unseen
   output.
7. **Event extraction is heuristic.** Recaps ("wins by two goals to one"), restated goals, and names spoken in the
   *next* phrase all needed rules. Held-out testing found four more bugs (§6.3): borrowed scorers, a too-long merge
   window, the equaliser picked wrongly, unknown teams. Gemini's batched event check replaces the rule events when a
   key is set.
8. **Generalisation gap.** Held-out results are lower than dev: offline Q&A 80.6% vs 97.4% on the first run;
   names in English 79 to 100% vs 92 to 100%. We caught ourselves adding glossary phrases taken from dev-set outputs
   (test-set leakage) and responded with the held-out split. The remaining gap is the honest measure of how much the
   glossary and rules were fitted to what we had seen.
9. **External model churn.** Mid-project, `gemini-2.0-flash` and `gemini-2.5-flash` stopped being available to new
   keys (HTTP 404), and the newest Flash returned "high demand" (503) or took over 2 minutes. The client now falls
   through a list, discovers available models from the API, and times out after 30 s. A local Q&A fallback exists
   because an external LLM is a moving part.
10. **Evaluation limits.**
   - The test sets are small (10 matches, 130 utterances, 215 name mentions, 69 questions).
   - It is scripted, uses single-reference chrF, and in text mode uses simulated ASR errors.
   - Rendered audio is TTS, not a live commentator over a real crowd.
   - These numbers show *relative* effects (with vs without each component) more reliably than absolute quality.
11. **Whisper failure modes on real audio** (§6.5):
    - **Repetition loops:** "Kein, Kein, Kein…", triggered by the hotword *Kane*.
    - **Whole windows discarded as silence:** crowd noise lowered the decoder's confidence.
    - **Long-form drift:** after about 85 s of whole-file decoding.
    - **Hotword insertions:** "Ceballos 1 to 0", where *Ceballos* was never said.
    - **Mishearings that are real words**, which the corrector deliberately keeps: "Ulisse" for Olise, "Rápida"
      for Raphinha, then translated as "Quick".
12. **Real-time on this laptop** (§6.6). Thermally throttled, at a median 60% of rated performance, the CPU could
    not run Whisper `small` live: 10–25 s behind. `tiny` keeps Spanish within about 5 s at a large accuracy cost,
    and is useless for Arabic. Truly live Arabic needs a faster machine.
13. **CPU budget.** On a 4-core laptop CPU, Whisper `small` may run near real time. If the Delay tab shows a
   real-time factor above 1, subtitles fall behind and `base` must be used, at a cost in WER.
14. **A small local LLM misreads who did what** (§6.3). On the held-out set, qwen3.5 4B named the player who gave
    a penalty away as its taker (3 times) and the assist provider as the scorer (2 times), in confident, fluent
    answers. Citation checking can't catch this, because the cited segment is the right one; the model misreads it.
    It never answered an unanswerable question.

---

## 8. Critical analysis

### 8.1 Problem statement
Millions of fans watch matches on streams whose commentary is in a language they don't speak. The obvious tools
fail in specific ways:
- **Auto-captions plus a generic translator** spell names wrong ("Mbapé", "Levandoski") and translate the
  *wrong* spelling. They turn club names and football words into common nouns ("Bavaria", "Stretcher", "skylight"
  for *lucarne*, "squadron" for *escuadra*). They flicker as hypotheses change, and they often wait for whole
  sentences.
- **Neither tool remembers the match.** A fan who looks away can't ask "who scored?", and an LLM chatbot without
  grounding will happily invent a scorer.

The gap is a system that is **domain-aware** (lineup and slang), **stable and fast enough to read along**,
**local** where it must be, and **grounded** when answering.

### 8.2 Complexity drivers
* **Conflicting requirements:**
  - *Low delay* vs *stable text*: committing only agreed words adds about one decode cycle.
  - *Low delay* vs *translation quality*: short phrases translate badly.
  - *Correcting names aggressively* vs *never corrupting correct words*.
  - *Local speech recognition on a laptop CPU* vs *accuracy*.
* **No obvious solution exists for the middle of the pipeline.** No off-the-shelf model takes a lineup and a slang
  list and outputs corrected English. Every attempt at "just translate" failed on names. The only place to intervene
  is *between* recognition and translation, which rules out end-to-end speech translation.
* **Interacting components whose errors compound.** One error passes through every stage:
  1. A recognition error becomes a lexicon miss.
  2. The miss becomes a mistranslation.
  3. The mistranslation becomes a missed event.
  4. The missed event becomes a wrong answer.

  The chunker bug (§3.1) was invisible in every component test and appeared only when the ASR cadence met the
  grouper's timer.
* **Five languages, two scripts, one of them right-to-left with clitics.** Arabic needs transliteration,
  clitic-aware matching, its own normalisation and RTL UI, plus dialect.
* **Measurement itself is a design problem.** Spoken-word-to-screen delay spans two clocks (browser and server).
  It needs paint acknowledgements and clock-offset tracking.

### 8.3 Design justification: alternatives considered and rejected

| Alternative | Why we rejected it |
|---|---|
| **End-to-end speech translation** (Whisper `task=translate`) | Simplest, one model. But it offers no point between recognition and translation to fix names or slang, so the core requirement ("fix them *before* translation") is impossible. It is also English-only output with no source transcript to store, search or show. **Measured as a baseline on the same audio, it scored 4.9 to 35.1 chrF++ below Touchline in all 10 clips (Arabic held-out: 19.3 vs 54.4).** |
| **LLM translation in the subtitle path** (e.g. Gemini per phrase) | Better fluency and world knowledge. But it violates "keep the LLM out of the fast path", adds hundreds of ms to seconds of *variable* network delay, fails when the network fails, and costs money per phrase. We use local OPUS-MT and put domain knowledge in the glossary layer instead. |
| **Cloud speech recognition** (streaming APIs) | Lower delay and good accuracy, but speech recognition must be local per the rules, and it would send the user's audio to a third party. |
| **Lightweight streaming ASR** (Vosk/Kaldi models) | True streaming and very fast on CPU, but much higher WER, especially for Arabic; football names would be hopeless. |
| **Re-translating partial hypotheses** for lower delay | The lowest delay, but subtitles rewrite themselves as hypotheses change, which is exactly the flicker the brief forbids. Commit-only with roll-up display was chosen instead. |
| **Long-context Q&A** (send the whole transcript to the LLM, no retrieval) | Simple and strong recall. But cost and delay grow over 90+ minutes, nothing enforces citations, and "first/last" questions need ordered events anyway. We use hybrid retrieval plus an event timeline plus citation validation. |
| **A local LLM as the main question model** (Ollama, qwen3.5 4B) | No internet, no quota, nothing leaves the machine. But on this CPU it takes 50–65 s per answer against about 3 s for Gemini, and on held-out questions it was no more accurate than the rule-based answerer (80.6% for both), with confident wrong names (§6.3). It would also compete with Whisper for the cores during a live match. We kept it only as the fallback when Gemini can't answer. |
| **Chrome extension** as the product | Captures tab audio natively. But it needs packaging, permissions and a separate UI surface. A local web app with tab capture plus Picture-in-Picture gives the same "subtitles over my stream" experience from one codebase. |
| **Correcting names only in the English output** | Simple. But the MT model may already have dropped or mangled the name ("your wife", "Stretcher"); the fix has to happen before MT. |

### 8.4 Trade-off analysis

| Trade-off | Choice | Reason |
|---|---|---|
| Speech model size vs real-time on CPU | Start on `small`; bounded lag; automatic fallback to `base`/`tiny` for es/fr/de/it only | Measured (§6.6): on this throttled CPU, `small` is 10–25 s behind with 10–20% WER; `tiny` is about 5 s behind with 35% WER (Spanish); for Arabic only `small` is usable. One model cannot be both live and accurate here, so the system keeps accuracy until it falls behind, then trades it for liveness, except where that trade gives nonsense. |
| Stability vs liveness when the CPU is too slow | Bounded lag: commit after one pass once 4 s behind | Two agreeing passes guarantee stable text but double the delay. Past 4 s behind, a subtitle that might be slightly wrong beats one that arrives 30 s late. |
| Stability vs delay | LocalAgreement-2 + pause commit | Never-revised text costs about one decode cycle. The pause commit wins it back at phrase ends, when the fan is reading. |
| Phrase length vs translation quality | Audio-time boundaries, 5 s / 14-word cap, cut at commas | Fragments of 2 to 3 words were unreadable; full sentences lag. Clause-sized units were the best compromise we found (§6.4: streaming costs 0.4 to 6.2 chrF++). |
| Name recall vs false corrections | Strict common-word and edge-word guards; context cues relax them | 0 false fixes in 215 mentions (dev + held-out), at the cost of misses like "Kein", "Holland" and "Belingan". A wrong name inserted by the system is worse than a misspelled one left alone. |
| Glossary coverage vs over-fitting | Grow the glossary on the dev set only; freeze it before writing the held-out set | More entries raised dev scores quickly. Only held-out numbers show how much of that generalises: +9 to +29 chrF++ held out, vs +13 to +28 on dev. |
| Name safety vs fluency in MT | Placeholders (not Latin injection) | Best or tied in 4 of 5 languages, 0.8 chrF lower in Spanish, and no lost or mistranslated names (§6.2). |
| Mask every glossary term vs only the ones MT gets wrong | Adaptive masking, but always mask event terms | Masking everything made Italian worse than plain MT. Event terms stay protected for a reliable timeline, at about −1 chrF. |
| Local MT vs MT API | Local OPUS-MT | Deterministic, offline, and 126 to 160 ms with no network variance. An API would translate better but adds variance to the fast path. |
| LLM answer quality vs availability | Gemini first; a local Ollama model when Gemini fails; the offline answerer last | The feature degrades instead of breaking without a key, quota or network. The local step keeps free-form answers working offline, at about 20× the answer time and no accuracy gain over the rules on held-out questions (§6.3). |
| Evaluation realism vs rights and time | Scripted matches + TTS + simulated ASR errors, clearly labelled | We may only use clips we have rights to. The harness accepts real clips the moment the group has them. |

---

## 9. Ethics, privacy and rights
- **Privacy:** audio and transcripts never leave the machine for recognition or translation. Only the text of a
  question and the retrieved transcript excerpts go to Gemini, and only if the user sets a key. With `TL_LLM=ollama`
  nothing leaves the machine at all.
- **Rights:** only self-written scripts and synthetic audio are used for evaluation, and the README tells users to
  add only clips they have the right to use.
- **Data currency:** built-in squads are a convenience and are marked as possibly outdated.

## 10. Reproducing every number in this report
```bat
python -m pytest -q                         :: 31 unit tests
python scripts\probe_placeholders.py        :: placeholder survival per MT model
python -m eval.run --text --rag --pipeline  :: §6.1-6.4  (no speech model; --rag uses Gemini if a key is set)
python -m eval.run --rag --llm ollama       :: §6.3      Q&A with the local model (ollama pull qwen3.5:4b; ~1 h on CPU)
python eval\make_tts.py                     :: render audio (internet, once)
python -m eval.run --audio --no-stream      :: §6.5      WER, names, Whisper-translate baseline
python scripts\latency_sweep.py             :: §6.6      real-time delay per model size
python -m eval.run --audio --stream-only    :: per-clip real-time streaming (long: 1x audio time)
```

## 11. Requirement coverage

| Requirement (brief) | Where in the code | Evidence |
|---|---|---|
| Streaming ASR + MT in 5 languages, ASR local | `touchline/asr/streaming.py`, `touchline/mt/`, `touchline/pipeline/session.py` | Whisper on audio in all 5 languages (§6.5–6.6); bounded lag and automatic model fallback (§3.1) |
| Stable subtitles, at most 2 lines, no flicker | LocalAgreement commits, `touchline/pipeline/segmenter.py`, `web/js/subtitles.js` | Every cue in every language fits in 2 lines (§6.4, §6.7) |
| Delay from spoken word to subtitle, per stage | stage stamps in `session.py`, browser paint acknowledgements, Delay tab | §6.4, §6.6 |
| Glossary, slang and lineup applied before translation | `touchline/glossary/` (494 entries, 1,075 forms), corrector, placeholders | §6.1–6.2, held-out set |
| Setup by typing, pasting or uploading; built-in list optional | `touchline/setup/parse.py`, setup wizard | §3.3 |
| Recorded file and live source | file, browser tab and microphone sources | §1, §3.1 |
| Transcript store with timestamps; Q&A from transcript and setup that abstains | `touchline/store/db.py`, `touchline/rag/` | §6.3: Gemini (dev), local model (dev and held-out), rule-based answerer |
| Evaluation: WER per language, MT score, delay per stage, name accuracy before and after, failures | `eval/run.py`, `scripts/latency_sweep.py` | §6–7 |
| ASR local, LLM out of the fast path | architecture | §2 |
| Report with Critical Analysis | this report | §8 |

Possible extensions: per-clip real-time delay with Whisper `small` on a machine at full speed or with a GPU
(`python -m eval.run --audio --stream-only`), and evaluation on real broadcast clips the author has the rights to
(`eval/data/audio/`).
