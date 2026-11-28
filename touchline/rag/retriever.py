"""Hybrid retrieval over the stored transcript: FTS5/BM25 keywords + dense
embeddings (bge-small-en-v1.5, ONNX int8) fused with reciprocal-rank fusion,
plus an entity boost when the question names a player/team from the setup."""
from __future__ import annotations

import re
import threading

import numpy as np

from ..config import MODELS_DIR
from ..store.db import Store

STOP = set("""a an the of to in on at for by with from and or but is are was were be been being do does did
what who whom which when where why how did has have had it its this that these those i you he she they we
me him her them my your his their our about said say says tell commentator commentary match game so far
yet any there than then just""".split())
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class Embedder:
    _inst: "Embedder | None" = None
    _guard = threading.Lock()

    def __init__(self) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        base = MODELS_DIR / "emb" / "bge-small-en-v1.5"
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        self.sess = ort.InferenceSession(str(base / "onnx" / "model_quantized.onnx"), opts,
                                         providers=["CPUExecutionProvider"])
        self.tok = Tokenizer.from_file(str(base / "tokenizer.json"))
        self.tok.enable_truncation(256)
        self.tok.enable_padding()
        self.inputs = {i.name for i in self.sess.get_inputs()}
        self.lock = threading.Lock()

    @classmethod
    def get(cls) -> "Embedder":
        with cls._guard:
            if cls._inst is None:
                cls._inst = cls()
            return cls._inst

    def embed(self, texts: list[str]) -> np.ndarray:
        encs = self.tok.encode_batch([t or " " for t in texts])
        ids = np.array([e.ids for e in encs], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        with self.lock:
            out = self.sess.run(None, feed)[0]
        cls = out[:, 0, :]
        return cls / (np.linalg.norm(cls, axis=1, keepdims=True) + 1e-9)


def fts_query(question: str) -> str:
    toks = [t for t in re.findall(r"\w+", question.lower()) if t not in STOP and len(t) > 1]
    expanded = []
    for t in toks:
        expanded.append(t)
        if t in ("scored", "scores", "scoring", "goals"):
            expanded.append("goal")
        if t in ("booked", "booking", "yellow"):
            expanded += ["yellow", "card"]
        if t in ("sent", "red", "dismissed"):
            expanded += ["red", "card"]
        if t in ("woodwork", "frame"):
            expanded += ["post", "crossbar", "bar"]
        if t in ("sub", "substitution", "substituted", "replaced"):
            expanded += ["substitution", "replaces"]
    seen, out = set(), []
    for t in expanded:
        if t not in seen:
            seen.add(t); out.append(f'"{t}"')
    return " OR ".join(out)


class Retriever:
    def __init__(self, store: Store):
        self.store = store

    def search(self, mid: str, question: str, upto: float | None, k: int = 8,
               entity_ids: list[str] | None = None) -> list[dict]:
        segs = self.store.segments(mid, upto=upto, with_emb=True)
        if not segs:
            return []
        by_id = {s["id"]: s for s in segs}
        scores: dict[int, float] = {}

        # keyword channel
        q = fts_query(question)
        if q:
            for rank, (sid, _) in enumerate(self.store.fts(mid, q, upto, limit=30)):
                if sid in by_id:
                    scores[sid] = scores.get(sid, 0) + 1.0 / (60 + rank)
        # dense channel
        with_emb = [s for s in segs if "emb" in s]
        if with_emb:
            try:
                qv = Embedder.get().embed([QUERY_PREFIX + question])[0]
                mat = np.stack([s["emb"] for s in with_emb])
                sims = mat @ qv
                order = np.argsort(-sims)[:30]
                for rank, idx in enumerate(order):
                    sid = with_emb[idx]["id"]
                    scores[sid] = scores.get(sid, 0) + 1.0 / (60 + rank)
            except Exception:
                pass
        # entity boost
        if entity_ids:
            for s in segs:
                ents = {p.get("entity") for p in (s.get("pieces") or []) if p.get("kind") == "name"}
                if ents & set(entity_ids):
                    scores[s["id"]] = scores.get(s["id"], 0) + 1.0 / 70
        top = sorted(scores, key=lambda i: -scores[i])[:k]
        # add +-1 neighbours for context, keep chronological order
        idx_of = {s["id"]: i for i, s in enumerate(segs)}
        chosen: set[int] = set()
        for sid in top:
            i = idx_of[sid]
            for j in (i - 1, i, i + 1):
                if 0 <= j < len(segs):
                    chosen.add(segs[j]["id"])
        out = [by_id[i] for i in sorted(chosen, key=lambda i: idx_of[i])]
        for s in out:
            s.pop("emb", None)
            s["_score"] = round(scores.get(s["id"], 0.0), 5)
        return out
