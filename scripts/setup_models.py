"""Download every local model the app needs (run once, ~1.2 GB for the defaults).

  python scripts/setup_models.py                      # whisper small + base, 5 MT models, embeddings
  python scripts/setup_models.py --asr base small medium large-v3-turbo

Notes
* MT: Helsinki-NLP OPUS-MT models, pre-converted to CTranslate2 (gaudi/*-ctranslate2,
  identical weights). We use the pre-converted copies because PyTorch - needed
  to convert them ourselves - is blocked by Windows Application Control on the
  development machine. CTranslate2 quantises them to int8 when loading.
* Embeddings: BAAI bge-small-en-v1.5 (ONNX, int8) for transcript retrieval.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from huggingface_hub import snapshot_download  # noqa: E402

from touchline.config import MODELS_DIR  # noqa: E402
from touchline.langs import LANGS, mt_dir_name  # noqa: E402

MT_REPOS = {lang: f"gaudi/{LANGS[lang]['mt'].split('/')[-1]}-ctranslate2" for lang in LANGS}
EMB_REPO = "Xenova/bge-small-en-v1.5"


def fetch_mt(lang: str) -> None:
    out = MODELS_DIR / "mt" / mt_dir_name(lang)
    if (out / "model.bin").exists():
        print(f"[mt] {lang}: ok"); return
    print(f"[mt] {lang}: downloading {MT_REPOS[lang]} ...")
    snapshot_download(MT_REPOS[lang], local_dir=str(out))
    print(f"[mt] {lang}: done")


def fetch_asr(size: str) -> None:
    from faster_whisper import WhisperModel

    print(f"[asr] whisper {size}: downloading/loading ...")
    WhisperModel(size, device="cpu", compute_type="int8", download_root=str(MODELS_DIR / "asr"))
    print(f"[asr] whisper {size}: ok")


def fetch_embeddings() -> None:
    out = MODELS_DIR / "emb" / "bge-small-en-v1.5"
    if not (out / "onnx" / "model_quantized.onnx").exists():
        print("[emb] downloading bge-small-en-v1.5 (onnx) ...")
        snapshot_download(EMB_REPO, local_dir=str(out),
                          allow_patterns=["onnx/model_quantized.onnx", "tokenizer.json", "*.json"])
    print("[emb] ok")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asr", nargs="*", default=["small", "base"])
    ap.add_argument("--langs", nargs="*", default=list(LANGS))
    args = ap.parse_args()
    (MODELS_DIR / "mt").mkdir(parents=True, exist_ok=True)
    for lang in args.langs:
        fetch_mt(lang)
    fetch_embeddings()
    for size in args.asr:
        fetch_asr(size)


if __name__ == "__main__":
    main()
