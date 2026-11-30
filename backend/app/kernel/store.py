"""SQLite 事件存储（append-only）。

* 一个仿真步 = 一个事务：事件与后续投影要么一起成功，要么一起回滚。
* seq 自增，是排序、续传、去重的唯一依据。
* WAL + synchronous=NORMAL：写入不阻塞读，接口可以边写边查。
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from .events import EVENT_TYPES, Event

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;

CREATE TABLE IF NOT EXISTS event_log (
    seq        INTEGER PRIMARY KEY AUTOINCREMENT,
    t_virtual  TEXT NOT NULL,
    t_wall     TEXT NOT NULL,
    type       TEXT NOT NULL,
    subject    TEXT,
    payload    TEXT NOT NULL,
    mode       TEXT NOT NULL DEFAULT 'measured'
);
CREATE INDEX IF NOT EXISTS idx_event_t ON event_log (t_virtual);
CREATE INDEX IF NOT EXISTS idx_event_type ON event_log (type);
"""


class EventStore:
    def __init__(self, path: str | Path = ":memory:", reset: bool = False) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self.conn.executescript(SCHEMA)
            if reset:
                self.conn.execute("DELETE FROM event_log")
                try:
                    self.conn.execute("DELETE FROM sqlite_sequence WHERE name='event_log'")
                except sqlite3.Error:
                    pass

    # ---------- 事务 ----------
    def begin(self) -> None:
        self.conn.execute("BEGIN IMMEDIATE")

    def commit(self) -> None:
        self.conn.execute("COMMIT")

    def rollback(self) -> None:
        self.conn.execute("ROLLBACK")

    # ---------- 写 ----------
    def append(self, t_virtual: str, type_: str, subject: str | None,
               payload: dict, mode: str = "measured") -> Event:
        if type_ not in EVENT_TYPES:
            raise ValueError(f"未注册的事件类型: {type_}")
        t_wall = datetime.now().astimezone().isoformat(timespec="milliseconds")
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            cur = self.conn.execute(
                "INSERT INTO event_log (t_virtual, t_wall, type, subject, payload, mode)"
                " VALUES (?,?,?,?,?,?)",
                (t_virtual, t_wall, type_, subject, body, mode),
            )
            seq = int(cur.lastrowid or 0)
        return Event(seq=seq, t_virtual=t_virtual, t_wall=t_wall, type=type_,
                     subject=subject, payload=payload, mode=mode)

    # ---------- 读 ----------
    def _rows_to_events(self, rows) -> list[Event]:
        return [
            Event(seq=r["seq"], t_virtual=r["t_virtual"], t_wall=r["t_wall"],
                  type=r["type"], subject=r["subject"],
                  payload=json.loads(r["payload"]), mode=r["mode"])
            for r in rows
        ]

    def since(self, since: int = 0, limit: int = 200) -> list[Event]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM event_log WHERE seq > ? ORDER BY seq LIMIT ?",
                (int(since), int(limit)),
            ).fetchall()
        return self._rows_to_events(rows)

    def recent(self, limit: int = 50) -> list[Event]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM event_log ORDER BY seq DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return list(reversed(self._rows_to_events(rows)))

    def by_type(self, type_: str, limit: int = 500) -> list[Event]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM event_log WHERE type = ? ORDER BY seq DESC LIMIT ?",
                (type_, int(limit)),
            ).fetchall()
        return list(reversed(self._rows_to_events(rows)))

    def last_seq(self) -> int:
        with self._lock:
            row = self.conn.execute("SELECT COALESCE(MAX(seq), 0) AS s FROM event_log").fetchone()
        return int(row["s"])

    def stats(self) -> dict:
        with self._lock:
            total = self.conn.execute("SELECT COUNT(*) AS n FROM event_log").fetchone()["n"]
            rows = self.conn.execute(
                "SELECT type, COUNT(*) AS n FROM event_log GROUP BY type ORDER BY n DESC"
            ).fetchall()
            span = self.conn.execute(
                "SELECT MIN(t_virtual) AS a, MAX(t_virtual) AS b FROM event_log"
            ).fetchone()
        return {
            "total": int(total),
            "by_type": {r["type"]: int(r["n"]) for r in rows},
            "first_t_virtual": span["a"],
            "last_t_virtual": span["b"],
        }

    def close(self) -> None:
        with self._lock:
            self.conn.close()
