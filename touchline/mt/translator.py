"""Local machine translation (source -> English) for the fast subtitle path.

Default backend: Helsinki-NLP OPUS-MT Marian models converted to CTranslate2
int8 (~75M params each, tens of ms per chunk on a laptop CPU). No network call
ever happens here, so subtitles never wait on an API.
"""
from __future__ import annotations

import logging
import threading
import time

from ..config import MODELS_DIR, settings
from ..langs import LANGS, mt_dir_name

log = logging.getLogger("touchline.mt")


class MarianCT2:
    def __init__(self, lang: str, model_dir=None):
        import ctranslate2
        from transformers import MarianTokenizer

        path = model_dir or (MODELS_DIR / "mt" / mt_dir_name(lang))
        if not (path / "model.bin").exists():
            raise FileNotFoundError(
                f"MT model for '{lang}' not found at {path}. Run: python scripts/setup_models.py")
        t0 = time.perf_counter()
        self.lang = lang
        self.translator = ctranslate2.Translator(
            str(path), device="cpu", compute_type="int8",
            inter_threads=1, intra_threads=settings.mt_threads)
        self.tok = MarianTokenizer.from_pretrained(str(path))
        self.lock = threading.Lock()
        log.info("MT %s loaded in %.1fs", lang, time.perf_counter() - t0)

    def translate(self, texts: list[str], beam_size: int = 2) -> list[str]:
        if not texts:
            return []
        src = [self.tok.convert_ids_to_tokens(self.tok.encode(t)) for t in texts]
        with self.lock:
            res = self.translator.translate_batch(
                src, beam_size=beam_size, max_decoding_length=256,
                repetition_penalty=1.15, no_repeat_ngram_size=4)
        out = []
        for r in res:
            ids = self.tok.convert_tokens_to_ids(r.hypotheses[0])
            out.append(self.tok.decode(ids, skip_special_tokens=True).strip())
        return out


_cache: dict[str, MarianCT2] = {}
_guard = threading.Lock()


def get_translator(lang: str) -> MarianCT2:
    if lang not in LANGS:
        raise ValueError(f"unsupported language {lang}")
    with _guard:
        if lang not in _cache:
            _cache[lang] = MarianCT2(lang)
        return _cache[lang]
