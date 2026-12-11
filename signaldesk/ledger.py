"""Tamper-evident forecast ledger: every forecast is committed to a SHA-256 hash chain.

Each entry stores the forecast, the ids of the documents that back it and the hash of the previous entry, so
changing any past forecast breaks every hash after it. Anyone can recompute the chain (the site does it in the
browser with WebCrypto) to prove the published numbers were not edited after the fact.
"""

from __future__ import annotations

import hashlib
import json

GENESIS = "0" * 64


def canonical(entry: dict) -> str:
    """Stable JSON used for hashing (sorted keys, no spaces); the browser verifier uses the same form."""
    body = {k: v for k, v in entry.items() if k != "hash"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def entry_hash(entry: dict) -> str:
    """SHA-256 of the entry (without its own hash field)."""
    return hashlib.sha256(canonical(entry).encode()).hexdigest()


def make_entry(
    index: int,
    prev_hash: str,
    ticker: str,
    probability: float,
    horizon_days: int,
    evidence_ids: list[str],
    committed_at: str,
) -> dict:
    """Build one ledger entry. Probability is stored in basis points so hashing never depends on float formatting."""
    e = {
        "index": index,
        "ticker": ticker,
        "p_bp": int(round(probability * 10000)),
        "horizon_days": horizon_days,
        "evidence": sorted(set(evidence_ids)),
        "committed_at": committed_at,
        "prev": prev_hash,
    }
    e["hash"] = entry_hash(e)
    return e


def build_ledger(
    forecasts: dict[str, dict], committed_at: str, prev_hash: str = GENESIS, start_index: int = 0
) -> list[dict]:
    """Commit a whole run of forecasts (ticker -> forecast dict) to the chain, in a stable ticker order."""
    chain, prev = [], prev_hash
    for i, t in enumerate(sorted(forecasts), start=start_index):
        f = forecasts[t]
        e = make_entry(
            i,
            prev,
            t,
            f["probability"],
            f.get("horizon_days", 20),
            [c["doc_id"] for c in f.get("claims", [])],
            committed_at,
        )
        chain.append(e)
        prev = e["hash"]
    return chain


def verify(chain: list[dict], prev_hash: str = GENESIS) -> tuple[bool, int | None]:
    """Return (True, None) if the chain is intact, else (False, index of the first broken entry)."""
    prev = prev_hash
    for e in chain:
        if e.get("prev") != prev or e.get("hash") != entry_hash(e):
            return False, e.get("index")
        prev = e["hash"]
    return True, None
