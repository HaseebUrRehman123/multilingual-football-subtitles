"""Transcript store: every subtitle is saved with its timestamps, the raw and
corrected source text, the English text, name corrections and per-stage
latency. SQLite (WAL) + FTS5 keyword index + float32 embedding blobs."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

import numpy as np

from ..config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS matches(
  id TEXT PRIMARY KEY, created REAL, lang TEXT, title TEXT, home TEXT, away TEXT,
  setup TEXT, kickoff REAL, status TEXT DEFAULT 'setup', source TEXT, media_name TEXT,
  stream_pos REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS segments(
  id INTEGER PRIMARY KEY AUTOINCREMENT, match_id TEXT, t_start REAL, t_end REAL,
  wall REAL, src_raw TEXT, src TEXT, en TEXT, pieces TEXT, lines TEXT, lat TEXT, emb BLOB);
CREATE INDEX IF NOT EXISTS seg_match ON segments(match_id, t_start);
CREATE VIRTUAL TABLE IF NOT EXISTS segments_fts USING fts5(en, src, content='segments', content_rowid='id');
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, match_id TEXT, type TEXT, t REAL, team TEXT,
  player TEXT, detail TEXT, segment_id INTEGER, source TEXT, confidence REAL);
CREATE INDEX IF NOT EXISTS ev_match ON events(match_id, t);
CREATE TABLE IF NOT EXISTS alias_cache(lang TEXT, name TEXT, aliases TEXT, PRIMARY KEY(lang, name));
CREATE TABLE IF NOT EXISTS qa_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, match_id TEXT, asked REAL, as_of REAL,
  question TEXT, answer TEXT, latency REAL);
"""


