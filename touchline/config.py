"""Central configuration. Values come from environment variables or a `.env` file
in the project root (KEY=VALUE per line). Nothing here is required for the
subtitle fast path; only the Gemini key is needed for the Q&A slow path."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "models"
DATA_DIR = ROOT / "data"
WEB_DIR = ROOT / "web"
GLOSSARY_DIR = Path(__file__).resolve().parent / "glossary" / "data"


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key, val = key.strip(), val.strip().strip('"').strip("'")
        os.environ.setdefault(key, val)


_load_dotenv(ROOT / ".env")


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass
class Settings:
    # --- speech recognition (local, CPU) ---
    asr_model: str = field(default_factory=lambda: _env("TL_ASR_MODEL", "small"))
    asr_compute_type: str = field(default_factory=lambda: _env("TL_ASR_COMPUTE", "int8"))
    asr_threads: int = field(default_factory=lambda: int(_env("TL_ASR_THREADS", "4")))
    asr_min_chunk_s: float = field(default_factory=lambda: float(_env("TL_ASR_MIN_CHUNK", "1.0")))
    asr_buffer_trim_s: float = field(default_factory=lambda: float(_env("TL_ASR_TRIM", "12")))
    # bounded lag: commit after one pass once the recogniser is this far behind (0 = off)
    asr_max_lag_s: float = field(default_factory=lambda: float(_env("TL_ASR_MAX_LAG", "4.0")))
    # switch to a smaller local Whisper when a non-Arabic session keeps falling behind real time
    asr_auto_downgrade: bool = field(default_factory=lambda: _env("TL_ASR_AUTO_DOWNGRADE", "1") == "1")
    asr_use_hotwords: bool = field(default_factory=lambda: _env("TL_ASR_HOTWORDS", "1") == "1")
    # --- translation (local, CTranslate2) ---
    mt_threads: int = field(default_factory=lambda: int(_env("TL_MT_THREADS", "2")))
    mt_name_strategy: str = field(default_factory=lambda: _env("TL_MT_NAMES", "auto"))
    # --- chunking / subtitles ---
    chunk_max_words: int = field(default_factory=lambda: int(_env("TL_CHUNK_MAX_WORDS", "14")))
    chunk_max_span_s: float = field(default_factory=lambda: float(_env("TL_CHUNK_MAX_SPAN", "5.0")))
    line_max_chars: int = 42
    # --- LLM (slow path only) ---
    gemini_api_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY", _env("GOOGLE_API_KEY", "")))
    gemini_model: str = field(default_factory=lambda: _env("GEMINI_MODEL", "gemini-3.5-flash"))
    # "auto": Gemini when a key is set, local Ollama when Gemini is missing or failing (quota, offline);
    # "gemini" / "ollama": only that one.
    llm_provider: str = field(default_factory=lambda: _env("TL_LLM", "auto").lower())
    ollama_host: str = field(default_factory=lambda: _env("TL_OLLAMA_HOST", "http://127.0.0.1:11434"))
    ollama_model: str = field(default_factory=lambda: _env("TL_OLLAMA_MODEL", "qwen3.5:4b"))
    ollama_threads: int = field(default_factory=lambda: int(_env("TL_OLLAMA_THREADS", "4")))
    ollama_timeout_s: float = field(default_factory=lambda: float(_env("TL_OLLAMA_TIMEOUT", "300")))
    # The background event check re-reads the whole transcript. A local model on a laptop CPU needs minutes
    # for that and competes with Whisper for the cores, so it is off for Ollama unless switched on here.
    local_llm_events: bool = field(default_factory=lambda: _env("TL_LOCAL_LLM_EVENTS", "0") == "1")
    # --- storage ---
    db_path: Path = field(default_factory=lambda: Path(_env("TL_DB", str(DATA_DIR / "touchline.db"))))
    host: str = field(default_factory=lambda: _env("TL_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(_env("TL_PORT", "8000")))

    @property
    def llm_available(self) -> bool:
        from .rag.llm import get_llm
        return get_llm().available


settings = Settings()
MODELS_DIR.mkdir(exist_ok=True)
DATA_DIR.mkdir(exist_ok=True)
