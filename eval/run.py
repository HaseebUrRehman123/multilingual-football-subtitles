"""Evaluation harness.

  python -m eval.run --text            # glossary / names / MT / RAG on the scripted matches (no ASR model needed)
  python -m eval.run --audio           # real ASR: WER, hotword biasing, Whisper-translate baseline, streaming latency
  python -m eval.run --all             # both; writes eval/results/summary.json (+ tables.md)

Text mode feeds each scripted utterance through the exact production code path
(ChunkProcessor). The 'asr' field of the scripts contains *simulated* recognition
errors; real recognition errors are measured in audio mode on audio rendered from
the same scripts (eval/make_tts.py) or on your own clips (eval/data/audio/*.wav
with a matching script JSON).
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.metrics import bleu, cer, chrf, spelled, wer  # noqa: E402
from touchline.glossary.lexicon import Lexicon  # noqa: E402
from touchline.glossary.slang import load_glossary  # noqa: E402
from touchline.pipeline.processor import ChunkProcessor  # noqa: E402
from touchline.setup.parse import build_entities, setup_from_builtin  # noqa: E402
from touchline.textnorm import is_arabic, strip_accents  # noqa: E402

SCRIPTS = ROOT / "eval" / "data" / "scripts"
AUDIO = ROOT / "eval" / "data" / "audio"
RESULTS = ROOT / "eval" / "results"
RESULTS.mkdir(parents=True, exist_ok=True)


# ----------------------------------------------------------------------------- helpers
def load_scripts(langs: list[str] | None = None) -> list[tuple[Path, dict]]:
    out = []
    for p in sorted(SCRIPTS.glob("*.json")):
        s = json.loads(p.read_text(encoding="utf-8"))
        if not langs or s["lang"] in langs:
            out.append((p, s))
    return out


def setup_from_script(script: dict) -> dict:
    if "setup" in script:
        return script["setup"]
    return setup_from_builtin(script["teams"], script.get("referee"))


def lexicon_for(script: dict) -> Lexicon:
    return Lexicon(build_entities(setup_from_script(script)), script["lang"])


def _fold(s: str) -> str:
    return strip_accents(s.lower()).strip()


def name_forms(lex: Lexicon, name: str, lang: str):
    """-> (entity_id, correct source-language spellings, correct English spellings)"""
    want = _fold(name)
    for e in lex.entities.values():
        latin = [e.name, e.short, *[a for a in e.aliases if not is_arabic(a)]]
        if want in {_fold(x) for x in latin if x}:
            en_forms = [x for x in latin if x]
            src_forms = [a for a in e.aliases if is_arabic(a)] if lang == "ar" else en_forms
            return e.id, src_forms, en_forms
    return None, [name], [name]


def pct(x: float | None) -> str:
    return "–" if x is None else f"{100 * x:.1f}%"


def mean(xs):
    return sum(xs) / len(xs) if xs else None


# ----------------------------------------------------------------------------- text mode
def eval_text(script: dict) -> dict:
    lang = script["lang"]
    lex = lexicon_for(script)
    gloss = load_glossary(lang)
    plain = ChunkProcessor(lang, lex, gloss, strategy="none", use_names=False, use_slang=False)
    full = ChunkProcessor(lang, lex, gloss, strategy="auto")
    strategies = {s: ChunkProcessor(lang, lex, gloss, strategy=s) for s in ("none", "latin", "placeholder")}
    refs, gold_plain, gold_full, asr_plain, asr_full = [], [], [], [], []
    by_strategy = {s: [] for s in strategies}
    names = {"n": 0, "raw": 0, "fixed": 0, "en_plain": 0, "en": 0}
    names_by_strategy = {s: 0 for s in strategies}
    false_fixes, true_fixes, fallbacks = 0, 0, 0
    false_examples: list[str] = []
    t_corr, t_mt = [], []
    examples = []
    for u in script["utterances"]:
        refs.append(u["en"])
        gold_plain.append(plain.process(u["src"].split()).en)
        gold_full.append(full.process(u["src"].split()).en)
        ap = plain.process(u["asr"].split()).en
        asr_plain.append(ap)
        t0 = time.time()
        r = full.process(u["asr"].split())
        t_corr.append(r.t_corrected - t0)
        t_mt.append(r.t_translated - r.t_corrected)
        asr_full.append(r.en)
        fallbacks += r.fallback
        expected_ids = set()
        for n in u.get("names", []):
            eid, src_forms, en_forms = name_forms(lex, n, lang)
            expected_ids.add(eid)
            names["n"] += 1
            names["raw"] += spelled(u["asr"], src_forms, lang)
            names["fixed"] += spelled(r.src, src_forms, lang)
            names["en_plain"] += spelled(ap, en_forms, lang)
            names["en"] += spelled(r.en, en_forms, lang)
        for s, proc in strategies.items():
            out = proc.process(u["asr"].split()).en
            by_strategy[s].append(out)
            for n in u.get("names", []):
                names_by_strategy[s] += spelled(out, name_forms(lex, n, lang)[2], lang)
        for p in r.pieces:
            if p.get("kind") == "name" and p.get("heard"):
                if p.get("entity") in expected_ids:
                    true_fixes += 1
                else:
                    false_fixes += 1
                    false_examples.append(f"{p.get('heard')} -> {p.get('text')} | {u['asr']}")
        if len(examples) < 4 and r.corrections:
            examples.append({"asr": u["asr"], "corrected": r.src, "plain_mt": ap, "system": r.en, "ref": u["en"]})
    n = max(1, names["n"])
    res = {
        "lang": lang, "utterances": len(refs),
        "sim_asr_wer": wer([u["src"] for u in script["utterances"]], [u["asr"] for u in script["utterances"]], lang),
        "chrf_gold_plain": chrf(gold_plain, refs), "chrf_gold_gloss": chrf(gold_full, refs),
        "chrf_asr_plain": chrf(asr_plain, refs), "chrf_system": chrf(asr_full, refs),
        "bleu_gold_plain": bleu(gold_plain, refs), "bleu_gold_gloss": bleu(gold_full, refs),
        "bleu_asr_plain": bleu(asr_plain, refs), "bleu_system": bleu(asr_full, refs),
        "names_total": names["n"], "names_raw": names["raw"] / n, "names_fixed": names["fixed"] / n,
        "names_en_plain": names["en_plain"] / n, "names_en": names["en"] / n,
        "true_fixes": true_fixes, "false_fixes": false_fixes, "mt_fallbacks": fallbacks,
        "strategies": {s: {"chrf": chrf(by_strategy[s], refs), "names_en": names_by_strategy[s] / n}
                       for s in strategies},
        "t_correct_ms": 1000 * statistics.median(t_corr), "t_mt_ms": 1000 * statistics.median(t_mt),
        "examples": examples, "false_fix_examples": false_examples,
    }
    if lang == "ar":
        for variety in ("msa", "egy"):
            us = [u for u in script["utterances"] if u.get("variety") == variety]
            if us:
                rs = [u["en"] for u in us]
                hs = [full.process(u["asr"].split()).en for u in us]
                res[f"chrf_system_{variety}"] = chrf(hs, rs)
    return res


# ----------------------------------------------------------------------------- RAG
def eval_rag(scripts: list[tuple[Path, dict]], use_llm: bool = True) -> dict:
    from scripts.simulate_match import create_match_from_script, simulate
    from touchline.pipeline.session import match_lexicon
    from touchline.rag.llm import get_llm
    from touchline.rag.qa import QA
    from touchline.store.db import Store

    tmp = Path(tempfile.mkdtemp()) / "rag_eval.db"
    store = Store(tmp)
    qa = QA(store)
    rows = []
    from touchline.config import settings
    llm_on = use_llm and get_llm().available
    # same rule as a live session: a local model does not run the whole-transcript event check
    llm_events = llm_on and (not get_llm().local or settings.local_llm_events)
    for _, script in scripts:
        script = dict(script, setup=setup_from_script(script))
        mid = create_match_from_script(store, script)
        simulate(store, mid, script, field="asr", embed=True, quiet=True, llm_events=llm_events)
        lex = match_lexicon(store.get_match(mid))
        for item in script.get("qa", []):
            res = qa.answer(mid, item["q"], lex, as_of=item["as_of"], use_llm=llm_on)
            expect = item["expect"]
            got = res["status"]
            text = res["answer"]
            if expect == "not_mentioned":
                correct = got == "not_mentioned"
            else:
                correct = got in ("answered", "partial") and any(k.lower() in text.lower() for k in item["must_any"])
            rows.append({"lang": script["lang"], "q": item["q"], "as_of": item["as_of"], "expect": expect,
                         "got": got, "answer": text, "correct": correct, "mode": res["mode"],
                         "latency": res["latency"]})
    exp_nm = [r for r in rows if r["expect"] == "not_mentioned"]
    exp_ans = [r for r in rows if r["expect"] == "answered"]
    return {
        "n": len(rows), "mode": "llm" if use_llm and any(r["mode"] == "llm" for r in rows) else "offline",
        "llm_answers": sum(r["mode"] == "llm" for r in rows),
        "llm_model": get_llm().model_in_use if llm_on else None,
        "llm_provider": get_llm().provider if llm_on else None,
        "llm_events": llm_events,
        "accuracy": mean([r["correct"] for r in rows]),
        "answer_accuracy": mean([r["correct"] for r in exp_ans]),
        "abstain_recall": mean([r["got"] == "not_mentioned" for r in exp_nm]),
        "false_answer_rate": mean([r["got"] != "not_mentioned" for r in exp_nm]),
        "median_latency": statistics.median([r["latency"] for r in rows]) if rows else None,
        "rows": rows,
    }


# ----------------------------------------------------------------------------- audio mode
def _assign(words, timing: list[dict]) -> list[str]:
    """Assign recognised words to reference utterances by their start time."""
    out = [[] for _ in timing]
    for w in words:
        mid = (w.start + w.end) / 2
        best = min(range(len(timing)), key=lambda i: 0 if timing[i]["start"] <= mid <= timing[i]["end"]
                   else min(abs(mid - timing[i]["start"]), abs(mid - timing[i]["end"])))
        out[best].append(w.text)
    return [" ".join(x) for x in out]


def eval_audio(path: Path, script: dict, stream: bool = True, speed: float = 1.0,
               offline: bool = True) -> dict | None:
    import numpy as np
    import soundfile as sf

    from touchline.asr.streaming import ASREngine

    stem = path.stem
    wav, timing_p = AUDIO / f"{stem}.wav", AUDIO / f"{stem}.timing.json"
    if not wav.exists() or not timing_p.exists():
        print(f"  [audio] {stem}: no audio (run eval/make_tts.py or add your own clip)")
        return None
    lang = script["lang"]
    timing = json.loads(timing_p.read_text(encoding="utf-8"))
    audio, sr = sf.read(str(wav), dtype="float32")
    assert sr == 16000, "audio must be 16 kHz mono"
    lex = lexicon_for(script)
    engine = ASREngine.get()
    refs_src = [u["src"] for u in script["utterances"]]
    refs_en = [u["en"] for u in script["utterances"]]
    res: dict = {"audio_seconds": len(audio) / sr}

    if offline:
        # 1) offline recognition: plain vs lineup hotwords (biasing)
        for tag, hot in (("plain", ""), ("bias", lex.hotwords())):
            t0 = time.time()
            # Per-utterance decoding (standard WER protocol). Whole-file long-form decoding drifted
            # after ~85 s on two clips (stopped, or looped "Kein, Kein, ..."); the live system never
            # decodes long-form - it is measured separately by the streamed WER below.
            hyps = []
            for t in timing:
                seg = audio[max(0, int((t["start"] - 0.3) * sr)): int((t["end"] + 0.4) * sr)]
                ws, _ = engine.transcribe(seg, lang, hotwords=hot, beam_size=1)
                hyps.append(" ".join(w.text for w in ws))
            res[f"wer_{tag}"] = wer(refs_src, hyps, lang)
            res[f"cer_{tag}"] = cer(refs_src, hyps, lang)
            res[f"rtf_{tag}"] = (time.time() - t0) / res["audio_seconds"]
            res[f"hyps_{tag}"] = hyps
            if lang == "ar":
                for v in ("msa", "egy", "gulf"):
                    idx = [i for i, u in enumerate(script["utterances"]) if u.get("variety") == v]
                    if idx:
                        res[f"wer_{tag}_{v}"] = wer([refs_src[i] for i in idx], [hyps[i] for i in idx], lang)
            print(f"    {tag}: WER {res[f'wer_{tag}']:.3f}  CER {res[f'cer_{tag}']:.3f}  RTF {res[f'rtf_{tag}']:.2f}", flush=True)
        # names on real ASR output, before/after correction
        proc = ChunkProcessor(lang, lex, load_glossary(lang))
        hits = {"raw": 0, "bias": 0, "fixed": 0, "en": 0, "n": 0}
        sys_en = []
        for u, hp, hb in zip(script["utterances"], res["hyps_plain"], res["hyps_bias"]):
            r = proc.process(hb.split()) if hb.strip() else None
            sys_en.append(r.en if r else "")
            for n in u.get("names", []):
                _, src_forms, en_forms = name_forms(lex, n, lang)
                hits["n"] += 1
                hits["raw"] += spelled(hp, src_forms, lang)
                hits["bias"] += spelled(hb, src_forms, lang)
                hits["fixed"] += spelled(r.src if r else "", src_forms, lang)
                hits["en"] += spelled(r.en if r else "", en_forms, lang)
        n = max(1, hits["n"])
        # audio_* keys: never overwrite the text-mode (simulated-error) results of the same script
        res.update({f"audio_names_{k}": hits[k] / n for k in ("raw", "bias", "fixed", "en")})
        res["audio_chrf_offline"] = chrf(sys_en, refs_en)
        res["audio_bleu_offline"] = bleu(sys_en, refs_en)
        # 2) baseline: Whisper's own speech translation (no glossary, no hook before translation)
        wt = []
        for t in timing:
            a = audio[int(t["start"] * sr): int((t["end"] + 0.2) * sr)]
            ws, _ = engine.transcribe(a, lang, task="translate", vad=False)
            wt.append(" ".join(w.text for w in ws))
        res["chrf_whisper"] = chrf(wt, refs_en)
        res["bleu_whisper"] = bleu(wt, refs_en)
        res["whisper_examples"] = [{"ref": r, "whisper": w, "touchline": t}
                                   for r, w, t in list(zip(refs_en, wt, sys_en))[:3]]
        print(f"    names ASR {res['audio_names_raw']:.2f} -> +hotwords {res['audio_names_bias']:.2f} -> "
              f"corrected {res['audio_names_fixed']:.2f} -> English {res['audio_names_en']:.2f} | chrF Touchline "
              f"{res['audio_chrf_offline']:.1f} vs Whisper-translate {res['chrf_whisper']:.1f}", flush=True)
    # 3) streaming at real-time speed through the live session -> per-stage latency
    if stream:
        st = stream_audio(script, audio, timing, refs_en, speed)
        res["latency"] = st.pop("latency")
        res.update({f"audio_stream_{k}": v for k, v in st.items()})
        lat = res["latency"]
        print(f"    streamed: e2e p50 {lat.get('e2e', {}).get('p50')}s p95 {lat.get('e2e', {}).get('p95')}s, "
              f"asr p50 {lat.get('asr', {}).get('p50')}s, chrF {res['audio_stream_chrf_system']:.1f}", flush=True)
    if offline:
        res["asr_examples"] = [{"ref": r, "asr": h} for r, h in list(zip(refs_src, res["hyps_bias"]))[:4]]
    return res


def stream_audio(script: dict, audio, timing, refs_en, speed: float) -> dict:
    import numpy as np

    from touchline.pipeline.session import LiveSession
    from touchline.store.db import Store

    store = Store(Path(tempfile.mkdtemp()) / "stream_eval.db")
    setup = setup_from_script(script)
    mid = store.create_match(script["lang"], setup["home"]["name"], setup["away"]["name"], setup)
    cues: list[dict] = []
    done = {"stopped": False}
    holder: dict = {}

    def emit(msg):
        if msg["type"] == "cue":
            cues.append(msg)
            holder["s"].ack(msg["id"], time.time())  # no browser: painted on arrival
        elif msg["type"] == "stopped":
            done["stopped"] = True

    session = LiveSession(store.get_match(mid), store, emit)
    holder["s"] = session
    frame = 1600  # 100 ms
    t_start = time.time()
    for i in range(0, len(audio), frame):
        chunk = audio[i:i + frame]
        pcm = (np.clip(chunk, -1, 1) * 32767).astype(np.int16).tobytes()
        end = (i + len(chunk)) / 16000
        target = t_start + end / speed
        delay = target - time.time()
        if delay > 0:
            time.sleep(delay)
        session.feed(pcm, end, time.time())
    session.stop()
    for _ in range(600):
        if done["stopped"]:
            break
        time.sleep(0.1)
    lat = session.lat.summary()
    # subtitles -> utterances by time for the streaming translation score
    hyp = [[] for _ in timing]
    src_hyp = [[] for _ in timing]
    seen = set()
    for c in cues:
        if c["part"] != 0 or c["seg"] in seen:
            continue
        seen.add(c["seg"])
        midt = (c["t_start"] + c["t_end"]) / 2
        best = min(range(len(timing)), key=lambda i: abs(midt - (timing[i]["start"] + timing[i]["end"]) / 2))
        hyp[best].append(c["en"])
        src_hyp[best].append(c.get("src_raw") or "")
    lines_ok = all(len(c["lines"]) <= 2 and all(len(l) <= 42 for l in c["lines"]) for c in cues)
    refs_src = [u["src"] for u in script["utterances"]]
    return {"latency": lat, "chrf_system": chrf([" ".join(h) for h in hyp], refs_en),
            "bleu_system": bleu([" ".join(h) for h in hyp], refs_en), "cues": len(cues),
            "max_two_lines": lines_ok, "speed": speed,
            # WER of what the live session committed (only meaningful with a real recogniser)
            "wer_streamed": wer(refs_src, [" ".join(h) for h in src_hyp], script["lang"])}


# ----------------------------------------------------------------------------- report
def write_tables(summary: dict) -> None:
    md = [f"# Evaluation results\n\nGenerated {summary['generated']}. ASR model: {summary['asr_model']}.\n"]
    for split in ("test", "dev"):
        if split in summary.get("splits", {}):
            label = "held-out, never used for tuning" if split == "test" else "used while building the glossary"
            md.append(f"\n# Split: {split} ({label})\n")
            md += _tables(summary["splits"][split])
    (RESULTS / "tables.md").write_text("\n".join(md) + "\n", encoding="utf-8")


def _tables(summary: dict) -> list[str]:
    L = {k: v for k, v in summary.get("languages", {}).items() if "chrf_system" in v}
    langs = sorted(L)
    md: list[str] = []
    md.append("## Translation quality (chrF++ / BLEU)\n")
    md.append("| Lang | Plain MT on reference | + names & glossary | Plain MT on ASR text | Full system | Whisper translate |")
    md.append("|---|---|---|---|---|---|")
    for l in langs:
        x = L[l]
        md.append(f"| {l} | {x['chrf_gold_plain']:.1f} / {x['bleu_gold_plain']:.1f} | {x['chrf_gold_gloss']:.1f} / "
                  f"{x['bleu_gold_gloss']:.1f} | {x['chrf_asr_plain']:.1f} / {x['bleu_asr_plain']:.1f} | "
                  f"{x['chrf_system']:.1f} / {x['bleu_system']:.1f} | "
                  f"{(str(round(x['chrf_whisper'], 1)) if x.get('chrf_whisper') is not None else '–')} |")
    md.append("\n## Name accuracy (share of name mentions spelled exactly as in the lineup)\n")
    md.append("| Lang | Mentions | ASR text | + hotwords | After correction | English, plain MT | English, system | Correct fixes | False fixes |")
    md.append("|---|---|---|---|---|---|---|---|---|")
    for l in langs:
        x = L[l]
        md.append(f"| {l} | {x['names_total']} | {pct(x['names_raw'])} | {pct(x.get('names_bias'))} | {pct(x['names_fixed'])} | "
                  f"{pct(x['names_en_plain'])} | {pct(x['names_en'])} | {x['true_fixes']} | {x['false_fixes']} |")
    md.append("\n## Name-protection strategy (system on ASR text)\n")
    md.append("| Lang | none chrF / names | latin chrF / names | placeholder chrF / names |")
    md.append("|---|---|---|---|")
    for l in langs:
        s = L[l]["strategies"]
        md.append(f"| {l} | " + " | ".join(f"{s[k]['chrf']:.1f} / {pct(s[k]['names_en'])}" for k in ("none", "latin", "placeholder")) + " |")
    md.append("\n## Speech recognition (audio mode, Whisper on rendered audio)\n")
    md.append("| Lang | WER plain | WER + hotwords | CER + hotwords | Offline RTF | Names: ASR / + hotwords / + correction / English | chrF++ Touchline | chrF++ Whisper translate |")
    md.append("|---|---|---|---|---|---|---|---|")
    for l in langs:
        x = L[l]
        names = (" / ".join(pct(x.get(f"audio_names_{k}")) for k in ("raw", "bias", "fixed", "en"))
                 if x.get("audio_names_raw") is not None else "–")
        md.append(f"| {l} | {pct(x.get('wer_plain'))} | {pct(x.get('wer_bias'))} | {pct(x.get('cer_bias'))} | "
                  f"{(str(round(x['rtf_bias'], 2)) if x.get('rtf_bias') is not None else '–')} | {names} | "
                  f"{(str(round(x['audio_chrf_offline'], 1)) if x.get('audio_chrf_offline') is not None else '–')} | "
                  f"{(str(round(x['chrf_whisper'], 1)) if x.get('chrf_whisper') is not None else '–')} |")
    ar = L.get("ar", {})
    dia = [f"{v}: plain {pct(ar.get(f'wer_plain_{v}'))}, + hotwords {pct(ar.get(f'wer_bias_{v}'))}"
           for v in ("msa", "egy", "gulf") if ar.get(f"wer_plain_{v}") is not None]
    if dia:
        md.append("\nArabic WER by variety: " + "; ".join(dia) + ".")
    md.append("\n## Real-time streaming latency (audio fed at 1x through the live session)\n")
    md.append("| Lang | ASR p50 | Grouping p50 | Glossary p50 | MT p50 | End-to-end p50 / p95 | Subtitles | All <= 2 lines | chrF++ streamed |")
    md.append("|---|---|---|---|---|---|---|---|---|")
    for l in langs:
        x = L[l]
        lat = x.get("latency") or {}
        g = lambda k, q="p50": (f"{lat[k][q]:.2f}s" if k in lat else "–")  # noqa: E731
        md.append(f"| {l} | {g('asr')} | {g('wait')} | {g('correct')} | {g('mt')} | {g('e2e')} / {g('e2e', 'p95')} | "
                  f"{x.get('audio_stream_cues', '–')} | {('yes' if x.get('audio_stream_max_two_lines') else ('NO' if 'audio_stream_max_two_lines' in x else '–'))} | "
                  f"{(str(round(x['audio_stream_chrf_system'], 1)) if x.get('audio_stream_chrf_system') is not None else '–')} |")
    md.append(f"\nText-path stage timings (median): " + ", ".join(
        f"{l}: glossary {L[l]['t_correct_ms']:.1f} ms, MT {L[l]['t_mt_ms']:.0f} ms" for l in langs))
    if any("pipeline_cues" in L[l] for l in langs):
        md.append("\n## Live pipeline, all languages (scripted test-double recogniser)\n")
        md.append("| Lang | Subtitles | All cues <= 2 lines x 42 chars | chrF++ streaming | chrF++ whole utterances | Glossary p50 | MT p50 / p95 |")
        md.append("|---|---|---|---|---|---|---|")
        for l in langs:
            x = L[l]
            if "pipeline_cues" in x:
                md.append(f"| {l} | {x['pipeline_cues']} | {'yes' if x['pipeline_max_two_lines'] else 'NO'} | "
                          f"{x['pipeline_chrf_system']:.1f} | {x['chrf_system']:.1f} | {x['pipeline_correct_ms']:.1f} ms | "
                          f"{x['pipeline_mt_ms']:.0f} / {x['pipeline_mt_p95_ms']:.0f} ms |")
    ro = summary.get("rag_offline")
    if ro and summary.get("rag") is not ro and summary.get("rag", {}).get("mode") == "llm":
        md.append(f"\nOffline answerer (no LLM), same questions: accuracy {pct(ro['accuracy'])}, answerable "
                  f"{pct(ro['answer_accuracy'])}, abstention recall {pct(ro['abstain_recall'])}, "
                  f"false answers {pct(ro['false_answer_rate'])}.")
    if summary.get("rag"):
        r = summary["rag"]
        md.append(f"\n## Questions (RAG)\n\nMode: {r['mode']} ({r.get('llm_model') or 'no LLM'}). n={r['n']}. "
                  f"Accuracy {pct(r['accuracy'])}, answerable accuracy {pct(r['answer_accuracy'])}, "
                  f"abstention recall {pct(r['abstain_recall'])}, false answers {pct(r['false_answer_rate'])}, "
                  f"median latency {r['median_latency']:.2f}s.\n")
        md.append("| Lang | Question | As of | Expected | Got | Correct | Answer |")
        md.append("|---|---|---|---|---|---|---|")
        for row in r["rows"]:
            md.append(f"| {row['lang']} | {row['q']} | {row['as_of']}s | {row['expect']} | {row['got']} | "
                      f"{'yes' if row['correct'] else 'no'} | {row['answer'][:110].replace('|', '/')} |")
    rl = summary.get("rag_local")
    if rl:
        md.append(f"\n## Questions with a local LLM (Ollama {rl.get('llm_model')})\n\n{rl['llm_answers']} of {rl['n']} "
                  f"answered by the local model. Accuracy {pct(rl['accuracy'])}, answerable accuracy "
                  f"{pct(rl['answer_accuracy'])}, abstention recall {pct(rl['abstain_recall'])}, false answers "
                  f"{pct(rl['false_answer_rate'])}, median latency {rl['median_latency']:.1f}s.\n")
        md.append("| Lang | Question | As of | Expected | Got | Correct | Answer |")
        md.append("|---|---|---|---|---|---|---|")
        for row in rl["rows"]:
            md.append(f"| {row['lang']} | {row['q']} | {row['as_of']}s | {row['expect']} | {row['got']} | "
                      f"{'yes' if row['correct'] else 'no'} | {row['answer'][:110].replace('|', '/')} |")
    return md


def eval_pipeline(script: dict, speed: float = 4.0) -> dict:
    """Stream a scripted match through the real live session with the scripted
    test-double recogniser (no Whisper): exercises LocalAgreement, audio-time
    chunking, correction, MT, layout and events for every language."""
    import os

    import numpy as np

    path = script["_path"]
    os.environ["TL_FAKE_ASR"] = str(path)
    try:
        dur = max(u["t"] + u.get("dur", 4) for u in script["utterances"]) + 3
        audio = np.zeros(int(dur * 16000), dtype=np.float32)
        timing = [{"start": u["t"], "end": u["t"] + u.get("dur", 4)} for u in script["utterances"]]
        res = stream_audio(script, audio, timing, [u["en"] for u in script["utterances"]], speed)
    finally:
        os.environ.pop("TL_FAKE_ASR", None)
    lat = res.pop("latency", {})
    return {"pipeline_" + k: v for k, v in res.items()} | {
        "pipeline_correct_ms": round(1000 * lat.get("correct", {}).get("p50", 0), 2),
        "pipeline_mt_ms": round(1000 * lat.get("mt", {}).get("p50", 0), 1),
        "pipeline_mt_p95_ms": round(1000 * lat.get("mt", {}).get("p95", 0), 1)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", action="store_true")
    ap.add_argument("--audio", action="store_true")
    ap.add_argument("--rag", action="store_true")
    ap.add_argument("--pipeline", action="store_true", help="stream all languages through the live session (test-double ASR)")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--no-stream", action="store_true")
    ap.add_argument("--stream-only", action="store_true", help="audio mode: only the real-time streaming pass")
    ap.add_argument("--speed", type=float, default=1.0, help="audio feed speed for streaming (1.0 = real time)")
    ap.add_argument("--langs", nargs="*")
    ap.add_argument("--split", choices=["dev", "test", "both"], default="both")
    ap.add_argument("--llm", choices=["auto", "gemini", "ollama"], default=None,
                    help="Q&A backend. 'ollama' stores its results separately (rag_local), next to the Gemini ones")
    args = ap.parse_args()
    if args.llm:
        from touchline.config import settings as _s
        from touchline.rag import llm as _llm_mod
        _s.llm_provider = args.llm
        _llm_mod._llm = None
    if not (args.text or args.audio or args.rag or args.pipeline or args.all):
        args.text = args.rag = True
    scripts = load_scripts(args.langs)
    for p, s in scripts:
        s["_path"] = str(p)
    prev = RESULTS / "summary.json"
    summary = json.loads(prev.read_text(encoding="utf-8")) if prev.exists() else {}
    summary.setdefault("splits", {})
    from touchline.config import settings
    summary["generated"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    summary["asr_model"] = settings.asr_model
    summary["data_note"] = ("10 scripted matches, 2 per language: a dev set used while building the glossary and a "
                            "held-out test set written afterwards. Text mode uses simulated recognition errors; "
                            "audio mode uses TTS renderings mixed with synthetic crowd noise.")
    splits = ["dev", "test"] if args.split == "both" else [args.split]
    for split in splits:
        part = [(p, s) for p, s in scripts if s.get("split", "dev") == split]
        S = summary["splits"].setdefault(split, {"languages": {}})
        for path, script in part:
            L = S["languages"].setdefault(script["lang"], {})
            if args.text or args.all:
                print(f"[text:{split}] {path.name}")
                L.update(eval_text(script))
            if args.pipeline or args.all:
                print(f"[pipeline:{split}] {path.name}")
                L.update(eval_pipeline(script, speed=max(args.speed, 4.0)))
            if args.audio or args.all:
                print(f"[audio:{split}] {path.name}")
                a = eval_audio(path, script, stream=not args.no_stream, speed=args.speed,
                               offline=not args.stream_only)
                if a:
                    L.update(a)
        if (args.rag or args.all) and part and args.llm == "ollama":
            from touchline.rag.llm import get_llm
            if not get_llm().available:
                raise SystemExit(f"Ollama is not running or {settings.ollama_model} is not pulled")
            print(f"[rag:{split}] local LLM ({get_llm().model_in_use}) ...")
            S["rag_local"] = eval_rag(part, use_llm=True)
        elif (args.rag or args.all) and part:
            print(f"[rag:{split}] answering questions ...")
            S["rag_offline"] = eval_rag(part, use_llm=False)
            from touchline.rag.llm import get_llm
            if get_llm().available:
                print(f"[rag:{split}] LLM mode ({get_llm().provider} {get_llm().model_in_use}) ...")
                S["rag"] = eval_rag(part, use_llm=True)
            else:
                S["rag"] = S["rag_offline"]
    # the UI's headline = held-out test split
    head = summary["splits"].get("test") or summary["splits"].get("dev") or {}
    summary["languages"], summary["rag"] = head.get("languages", {}), head.get("rag")
    summary["rag_local"] = head.get("rag_local")
    summary["split_shown"] = "test" if "test" in summary["splits"] else "dev"
    for p, s in scripts:
        s.pop("_path", None)
    prev.write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    write_tables(summary)
    print((RESULTS / "tables.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
