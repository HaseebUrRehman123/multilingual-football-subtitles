"""Metrics: WER/CER (jiwer), chrF++/BLEU (sacrebleu), name accuracy."""
from __future__ import annotations

import sys
import types
import unicodedata

# sacrebleu imports lxml only for its dataset downloaders; lxml's binary is
# blocked by Windows Application Control on the dev machine -> stub it.
if "lxml" not in sys.modules:
    try:
        import lxml.etree  # noqa: F401
    except Exception:
        _lx = types.ModuleType("lxml")
        _lx.etree = types.ModuleType("lxml.etree")
        sys.modules["lxml"], sys.modules["lxml.etree"] = _lx, _lx.etree

import jiwer  # noqa: E402
from sacrebleu.metrics import BLEU, CHRF  # noqa: E402

from touchline.textnorm import normalize_arabic, normalize_for_wer  # noqa: E402

_chrf = CHRF(word_order=2)  # chrF++
_bleu = BLEU()


def wer(refs: list[str], hyps: list[str], lang: str) -> float:
    r = [normalize_for_wer(x, lang) for x in refs]
    h = [normalize_for_wer(x, lang) for x in hyps]
    pairs = [(a, b) for a, b in zip(r, h) if a]
    return jiwer.wer([a for a, _ in pairs], [b for _, b in pairs])


def cer(refs: list[str], hyps: list[str], lang: str) -> float:
    r = [normalize_for_wer(x, lang) for x in refs]
    h = [normalize_for_wer(x, lang) for x in hyps]
    pairs = [(a, b) for a, b in zip(r, h) if a]
    return jiwer.cer([a for a, _ in pairs], [b for _, b in pairs])


def chrf(hyps: list[str], refs: list[str]) -> float:
    return _chrf.corpus_score(hyps, [refs]).score


def bleu(hyps: list[str], refs: list[str]) -> float:
    return _bleu.corpus_score(hyps, [refs]).score


def _fold(s: str, lang: str) -> str:
    s = unicodedata.normalize("NFC", s.lower())
    return normalize_arabic(s) if lang == "ar" else s


def spelled(text: str, forms: list[str], lang: str) -> bool:
    """Is any correct spelling of the name present (accent-sensitive for Latin)?"""
    t = _fold(text, lang)
    fs = [_fold(f, lang) for f in forms if f]
    if lang == "ar":  # ل + ال contracts to لل: "للزمالك" is a correct spelling of "الزمالك"
        fs += ["ل" + f[1:] for f in fs if f.startswith("ال")]
    return any(f in t for f in fs)
