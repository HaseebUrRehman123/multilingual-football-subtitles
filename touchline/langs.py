"""The five supported commentary languages and their per-language resources."""
from __future__ import annotations

LANGS: dict[str, dict] = {
    "es": {"name": "Spanish", "native": "Español", "mt": "Helsinki-NLP/opus-mt-es-en", "rtl": False},
    "fr": {"name": "French", "native": "Français", "mt": "Helsinki-NLP/opus-mt-fr-en", "rtl": False},
    "de": {"name": "German", "native": "Deutsch", "mt": "Helsinki-NLP/opus-mt-de-en", "rtl": False},
    "it": {"name": "Italian", "native": "Italiano", "mt": "Helsinki-NLP/opus-mt-it-en", "rtl": False},
    "ar": {"name": "Arabic", "native": "العربية", "mt": "Helsinki-NLP/opus-mt-ar-en", "rtl": True},
}

# Sentence-final punctuation per script (used by the chunker).
SENT_END = set(".!?…؟")
CLAUSE_END = set(",;:،؛")


def mt_dir_name(lang: str) -> str:
    return LANGS[lang]["mt"].split("/")[-1] + "-ct2"
