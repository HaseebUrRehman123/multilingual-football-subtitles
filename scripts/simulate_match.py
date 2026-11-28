"""Feed a scripted commentary transcript through the real pipeline (corrector ->
protected MT -> store -> events -> embeddings), skipping only speech
recognition. Used for demos, UI testing and the text-only RAG evaluation.

  python scripts/simulate_match.py eval/data/scripts/es_clasico.json
  python scripts/simulate_match.py eval/data/scripts/es_clasico.json --match <id>   # append to a match
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from touchline.glossary.slang import glossary_for_match  # noqa: E402
from touchline.pipeline.processor import ChunkProcessor  # noqa: E402
from touchline.pipeline.segmenter import layout  # noqa: E402
from touchline.pipeline.session import match_lexicon  # noqa: E402
from touchline.rag.events import EventTracker  # noqa: E402
from touchline.store.db import Store, get_store  # noqa: E402


def load_script(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def create_match_from_script(store: Store, script: dict) -> str:
    setup = script.get("setup")
    if setup is None:
        from touchline.setup.parse import setup_from_builtin
        setup = setup_from_builtin(script["teams"], script.get("referee"))
    mid = store.create_match(script["lang"], setup["home"]["name"], setup["away"]["name"], setup,
                             script.get("title", ""))
    store.update_match(mid, source="file", kickoff=script.get("kickoff"))
    return mid


def simulate(store: Store, mid: str, script: dict, field: str = "asr", embed: bool = True,
             upto: float | None = None, quiet: bool = False, llm_events: bool = False) -> list[dict]:
    """field: which source text to feed ('asr' = simulated noisy ASR, 'src' = clean reference)."""
    m = store.get_match(mid)
    lex = match_lexicon(m)
    proc = ChunkProcessor(m["lang"], lex, glossary_for_match(m["lang"], (m.get("setup") or {}).get("terms")))
    tracker = EventTracker(store, mid, lex)
    emb = None
    if embed:
        try:
            from touchline.rag.retriever import Embedder
            emb = Embedder.get()
        except Exception as e:  # pragma: no cover
            print("embeddings unavailable:", e)
    out = []
    for u in script["utterances"]:
        if upto is not None and u["t"] > upto:
            break
        text = u.get(field) or u["src"]
        res = proc.process(text.split())
        cues = layout(res.en)
        sid = store.add_segment(mid, u["t"], u["t"] + u.get("dur", 4.0), res.src_raw, res.src, res.en, res.pieces,
                                cues, {"simulated": True})
        if emb is not None:
            store.set_embedding(sid, emb.embed([res.en])[0])
        seg = store.segment(sid)
        tracker.on_segment(seg)
        out.append({"t": u["t"], "src": res.src, "en": res.en})
        if not quiet:
            print(f"[{u['t']:6.1f}] {res.en}")
    if llm_events:
        tracker._llm_pass()  # Gemini's batched event check, run synchronously (a live session runs it in the background)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("script")
    ap.add_argument("--match")
    ap.add_argument("--field", default="asr", choices=["asr", "src"])
    args = ap.parse_args()
    store = get_store()
    script = load_script(Path(args.script))
    mid = args.match or create_match_from_script(store, script)
    simulate(store, mid, script, args.field)
    print(f"\nmatch id: {mid}  ->  http://127.0.0.1:8000/#/match/{mid}")


if __name__ == "__main__":
    main()
