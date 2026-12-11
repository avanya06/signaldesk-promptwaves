"""Document store. Every fact the system uses lives here as a Document with a stable id,
so every claim can cite (doc_id, quote) and be verified mechanically."""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import config


@dataclass
class Document:
    """A citable piece of evidence with source, text and trust score."""

    id: str
    kind: str  # price_summary | news | macro | feed
    source: str  # human-readable source name (cited in the UI)
    text: str
    ticker: str | None = None
    url: str = ""
    published: str = ""
    trust: float = 0.5
    meta: dict = field(default_factory=dict)


class DocStore:
    """SQLite-backed document store."""

    def __init__(self, path: str | Path | None = None):
        self.path = str(path if path is not None else config.DB_PATH)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS docs (id TEXT PRIMARY KEY, ticker TEXT, kind TEXT, "
            "published TEXT, payload TEXT NOT NULL)"
        )
        self._conn.commit()

    def put(self, doc: Document) -> None:
        """Insert or replace a document."""
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO docs (id, ticker, kind, published, payload) VALUES (?,?,?,?,?)",
                (doc.id, doc.ticker, doc.kind, doc.published, json.dumps(asdict(doc))),
            )
            self._conn.commit()

    def get(self, doc_id: str) -> Document | None:
        """Fetch a document by id."""
        with self._lock:
            row = self._conn.execute("SELECT payload FROM docs WHERE id=?", (doc_id,)).fetchone()
        return Document(**json.loads(row[0])) if row else None

    def all(self, ticker: str | None = None, kind: str | None = None) -> list[Document]:
        """List documents, optionally filtered by kind or ticker."""
        q, args = "SELECT payload FROM docs", []
        conds = []
        if ticker:
            conds.append("ticker=?")
            args.append(ticker)
        if kind:
            conds.append("kind=?")
            args.append(kind)
        if conds:
            q += " WHERE " + " AND ".join(conds)
        q += " ORDER BY published DESC, id"
        with self._lock:
            rows = self._conn.execute(q, args).fetchall()
        return [Document(**json.loads(r[0])) for r in rows]

    def delete(self, doc_id: str) -> None:
        """Delete a document by id."""
        with self._lock:
            self._conn.execute("DELETE FROM docs WHERE id=?", (doc_id,))
            self._conn.commit()

    def clear(self) -> None:
        """Remove all documents."""
        with self._lock:
            self._conn.execute("DELETE FROM docs")
            self._conn.commit()
