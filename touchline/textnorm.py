"""Text normalisation shared by the name corrector and the evaluation (WER).

Arabic needs special care: diacritics (tashkeel), tatweel, alef/ya/ta-marbuta
variants and single-letter proclitics (و ف ب ل ك) are all common sources of
spurious mismatches between ASR output and references."""
from __future__ import annotations

import re
import unicodedata

_AR_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭ]")
_TATWEEL = "ـ"
_PUNCT = re.compile(r"[^\w\s']", re.UNICODE)
_WS = re.compile(r"\s+")
ARABIC_CHARS = re.compile(r"[؀-ۿ]")
AR_PROCLITICS = ("و", "ف", "ب", "ل", "ك")


def is_arabic(text: str) -> bool:
    return bool(ARABIC_CHARS.search(text))


def normalize_arabic(text: str) -> str:
    text = _AR_DIACRITICS.sub("", text).replace(_TATWEEL, "")
    text = re.sub("[إأآٱ]", "ا", text)
    text = text.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    # Arabic-Indic digits -> ASCII
    text = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    return text


_NON_DECOMPOSING = str.maketrans({"ı": "i", "İ": "I", "ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "đ": "d", "Đ": "D",
                                  "ß": "ss", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "þ": "th"})


def strip_accents(text: str) -> str:
    text = text.translate(_NON_DECOMPOSING)  # letters NFKD does not split (Yıldız, Højbjerg)
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def norm_token(tok: str, lang: str) -> str:
    """Lower-case, accent/diacritic-free, punctuation-free form of one token."""
    t = tok.lower().strip()
    if lang == "ar" or is_arabic(t):
        t = normalize_arabic(t)
    else:
        t = strip_accents(t)
    t = _PUNCT.sub("", t).replace("'", "")
    return t


NUMBER_WORDS = {
    "de": "null eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf".split(),
    "es": "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce".split(),
    "fr": "zéro un deux trois quatre cinq six sept huit neuf dix onze douze".split(),
    "it": "zero uno due tre quattro cinque sei sette otto nove dieci undici dodici".split(),
    "ar": "صفر واحد اثنين ثلاثه اربعه خمسه سته سبعه ثمانيه تسعه عشره".split(),
}
SCORE_SEP = {"de": "zu", "es": "a", "fr": "à", "it": "a", "ar": ""}


def spell_numbers(t: str, lang: str) -> str:
    """'1:0' / '2-1' / '3' -> number words, so WER does not count digits vs words
    ('eins zu null' vs '1 zu 0') as recognition errors. Applied to both sides."""
    words = NUMBER_WORDS.get(lang)
    if not words:
        return t
    sep = SCORE_SEP.get(lang, "")
    t = re.sub(r"(\d+)\s*[:\-–]\s*(\d+)", lambda m: f"{m.group(1)} {sep} {m.group(2)}", t)
    return re.sub(r"\b\d+\b", lambda m: words[int(m.group(0))] if int(m.group(0)) < len(words) else m.group(0), t)


def normalize_for_wer(text: str, lang: str) -> str:
    """Normalisation applied to both reference and hypothesis before WER."""
    t = text.lower()
    if lang == "ar":
        t = normalize_arabic(t)
    t = spell_numbers(t, lang)
    if lang == "ar":
        t = t.replace("اتنين", "اثنين")  # Egyptian spelling of "two"
    t = t.replace("’", "'")
    t = re.sub(r"[-–—]", " ", t)
    t = _PUNCT.sub(" ", t)
    t = _WS.sub(" ", t).strip()
    return t


def tokens(text: str) -> list[str]:
    return [t for t in _WS.split(text.strip()) if t]
