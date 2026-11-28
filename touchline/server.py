"""Touchline web server: REST API + streaming WebSocket + static UI.

Run:  python -m touchline.server      (then open http://127.0.0.1:8000)
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import logging
import os
import struct
import threading
import time

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

from .config import MODELS_DIR, ROOT, WEB_DIR, settings
from .glossary.slang import load_glossary, parse_custom_terms
from .langs import LANGS, mt_dir_name
from .rag.events import fmt_t
from .rag.llm import get_llm, set_api_key
from .rag.qa import QA
from .setup.parse import all_names, builtin_teams, generate_aliases, parse_players, parse_upload
from .store.db import get_store

log = logging.getLogger("touchline")


class NoCacheStatic(StaticFiles):
    """Always revalidate the UI files, so an updated app never runs stale JS."""

    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "no-cache"
        return resp
store = get_store()
qa = QA(store)
SESSIONS: dict[str, object] = {}
ALIAS_JOBS: dict[str, str] = {}


def J(data, status: int = 200) -> JSONResponse:
    return JSONResponse(data, status_code=status)


def asr_models_available() -> list[str]:
    found = []
    for p in (MODELS_DIR / "asr").glob("models--*/snapshots/*/model.bin"):
        name = p.parts[-4].replace("models--", "").split("--")[-1].replace("faster-whisper-", "")
        found.append(name)
    return sorted(set(found))


# ---------------------------------------------------------------- status / settings
def _llm_status() -> dict:
    llm = get_llm()
    return {"available": llm.available, "model": llm.model_in_use, "provider": llm.provider, "local": llm.local,
            "mode": llm.mode, "gemini_key": llm.gemini.available,
            "ollama": {"ready": llm.ollama.available, "model": llm.ollama.model}}


async def status(request: Request):
    llm_info = await asyncio.to_thread(_llm_status)  # the Ollama check is a (short) network call
    return J({
        "langs": LANGS,
        "asr": {"model": "scripted test double" if os.environ.get("TL_FAKE_ASR") else settings.asr_model,
                "available": asr_models_available(),
                "ready": settings.asr_model in asr_models_available() or bool(os.environ.get("TL_FAKE_ASR"))},
        "mt": {l: (MODELS_DIR / "mt" / mt_dir_name(l) / "model.bin").exists() for l in LANGS},
        "embeddings": (MODELS_DIR / "emb" / "bge-small-en-v1.5" / "onnx" / "model_quantized.onnx").exists(),
        "llm": llm_info,
        "subtitle_path_uses_llm": False,
        "warm": WARM["done"],
    })


async def set_key(request: Request):
    body = await request.json()
    key = (body.get("key") or "").strip()
    if not key:
        return J({"error": "empty key"}, 400)
    set_api_key(key)
    if body.get("remember"):
        env = ROOT / ".env"
        lines = [l for l in (env.read_text(encoding="utf-8").splitlines() if env.exists() else [])
                 if not l.startswith("GEMINI_API_KEY=")]
        lines.append(f"GEMINI_API_KEY={key}")
        env.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return J({"ok": True})


async def test_key(request: Request):
    def run():
        try:
            g = get_llm().gemini  # this button tests the Gemini key, not the local fallback
            out = g.generate_json("Reply with JSON.", 'Return {"ok": true}.',
                                  {"type": "OBJECT", "properties": {"ok": {"type": "BOOLEAN"}},
                                   "required": ["ok"]})
            return {"ok": bool(out.get("ok")), "model": g.model_in_use}
        except Exception as e:
            return {"ok": False, "error": str(e)[:300]}
    return J(await asyncio.to_thread(run))


# ---------------------------------------------------------------- setup helpers
async def teams(request: Request):
    out = []
    for t in builtin_teams():
        out.append({**{k: v for k, v in t.items() if k != "players"},
                    "players": [{"number": p[0], "name": p[1], "position": p[2], "aliases": p[3] if len(p) > 3 else []}
                                for p in t["players"]]})
    return J(out)


async def parse_text(request: Request):
    body = await request.json()
    return J(parse_players(body.get("text", "")))


async def parse_file(request: Request):
    form = await request.form()
    f = form.get("file")
    if f is None:
        return J({"error": "no file"}, 400)
    data = await f.read()
    try:
        return J(parse_upload(f.filename or "lineup.txt", data))
    except Exception as e:
        return J({"error": f"Could not parse file: {e}"}, 400)


async def glossary(request: Request):
    lang = request.path_params["lang"]
    if lang not in LANGS:
        return J({"error": "unknown language"}, 404)
    g = load_glossary(lang)
    return J([{"terms": e.terms, "en": e.en, "cat": e.cat, "note": e.note} for e in g.entries])


# ---------------------------------------------------------------- matches
def _alias_job(mid: str) -> None:
    m = store.get_match(mid)
    if not m:
        return
    ALIAS_JOBS[mid] = "running"
    try:
        aliases = generate_aliases(store, m["lang"], all_names(m["setup"]))
        setup = m["setup"]
        setup["_aliases"] = aliases
        setup["_alias_status"] = "ready" if get_llm().available else "offline"
        store.update_match(mid, setup=setup)
        ALIAS_JOBS[mid] = setup["_alias_status"]
    except Exception as e:  # pragma: no cover
        log.warning("alias job failed: %s", e)
        ALIAS_JOBS[mid] = "failed"


def _clean_setup(body: dict) -> dict:
    setup = {}
    for side in ("home", "away"):
        t = body.get(side) or {}
        players = []
        for p in t.get("players") or []:
            name = (p.get("name") or "").strip()
            if not name:
                continue
            num = p.get("number")
            try:
                num = int(num) if num not in (None, "") else None
            except (TypeError, ValueError):
                num = None
            players.append({"name": name, "number": num, "position": p.get("position") or None,
                            "bench": bool(p.get("bench")),
                            "aliases": [a.strip() for a in (p.get("aliases") or []) if a and a.strip()]})
        setup[side] = {"name": (t.get("name") or side.capitalize()).strip(), "short": t.get("short"),
                       "aliases": [a for a in (t.get("aliases") or []) if a],
                       "color": t.get("color"), "accent": t.get("accent"),
                       "coach": (t.get("coach") or "").strip() or None, "players": players}
    setup["referee"] = (body.get("referee") or "").strip() or None
    setup["competition"] = (body.get("competition") or "").strip() or None
    setup["terms"] = parse_custom_terms(body.get("terms") or [])
    return setup


async def create_match(request: Request):
    body = await request.json()
    lang = body.get("lang")
    if lang not in LANGS:
        return J({"error": "Choose one of: " + ", ".join(LANGS)}, 400)
    setup = _clean_setup(body)
    setup["_alias_status"] = "pending" if get_llm().available else "offline"
    mid = store.create_match(lang, setup["home"]["name"], setup["away"]["name"], setup, body.get("title") or "")
    store.update_match(mid, source=body.get("source"))
    threading.Thread(target=_alias_job, args=(mid,), daemon=True).start()
    return J(_match_view(mid))


def _match_view(mid: str) -> dict | None:
    m = store.get_match(mid)
    if not m:
        return None
    from .pipeline.session import match_lexicon
    lex = match_lexicon(m)
    m["alias_status"] = ALIAS_JOBS.get(mid, m["setup"].get("_alias_status", "offline"))
    m["lexicon"] = {"entities": len(lex.entities), "variants": len(lex.variants), "hotwords": lex.hotwords(),
                    "glossary": len(load_glossary(m["lang"]).entries), "custom_terms": len(m["setup"].get("terms") or [])}
    m["live"] = mid in SESSIONS
    return m


async def list_matches(request: Request):
    return J(store.list_matches())


async def get_match(request: Request):
    m = _match_view(request.path_params["mid"])
    return J(m) if m else J({"error": "not found"}, 404)


async def update_match(request: Request):
    mid = request.path_params["mid"]
    m = store.get_match(mid)
    if not m:
        return J({"error": "not found"}, 404)
    body = await request.json()
    setup = _clean_setup(body)
    setup["_aliases"] = m["setup"].get("_aliases", {})
    setup["_alias_status"] = "pending" if get_llm().available else "offline"
    store.update_match(mid, setup=setup, home=setup["home"]["name"], away=setup["away"]["name"],
                       title=body.get("title") or f"{setup['home']['name']} vs {setup['away']['name']}")
    threading.Thread(target=_alias_job, args=(mid,), daemon=True).start()
    return J(_match_view(mid))


async def delete_match(request: Request):
    store.delete_match(request.path_params["mid"])
    return J({"ok": True})


async def reset_match(request: Request):
    store.clear_transcript(request.path_params["mid"])
    store.update_match(request.path_params["mid"], stream_pos=0, kickoff=None)
    return J({"ok": True})


async def kickoff(request: Request):
    body = await request.json()
    store.update_match(request.path_params["mid"], kickoff=float(body.get("t", 0)))
    return J({"ok": True})


async def transcript(request: Request):
    mid = request.path_params["mid"]
    return J({"segments": store.segments(mid), "events": store.events(mid)})


async def events(request: Request):
    return J(store.events(request.path_params["mid"]))


async def ask(request: Request):
    mid = request.path_params["mid"]
    m = store.get_match(mid)
    if not m:
        return J({"error": "not found"}, 404)
    body = await request.json()
    q = (body.get("question") or "").strip()
    if not q:
        return J({"error": "empty question"}, 400)
    from .pipeline.session import match_lexicon
    lex = match_lexicon(m)
    as_of = body.get("as_of")
    res = await asyncio.to_thread(qa.answer, mid, q, lex, float(as_of) if as_of is not None else None)
    return J(res)


async def qa_history(request: Request):
    return J(store.qa_history(request.path_params["mid"]))


async def latency(request: Request):
    from .pipeline.session import STAGES
    segs = store.segments(request.path_params["mid"])
    out = {}
    for k in STAGES:
        xs = sorted(s["lat"].get(k) for s in segs if isinstance(s.get("lat"), dict) and s["lat"].get(k) is not None)
        if xs:
            out[k] = {"p50": xs[len(xs) // 2], "p95": xs[min(len(xs) - 1, int(0.95 * len(xs)))],
                      "mean": round(sum(xs) / len(xs), 3), "n": len(xs)}
    return J(out)


def _srt_t(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


async def export_srt(request: Request):
    segs = store.segments(request.path_params["mid"])
    out, n = [], 1
    for i, s in enumerate(segs):
        end = max(s["t_end"], s["t_start"] + 1.2)
        if i + 1 < len(segs):
            end = min(end + 1.5, max(segs[i + 1]["t_start"], s["t_end"]))
        cues = s.get("lines") or [[s["en"]]]
        span = (end - s["t_start"]) / max(1, len(cues))
        for k, lines in enumerate(cues):
            a = s["t_start"] + k * span
            out.append(f"{n}\n{_srt_t(a)} --> {_srt_t(a + span)}\n" + "\n".join(lines) + "\n")
            n += 1
    return PlainTextResponse("\n".join(out), headers={"Content-Disposition": "attachment; filename=subtitles.srt"})


async def export_json(request: Request):
    mid = request.path_params["mid"]
    data = {"match": store.get_match(mid), "segments": store.segments(mid), "events": store.events(mid),
            "qa": store.qa_history(mid)}
    return Response(json.dumps(data, ensure_ascii=False, indent=1), media_type="application/json",
                    headers={"Content-Disposition": "attachment; filename=match.json"})


async def eval_results(request: Request):
    p = ROOT / "eval" / "results" / "summary.json"
    if not p.exists():
        return J({"available": False})
    return J({"available": True, **json.loads(p.read_text(encoding="utf-8"))})


# ---------------------------------------------------------------- streaming
async def ws_stream(ws: WebSocket):
    mid = ws.path_params["mid"]
    await ws.accept()
    m = store.get_match(mid)
    if not m:
        await ws.send_json({"type": "error", "message": "match not found"})
        await ws.close(); return
    if mid in SESSIONS:
        await ws.send_json({"type": "error", "message": "This match is already streaming in another tab."})
        await ws.close(); return
    loop = asyncio.get_running_loop()
    out_q: asyncio.Queue = asyncio.Queue()

    def emit(msg: dict) -> None:
        loop.call_soon_threadsafe(out_q.put_nowait, msg)

    await ws.send_json({"type": "loading", "message": f"Loading speech model ({settings.asr_model})…"})
    from .pipeline.session import LiveSession
    try:
        session = await asyncio.to_thread(LiveSession, m, store, emit)
    except Exception as e:
        msg = str(e)
        log.warning("live session could not start: %s", msg)
        if "model" in msg.lower() or "not found" in msg.lower() or "connect" in msg.lower():
            msg = (f"The speech model (Whisper {settings.asr_model}) is not on this computer yet. Run "
                   f"python scripts/setup_models.py once with internet, then restart Touchline. "
                   f"Demo matches work without it.")
        await ws.send_json({"type": "error", "message": msg})
        await ws.close(); return
    SESSIONS[mid] = session
    store.update_match(mid, status="live")
    await ws.send_json({"type": "ready", "model": session.engine.model_size, "hotwords": session.hotwords,
                        "stream_pos": float(m.get("stream_pos") or 0), "server_t": time.time()})

    async def sender():
        while True:
            msg = await out_q.get()
            if msg is None:
                return
            try:
                await ws.send_text(json.dumps(msg, ensure_ascii=False))
            except Exception:
                return
            if msg.get("type") == "stopped":
                return

    async def pinger():
        while True:
            await asyncio.sleep(3)
            out_q.put_nowait({"type": "ping", "server_t": time.time()})

    send_task = asyncio.create_task(sender())
    ping_task = asyncio.create_task(pinger())
    out_q.put_nowait({"type": "ping", "server_t": time.time()})
    try:
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                break
            if msg.get("bytes"):
                b = msg["bytes"]
                if len(b) > 16:
                    media_end, wall_end = struct.unpack("<dd", b[:16])
                    session.feed(b[16:], media_end, wall_end)
            elif msg.get("text"):
                data = json.loads(msg["text"])
                t = data.get("type")
                if t == "pong":
                    session.ping(float(data["client_t"]), float(data["server_t"]))
                elif t == "ack":
                    session.ack(int(data["id"]), float(data["shown"]))
                elif t == "seek":
                    session.seek()
                elif t == "stop":
                    session.stop()
                    await asyncio.wait_for(send_task, timeout=60)
                    break
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    finally:
        session.stop()
        ping_task.cancel()
        if not send_task.done():
            send_task.cancel()
        SESSIONS.pop(mid, None)
        store.update_match(mid, status="paused")
        try:
            await ws.close()
        except Exception:
            pass


# ---------------------------------------------------------------- demo matches
DEMO_SCRIPTS = {"es": "es_clasico.json", "fr": "fr_classique.json", "de": "de_klassiker.json",
                "it": "it_derby.json", "ar": "ar_cairo_derby.json"}


async def demo(request: Request):
    """Create a ready-made match from a scripted commentary (no audio needed):
    the text goes through the real correction, translation, store and event code."""
    body = await request.json()
    lang = body.get("lang")
    if lang not in DEMO_SCRIPTS:
        return J({"error": "unknown language"}, 400)

    def build():
        from scripts.simulate_match import create_match_from_script, simulate
        script = json.loads((ROOT / "eval" / "data" / "scripts" / DEMO_SCRIPTS[lang]).read_text(encoding="utf-8"))
        script["title"] = "Demo: " + script["title"].split(" (")[0]
        mid = create_match_from_script(store, script)
        store.update_match(mid, source="demo", status="paused")
        simulate(store, mid, script, field="asr", embed=True, quiet=True)
        return mid

    try:
        mid = await asyncio.to_thread(build)
    except FileNotFoundError as e:
        return J({"error": f"Translation model missing: {e}"}, 500)
    return J(_match_view(mid))


def _warm_up() -> None:
    """Load MT models and calibrate glossaries in the background so the first live
    session in each language starts immediately."""
    from .mt.translator import get_translator
    for lang in LANGS:
        try:
            if (MODELS_DIR / "mt" / mt_dir_name(lang) / "model.bin").exists():
                load_glossary(lang).calibrate(get_translator(lang).translate)
        except Exception as e:  # pragma: no cover
            log.warning("warm-up %s failed: %s", lang, e)
    try:
        from .rag.retriever import Embedder
        Embedder.get()
    except Exception as e:  # pragma: no cover
        log.warning("embeddings unavailable: %s", e)
    WARM["done"] = True
    log.info("warm-up complete")


WARM = {"done": False}


async def index(request: Request):
    return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})


routes = [
    Route("/", index),
    Route("/api/status", status),
    Route("/api/settings/key", set_key, methods=["POST"]),
    Route("/api/settings/test", test_key, methods=["POST"]),
    Route("/api/teams", teams),
    Route("/api/parse/players", parse_text, methods=["POST"]),
    Route("/api/parse/upload", parse_file, methods=["POST"]),
    Route("/api/glossary/{lang}", glossary),
    Route("/api/eval", eval_results),
    Route("/api/demo", demo, methods=["POST"]),
    Route("/api/matches", list_matches, methods=["GET"]),
    Route("/api/matches", create_match, methods=["POST"]),
    Route("/api/matches/{mid}", get_match, methods=["GET"]),
    Route("/api/matches/{mid}", update_match, methods=["PUT"]),
    Route("/api/matches/{mid}", delete_match, methods=["DELETE"]),
    Route("/api/matches/{mid}/reset", reset_match, methods=["POST"]),
    Route("/api/matches/{mid}/kickoff", kickoff, methods=["POST"]),
    Route("/api/matches/{mid}/transcript", transcript),
    Route("/api/matches/{mid}/events", events),
    Route("/api/matches/{mid}/ask", ask, methods=["POST"]),
    Route("/api/matches/{mid}/qa", qa_history),
    Route("/api/matches/{mid}/latency", latency),
    Route("/api/matches/{mid}/export.srt", export_srt),
    Route("/api/matches/{mid}/export.json", export_json),
    WebSocketRoute("/ws/{mid}", ws_stream),
    Mount("/static", NoCacheStatic(directory=str(WEB_DIR)), name="static"),
]

@asynccontextmanager
async def lifespan(_app):
    threading.Thread(target=_warm_up, daemon=True, name="tl-warmup").start()
    yield


app = Starlette(routes=routes, lifespan=lifespan)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    print(f"\n  Touchline  →  http://{settings.host}:{settings.port}\n")
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="warning", ws_max_size=8 * 1024 * 1024)


if __name__ == "__main__":
    main()
