"""Live feed: judges (or users) can add any item at any time and re-run the analysis."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from .safety.trust import source_trust
from .store import DocStore, Document


def add_item(
    store: DocStore,
    text: str,
    source: str = "user",
    ticker: str | None = None,
    url: str = "",
    trust: float | None = None,
    kind: str = "feed",
) -> Document:
    """Add an item. Trust comes from the source unless given. Nothing is exempt from the safety filters."""
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    h = hashlib.sha1(f"{text}|{source}|{ts}".encode()).hexdigest()[:8]
    doc = Document(
        id=f"feed:{h}",
        kind=kind,
        source=source,
        text=text,
        ticker=ticker,
        url=url,
        published=ts,
        trust=source_trust(f"{source} {url}") if trust is None else trust,
    )
    store.put(doc)
    return doc
