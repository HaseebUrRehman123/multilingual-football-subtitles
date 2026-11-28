"""Speed/accuracy sweep for live streaming on this CPU.

Streams rendered clips in real time through the live session with different
Whisper sizes and audio-buffer lengths, and reports end-to-end delay,
the ASR share of it, and the quality of what was streamed.

  python scripts/latency_sweep.py                       # default configs, held-out es + ar
  python scripts/latency_sweep.py --clips test_es_madrid_bayern test_ar_riyadh_derby
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import soundfile as sf  # noqa: E402

from eval.run import AUDIO, RESULTS, SCRIPTS, stream_audio  # noqa: E402
from touchline.config import settings  # noqa: E402

CONFIGS = [  # (model, buffer trim seconds, max lag seconds before committing after one pass)
    ("small", 12.0, 4.0),
    ("base", 12.0, 4.0),
    ("tiny", 12.0, 4.0),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", nargs="*", default=["test_es_madrid_bayern", "test_ar_riyadh_derby"])
    args = ap.parse_args()
    out = []
    for clip in args.clips:
        script = json.loads((SCRIPTS / f"{clip}.json").read_text(encoding="utf-8"))
        audio, sr = sf.read(str(AUDIO / f"{clip}.wav"), dtype="float32")
        timing = json.loads((AUDIO / f"{clip}.timing.json").read_text(encoding="utf-8"))
        refs_en = [u["en"] for u in script["utterances"]]
        for model, trim, max_lag in CONFIGS:
            settings.asr_model, settings.asr_buffer_trim_s, settings.asr_max_lag_s = model, trim, max_lag
            r = stream_audio(script, audio, timing, refs_en, speed=1.0)
            lat = r["latency"]
            row = {"clip": clip, "lang": script["lang"], "model": model, "trim_s": trim, "max_lag_s": max_lag,
                   "e2e_p50": lat.get("e2e", {}).get("p50"), "e2e_p95": lat.get("e2e", {}).get("p95"),
                   "asr_p50": lat.get("asr", {}).get("p50"), "wait_p50": lat.get("wait", {}).get("p50"),
                   "chrf_stream": round(r["chrf_system"], 1), "cues": r["cues"],
                   "max_two_lines": r["max_two_lines"]}
            row["wer_streamed"] = round(r["wer_streamed"], 3)
            out.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    (RESULTS / "latency_sweep_bounded.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
