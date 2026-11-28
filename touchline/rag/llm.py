"""LLM clients over REST (httpx): Gemini (cloud) and Ollama (local), behind one router.

Used ONLY in the slow path (Q&A, setup-time name variants, event checking) -
never by the subtitle pipeline. The official `google-genai` SDK is not used
because its `pydantic_core` binary is blocked by Windows Application Control
on the development machine; the REST API is equivalent.
"""
from __future__ import annotations

import json
import logging
import time

import httpx

from ..config import settings

log = logging.getLogger("touchline.llm")
BASE = "https://generativelanguage.googleapis.com/v1beta/models"
# Tried in order after the configured model. Model names age out quickly (gemini-2.0/2.5-flash were
# withdrawn for new keys in 2026), so when every name fails the client asks the API which models
# exist and picks the newest Flash model.
FALLBACK_MODELS = ["gemini-3.5-flash", "gemini-flash-latest", "gemini-3.5-flash-lite", "gemini-flash-lite-latest"]
REQUEST_TIMEOUT_S = 30.0  # a stuck or overloaded model falls through to the next one


class LLMError(RuntimeError):
    pass


class Gemini:
    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = api_key or settings.gemini_api_key
        self.model = model or settings.gemini_model
        self.client = httpx.Client(timeout=httpx.Timeout(REQUEST_TIMEOUT_S, connect=10.0))
        self._working_model: str | None = None
        self._discovered: list[str] | None = None

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def _post(self, model: str, body: dict) -> dict:
        r = self.client.post(f"{BASE}/{model}:generateContent", json=body,
                             headers={"x-goog-api-key": self.api_key})
        if r.status_code >= 400:
            raise LLMError(f"{r.status_code}: {r.text[:300]}")
        return r.json()

    def discover(self) -> list[str]:
        """Flash models this key can use, newest version first (non-lite before lite)."""
        if self._discovered is not None:
            return self._discovered
        import re
        try:
            r = self.client.get(BASE, headers={"x-goog-api-key": self.api_key}, params={"pageSize": 200})
            names = [m["name"].split("/")[-1] for m in r.json().get("models", [])
                     if "generateContent" in m.get("supportedGenerationMethods", [])]
        except Exception:  # pragma: no cover - network
            names = []
        flash = [n for n in names if re.fullmatch(r"gemini-\d+(\.\d+)?-flash(-lite)?", n)]

        def key(n: str):
            v = float(re.search(r"\d+(\.\d+)?", n).group(0))
            return (n.endswith("lite"), -v)
        self._discovered = sorted(flash, key=key)
        return self._discovered

    def generate_json(self, system: str, prompt: str, schema: dict, temperature: float = 0.0,
                      max_tokens: int = 2048) -> dict:
        if not self.available:
            raise LLMError("No GEMINI_API_KEY configured")
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
                "responseMimeType": "application/json",
                "responseSchema": schema,
            },
        }
        tried: list[str] = []
        last_err: Exception | None = None
        for round_ in range(2):
            if round_ == 0:
                models = ([self._working_model] if self._working_model else []) + [self.model, *FALLBACK_MODELS]
            else:
                models = self.discover()[:4]
            for model in [m for m in dict.fromkeys(models) if m and m not in tried]:
                tried.append(model)
                for attempt in range(2):
                    try:
                        t0 = time.perf_counter()
                        data = self._post(model, body)
                        cand = (data.get("candidates") or [{}])[0]
                        if cand.get("finishReason") in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT"):
                            raise LLMError(f"blocked: {cand.get('finishReason')}")
                        text = "".join(p.get("text", "") for p in
                                       (cand.get("content") or {}).get("parts", []) if not p.get("thought"))
                        out = _parse_json(text)
                        self._working_model = model
                        log.info("gemini %s %.2fs", model, time.perf_counter() - t0)
                        return out
                    except LLMError as e:
                        last_err = e
                        msg = str(e)
                        if msg.startswith("400") and "responseSchema" in json.dumps(body) and (
                                "schema" in msg.lower() or "response_schema" in msg.lower()):
                            body = _without_schema(body, schema)  # describe the JSON in the prompt instead
                            continue
                        if msg.startswith("429") and "quota" in msg.lower():
                            raise LLMError("Gemini quota exhausted for this API key (429); try again later")
                        if msg.startswith("429") and attempt == 0:
                            time.sleep(1.5)
                            continue
                        if msg.startswith(("401", "403")):
                            raise
                        if msg.startswith("blocked"):
                            raise
                        break  # 404 / 400 / 5xx overload: next model
                    except (httpx.HTTPError, KeyError, IndexError, json.JSONDecodeError) as e:
                        last_err = e
                        break  # timeout or malformed reply: next model
                if self._working_model == model:
                    self._working_model = None  # it just failed; don't stick to it
        raise LLMError(f"Gemini request failed on {', '.join(tried)}: {last_err}")

    @property
    def model_in_use(self) -> str:
        return self._working_model or self.model


