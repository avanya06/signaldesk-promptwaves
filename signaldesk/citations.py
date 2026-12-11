"""Citation verifier: a claim survives only if it quotes a real, non-quarantined document verbatim.
Unsourced = hallucination = dropped."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from .store import DocStore

MIN_QUOTE_CHARS = 12


@dataclass
class Claim:
    """A claim that must cite a document and quote it verbatim."""

    text: str
    doc_id: str
    quote: str
    agent: str = ""
    stance: str = "neutral"  # bullish | bearish | neutral
    verified: bool = False
    reject_reason: str = ""

    def to_dict(self) -> dict:
        """Serialise the claim for the report."""
        return asdict(self)


def _norm(s: str) -> str:
    s = (s or "").lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"[\s ]+", " ", s)
    return s.strip(" .,;:\"'")


def verify_claim(claim: Claim, store: DocStore, quarantined: set[str] | None = None) -> Claim:
    """Mark a claim verified only if its quote appears in a non-quarantined cited document."""
    quarantined = quarantined or set()
    doc = store.get(claim.doc_id) if claim.doc_id else None
    if not claim.doc_id:
        claim.reject_reason = "no source cited"
    elif doc is None:
        claim.reject_reason = f"cited document '{claim.doc_id}' does not exist"
    elif claim.doc_id in quarantined:
        claim.reject_reason = "cited document was quarantined as manipulative"
    elif len(_norm(claim.quote)) < MIN_QUOTE_CHARS:
        claim.reject_reason = "quote missing or too short"
    elif _norm(claim.quote) not in _norm(doc.text):
        claim.reject_reason = "quote not found in the cited document"
    else:
        claim.verified = True
        claim.reject_reason = ""
    return claim


def verify_all(
    claims: list[Claim], store: DocStore, quarantined: set[str] | None = None
) -> tuple[list[Claim], list[Claim]]:
    """Split claims into (verified, rejected)."""
    ok, bad = [], []
    for c in claims:
        verify_claim(c, store, quarantined)
        (ok if c.verified else bad).append(c)
    return ok, bad


def citation_accuracy(ok: list[Claim], bad: list[Claim]) -> float:
    """Share of the agents' claims that were genuinely supported (before dropping the bad ones)."""
    n = len(ok) + len(bad)
    return round(len(ok) / n, 3) if n else 1.0
