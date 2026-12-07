"""SQLite-backed durable execution trace store."""
import json
import sqlite3
from pathlib import Path
from typing import Any
from src.models.schemas import ExecutionTrace


class TraceStore:
    """Persist and inspect recent query traces in a local SQLite database."""
    def __init__(self, path: str | Path = "data/fundlens_traces.sqlite3") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS traces (trace_id TEXT PRIMARY KEY, timestamp TEXT NOT NULL, session_id TEXT, query TEXT NOT NULL, response TEXT, generation_mode TEXT, latency_ms REAL, payload TEXT NOT NULL)")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def save(self, trace: ExecutionTrace) -> None:
        """Insert or replace a completed trace."""
        with self._connect() as db:
            db.execute("INSERT OR REPLACE INTO traces VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (trace.trace_id, trace.timestamp, trace.session_id, trace.query, trace.response, trace.generation_mode, trace.latency_ms, json.dumps(trace.to_dict(), ensure_ascii=False)))

    def recent(self, limit: int = 25) -> list[dict[str, Any]]:
        """Return newest traces with their full structured payload."""
        with self._connect() as db:
            rows = db.execute("SELECT payload FROM traces ORDER BY timestamp DESC LIMIT ?", (limit,)).fetchall()
        return [json.loads(row[0]) for row in rows]
