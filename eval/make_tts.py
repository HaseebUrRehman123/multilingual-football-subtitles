"""Render the scripted test matches to audio for the speech-recognition evaluation.

  python eval/make_tts.py            # all scripts  (needs internet: Microsoft Edge neural TTS)
  python eval/make_tts.py --langs ar

For each eval/data/scripts/<name>.json this writes
  eval/data/audio/<name>.wav          16 kHz mono: commentary + synthetic crowd noise
  eval/data/audio/<name>.timing.json  actual start/end of every utterance in the file

Honesty note for the report: TTS speech is cleaner and more regular than a real
commentator, so WER on these files is a lower bound. The crowd bed is synthetic
(filtered noise with swells on goals), mixed at ~12 dB SNR. Replace or extend
with real clips you have the right to use: drop <name>.wav + <name>.timing.json
next to a script JSON with the same name and the harness picks it up.
"""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SCRIPTS = ROOT / "eval" / "data" / "scripts"
AUDIO = ROOT / "eval" / "data" / "audio"
VOICES = {"es": "es-ES-AlvaroNeural", "fr": "fr-FR-HenriNeural", "de": "de-DE-ConradNeural",
          "it": "it-IT-DiegoNeural", "ar": "ar-SA-HamedNeural", "ar-egy": "ar-EG-ShakirNeural"}
SR = 16000


async def tts(text: str, voice: str, rate: str) -> np.ndarray:
    import av
    import edge_tts

    buf = io.BytesIO()
    async for chunk in edge_tts.Communicate(text, voice, rate=rate).stream():
        if chunk["type"] == "audio":
            buf.write(chunk["data"])
    buf.seek(0)
    container = av.open(buf)
    resampler = av.AudioResampler(format="flt", layout="mono", rate=SR)
    out = []
    for frame in container.decode(audio=0):
        for f in resampler.resample(frame):
            out.append(f.to_ndarray().reshape(-1))
    return np.concatenate(out).astype(np.float32)


def crowd(n: int, rng: np.random.Generator, swells: list[float]) -> np.ndarray:
    """Synthetic stadium bed: band-limited noise with slow modulation + roars."""
    x = rng.normal(0, 1, n).astype(np.float32)
    k = np.ones(25, dtype=np.float32) / 25  # crude low-pass
    x = np.convolve(x, k, mode="same")
    t = np.arange(n) / SR
    env = 0.6 + 0.25 * np.sin(2 * np.pi * 0.07 * t) + 0.15 * np.sin(2 * np.pi * 0.31 * t + 1)
    for s in swells:
        env += 1.4 * np.exp(-((t - s - 1.5) ** 2) / 4.0) * (t > s)
    return x * env


async def render(path: Path) -> None:
    script = json.loads(path.read_text(encoding="utf-8"))
    lang = script["lang"]
    rng = np.random.default_rng(42)
    clips, timing, cursor = [], [], 0.0
    for u in script["utterances"]:
        voice = VOICES["ar-egy"] if lang == "ar" and u.get("variety") == "egy" else VOICES[lang]
        excited = any(k in u["src"].lower() for k in ("gol", "goal", "tor", "but", "هدف", "جو"))
        speech = await tts(u["src"], voice, "+18%" if excited else "+8%")
        start = max(u["t"], cursor + 0.4)
        clips.append((start, speech))
        cursor = start + len(speech) / SR
        timing.append({"start": round(start, 3), "end": round(cursor, 3)})
        print(f"  {start:6.1f}s  {u['src'][:60]}")
    total = int((cursor + 2.0) * SR)
    voice_track = np.zeros(total, dtype=np.float32)
    for start, sp in clips:
        i = int(start * SR)
        voice_track[i:i + len(sp)] += sp
    swells = [t["start"] for t, u in zip(timing, script["utterances"])
              if any(k in u["en"].lower() for k in ("goal!", "goal for", "goal from"))]
    bed = crowd(total, rng, swells)
    p_voice = np.mean(voice_track[voice_track != 0] ** 2) if np.any(voice_track) else 1.0
    bed *= np.sqrt(p_voice / (np.mean(bed ** 2) * 10 ** (12 / 10)))  # ~12 dB SNR
    mix = voice_track + bed
    mix /= max(1.0, np.abs(mix).max() / 0.95)
    import soundfile as sf

    AUDIO.mkdir(parents=True, exist_ok=True)
    sf.write(str(AUDIO / f"{path.stem}.wav"), mix, SR)
    (AUDIO / f"{path.stem}.timing.json").write_text(json.dumps(timing, indent=1), encoding="utf-8")
    print(f"  -> {path.stem}.wav ({total / SR:.0f}s)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--langs", nargs="*")
    args = ap.parse_args()
    for p in sorted(SCRIPTS.glob("*.json")):
        s = json.loads(p.read_text(encoding="utf-8"))
        if args.langs and s["lang"] not in args.langs:
            continue
        print(p.name)
        asyncio.run(render(p))


if __name__ == "__main__":
    main()