class Store:
    def __init__(self, path: Path | str | None = None):
        path = Path(path or settings.db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self.conn.executescript(SCHEMA)

    def _q(self, sql: str, args=()) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    def _x(self, sql: str, args=()) -> int:
        with self.lock:
            cur = self.conn.execute(sql, args)
            return cur.lastrowid

    # ---- matches -------------------------------------------------------------
    def create_match(self, lang: str, home: str, away: str, setup: dict, title: str = "") -> str:
        mid = uuid.uuid4().hex[:10]
        self._x("INSERT INTO matches(id, created, lang, title, home, away, setup) VALUES(?,?,?,?,?,?,?)",
                (mid, time.time(), lang, title or f"{home} vs {away}", home, away, json.dumps(setup)))
        return mid

    def update_match(self, mid: str, **fields) -> None:
        if "setup" in fields and not isinstance(fields["setup"], str):
            fields["setup"] = json.dumps(fields["setup"])
        cols = ", ".join(f"{k}=?" for k in fields)
        self._x(f"UPDATE matches SET {cols} WHERE id=?", (*fields.values(), mid))

    def get_match(self, mid: str) -> dict | None:
        rows = self._q("SELECT * FROM matches WHERE id=?", (mid,))
        if not rows:
            return None
        d = dict(rows[0])
        d["setup"] = json.loads(d["setup"] or "{}")
        return d

    def list_matches(self) -> list[dict]:
        rows = self._q("""SELECT m.id, m.created, m.lang, m.title, m.home, m.away, m.status, m.source,
                          (SELECT COUNT(*) FROM segments s WHERE s.match_id=m.id) AS n_segments,
                          (SELECT MAX(t_end) FROM segments s WHERE s.match_id=m.id) AS duration
                          FROM matches m ORDER BY created DESC""")
        return [dict(r) for r in rows]

    def delete_match(self, mid: str) -> None:
        with self.lock:
            ids = [r[0] for r in self.conn.execute("SELECT id FROM segments WHERE match_id=?", (mid,))]
            for i in ids:
                self.conn.execute("INSERT INTO segments_fts(segments_fts, rowid, en, src) "
                                  "SELECT 'delete', id, en, src FROM segments WHERE id=?", (i,))
            self.conn.execute("DELETE FROM segments WHERE match_id=?", (mid,))
            self.conn.execute("DELETE FROM events WHERE match_id=?", (mid,))
            self.conn.execute("DELETE FROM qa_log WHERE match_id=?", (mid,))
            self.conn.execute("DELETE FROM matches WHERE id=?", (mid,))

    def clear_transcript(self, mid: str) -> None:
        with self.lock:
            self.conn.execute("INSERT INTO segments_fts(segments_fts, rowid, en, src) "
                              "SELECT 'delete', id, en, src FROM segments WHERE match_id=?", (mid,))
            self.conn.execute("DELETE FROM segments WHERE match_id=?", (mid,))
            self.conn.execute("DELETE FROM events WHERE match_id=?", (mid,))

    # ---- segments ------------------------------------------------------------
    def add_segment(self, mid: str, t_start: float, t_end: float, src_raw: str, src: str, en: str,
                    pieces: list, lines: list, lat: dict) -> int:
        with self.lock:
            sid = self._x(
                "INSERT INTO segments(match_id, t_start, t_end, wall, src_raw, src, en, pieces, lines, lat) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (mid, t_start, t_end, time.time(), src_raw, src, en, json.dumps(pieces, ensure_ascii=False),
                 json.dumps(lines, ensure_ascii=False), json.dumps(lat)))
            self.conn.execute("INSERT INTO segments_fts(rowid, en, src) VALUES(?,?,?)", (sid, en, src))
            self.conn.execute("UPDATE matches SET stream_pos=MAX(stream_pos, ?) WHERE id=?", (t_end, mid))
        return sid

    def update_latency(self, sid: int, **vals) -> None:
        with self.lock:
            row = self.conn.execute("SELECT lat FROM segments WHERE id=?", (sid,)).fetchone()
            if not row:
                return
            lat = json.loads(row[0] or "{}")
            lat.update(vals)
            self.conn.execute("UPDATE segments SET lat=? WHERE id=?", (json.dumps(lat), sid))

    def set_embedding(self, sid: int, vec: np.ndarray) -> None:
        self._x("UPDATE segments SET emb=? WHERE id=?", (vec.astype(np.float32).tobytes(), sid))

    @staticmethod
    def _seg(r: sqlite3.Row, with_emb: bool = False) -> dict:
        d = dict(r)
        for k in ("pieces", "lines", "lat"):
            if k in d and d[k]:
                d[k] = json.loads(d[k])
        emb = d.pop("emb", None)
        if with_emb and emb is not None:
            d["emb"] = np.frombuffer(emb, dtype=np.float32)
        return d

    def segments(self, mid: str, upto: float | None = None, with_emb: bool = False) -> list[dict]:
        sql = "SELECT * FROM segments WHERE match_id=?"
        args: list = [mid]
        if upto is not None:
            sql += " AND t_start<=?"
            args.append(upto)
        return [self._seg(r, with_emb) for r in self._q(sql + " ORDER BY t_start, id", args)]

    def segment(self, sid: int) -> dict | None:
        rows = self._q("SELECT * FROM segments WHERE id=?", (sid,))
        return self._seg(rows[0]) if rows else None

    def fts(self, mid: str, query: str, upto: float | None, limit: int = 20) -> list[tuple[int, float]]:
        sql = ("SELECT s.id, bm25(segments_fts) AS score FROM segments_fts JOIN segments s ON s.id=segments_fts.rowid "
               "WHERE segments_fts MATCH ? AND s.match_id=?")
        args: list = [query, mid]
        if upto is not None:
            sql += " AND s.t_start<=?"
            args.append(upto)
        sql += " ORDER BY score LIMIT ?"
        args.append(limit)
        try:
            return [(r[0], r[1]) for r in self._q(sql, args)]
        except sqlite3.OperationalError:
            return []

    # ---- events --------------------------------------------------------------
    def add_event(self, mid: str, type_: str, t: float, team: str | None, player: str | None,
                  detail: str, segment_id: int | None, source: str, confidence: float) -> int:
        return self._x("INSERT INTO events(match_id, type, t, team, player, detail, segment_id, source, confidence) "
                       "VALUES(?,?,?,?,?,?,?,?,?)",
                       (mid, type_, t, team, player, detail, segment_id, source, confidence))

    def update_event(self, eid: int, **fields) -> None:
        cols = ", ".join(f"{k}=?" for k in fields)
        self._x(f"UPDATE events SET {cols} WHERE id=?", (*fields.values(), eid))

    def delete_events(self, mid: str, source: str) -> None:
        self._x("DELETE FROM events WHERE match_id=? AND source=?", (mid, source))

    def events(self, mid: str, upto: float | None = None) -> list[dict]:
        sql = "SELECT * FROM events WHERE match_id=?"
        args: list = [mid]
        if upto is not None:
            sql += " AND t<=?"
            args.append(upto)
        return [dict(r) for r in self._q(sql + " ORDER BY t, id", args)]

    # ---- alias cache / qa log ---------------------------------------------------
    def get_aliases(self, lang: str, name: str) -> list[str] | None:
        rows = self._q("SELECT aliases FROM alias_cache WHERE lang=? AND name=?", (lang, name))
        return json.loads(rows[0][0]) if rows else None

    def put_aliases(self, lang: str, name: str, aliases: list[str]) -> None:
        self._x("INSERT OR REPLACE INTO alias_cache(lang, name, aliases) VALUES(?,?,?)",
                (lang, name, json.dumps(aliases, ensure_ascii=False)))

    def log_qa(self, mid: str, as_of: float, question: str, answer: dict, latency: float) -> None:
        self._x("INSERT INTO qa_log(match_id, asked, as_of, question, answer, latency) VALUES(?,?,?,?,?,?)",
                (mid, time.time(), as_of, question, json.dumps(answer, ensure_ascii=False), latency))

    def qa_history(self, mid: str) -> list[dict]:
        rows = self._q("SELECT * FROM qa_log WHERE match_id=? ORDER BY id", (mid,))
        out = []
        for r in rows:
            d = dict(r)
            d["answer"] = json.loads(d["answer"])
            out.append(d)
        return out


_store: Store | None = None


def get_store() -> Store:
    global _store
    if _store is None:
        _store = Store()
    return _store