class Ollama:
    """Local LLM through Ollama's REST API (structured JSON output via `format`).

    Runs on this computer, so it works offline and has no quota, but on a laptop CPU it is far slower
    than Gemini and shares the cores with Whisper. It is still only used in the slow path."""
    provider = "Ollama"
    local = True

    def __init__(self, model: str | None = None, host: str | None = None):
        self.model = model or settings.ollama_model
        host = (host or settings.ollama_host).strip().rstrip("/")
        self.host = host if "://" in host else f"http://{host}"
        self.client = httpx.Client(timeout=httpx.Timeout(settings.ollama_timeout_s, connect=3.0))
        self._ok: bool | None = None
        self._checked = 0.0
        self._think_ok = True  # dropped after the first "does not support thinking" reply

    @property
    def available(self) -> bool:
        """The server answers and has the configured model pulled (checked at most every 30 s)."""
        if self._ok is None or time.time() - self._checked > 30:
            try:
                r = self.client.get(f"{self.host}/api/tags", timeout=3.0)
                names = {m["name"] for m in r.json().get("models", [])}
                self._ok = self.model in names or f"{self.model}:latest" in names
            except Exception:
                self._ok = False
            self._checked = time.time()
        return bool(self._ok)

    def generate_json(self, system: str, prompt: str, schema: dict, temperature: float = 0.0,
                      max_tokens: int = 2048) -> dict:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": prompt + "\n\nReply with only a JSON object."}],
            "format": _std_schema(schema),
            "stream": False,
            "keep_alive": "30m",
            "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": 8192,
                        **({"num_thread": settings.ollama_threads} if settings.ollama_threads > 0 else {})},
        }
        if self._think_ok:
            body["think"] = False  # thinking models (qwen3.x) would spend minutes reasoning on a CPU
        t0 = time.perf_counter()
        try:
            r = self.client.post(f"{self.host}/api/chat", json=body)
            if r.status_code == 400 and "think" in r.text.lower() and "think" in body:
                self._think_ok = False
                body.pop("think")
                r = self.client.post(f"{self.host}/api/chat", json=body)
        except httpx.HTTPError as e:
            self._ok = False
            raise LLMError(f"Ollama not reachable at {self.host}: {e}") from e
        if r.status_code >= 400:
            raise LLMError(f"Ollama {r.status_code}: {r.text[:300]}")
        try:
            out = _parse_json(r.json()["message"]["content"])
        except (KeyError, ValueError) as e:
            raise LLMError(f"Ollama returned malformed JSON: {e}") from e
        log.info("ollama %s %.2fs", self.model, time.perf_counter() - t0)
        return out

    @property
    def model_in_use(self) -> str:
        return self.model


class LLMRouter:
    """Picks the backend per `TL_LLM`: "gemini", "ollama", or "auto" (Gemini first; local Ollama when no key is
    set or Gemini fails, e.g. quota exhausted or no internet). After a Gemini failure it waits 5 minutes before
    trying Gemini again, so each question doesn't pay for a failing network call first."""
    COOLDOWN_S = 300.0

    def __init__(self, mode: str | None = None, api_key: str | None = None):
        self.mode = (mode or settings.llm_provider or "auto").lower()
        self.gemini = Gemini(api_key=api_key)
        self.ollama = Ollama()
        self._gemini_down_until = 0.0
        self._last = None

    def _order(self) -> list:
        if self.mode == "gemini":
            return [self.gemini]
        if self.mode == "ollama":
            return [self.ollama]
        order = []
        if self.gemini.available and time.time() >= self._gemini_down_until:
            order.append(self.gemini)
        order.append(self.ollama)
        return order

    def _usable(self) -> list:
        return [b for b in self._order() if b.available]

    @property
    def available(self) -> bool:
        return bool(self._usable())

    @property
    def backend(self):
        """The backend the next request will go to first (or the last one used)."""
        u = self._usable()
        return u[0] if u else (self._last or self._order()[0])

    @property
    def provider(self) -> str:
        return getattr(self.backend, "provider", "Gemini")

    @property
    def local(self) -> bool:
        return bool(getattr(self.backend, "local", False))

    @property
    def model_in_use(self) -> str:
        return (self._last or self.backend).model_in_use

    def generate_json(self, system: str, prompt: str, schema: dict, temperature: float = 0.0,
                      max_tokens: int = 2048) -> dict:
        errors = []
        for b in self._usable():
            try:
                out = b.generate_json(system, prompt, schema, temperature=temperature, max_tokens=max_tokens)
                self._last = b
                return out
            except LLMError as e:
                errors.append(f"{getattr(b, 'provider', 'Gemini')}: {e}")
                if b is self.gemini:
                    self._gemini_down_until = time.time() + self.COOLDOWN_S
        if not errors:
            raise LLMError("No LLM available: set a Gemini key or start Ollama with "
                           f"`ollama pull {settings.ollama_model}`")
        raise LLMError("; ".join(errors))


Gemini.provider = "Gemini"
Gemini.local = False


def _std_schema(schema):
    """Gemini's OpenAPI-style schema ("OBJECT", "STRING") as standard JSON Schema for Ollama."""
    if isinstance(schema, dict):
        return {k: (v.lower() if k == "type" and isinstance(v, str) else _std_schema(v)) for k, v in schema.items()}
    if isinstance(schema, list):
        return [_std_schema(x) for x in schema]
    return schema


def _parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):] if "{" in text else text
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        a, b = text.find("{"), text.rfind("}")
        if a >= 0 and b > a:
            return json.loads(text[a:b + 1])
        raise


def _without_schema(body: dict, schema: dict) -> dict:
    body = json.loads(json.dumps(body))
    body["generationConfig"].pop("responseSchema", None)
    hint = "\n\nReply with only a JSON object matching this schema:\n" + json.dumps(schema)
    body["contents"][0]["parts"][0]["text"] += hint
    return body


_llm: LLMRouter | None = None


def get_llm() -> LLMRouter:
    global _llm
    if _llm is None:
        _llm = LLMRouter()
    return _llm


def set_api_key(key: str) -> None:
    settings.gemini_api_key = key
    global _llm
    _llm = LLMRouter(api_key=key)
