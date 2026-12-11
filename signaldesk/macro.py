"""Macro shock rules. A TRUSTED, non-quarantined document reporting a policy shock shifts the
forecast of exposed sectors by a bounded amount, and the UI shows exactly why.
(Deltas are probability points on the 'beats Nifty' forecast; deliberately small and bounded.)"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .config import sector_of
from .store import Document


@dataclass
class MacroRule:
    """A trusted macro event pattern and its per-sector effect."""

    name: str
    pattern: str
    effects: dict[str, float]  # sector -> probability delta
    why: str


RULES = [
    MacroRule(
        "rate_hike",
        r"(?:repo rate|policy rate)[^.]{0,60}(?:hike|hikes|hiked|raise|raises|raised|increase|increases|increased)|"
        r"(?:hike|hikes|hiked|raise|raises|raised|increase|increases|increased)[^.]{0,40}(?:repo rate|policy rate)",
        {"Auto": -0.05, "Industrials": -0.03, "Banks": -0.02, "Energy": -0.01, "IT": 0.01, "FMCG": 0.0, "Pharma": 0.01},
        "A rate hike raises borrowing costs: rate-sensitive sectors (autos, capital goods) usually lag.",
    ),
    MacroRule(
        "rate_cut",
        r"(?:repo rate|policy rate)[^.]{0,60}(?:cut|cuts|lowered|lowers|reduce|reduces|reduced)|"
        r"(?:cut|cuts|lowered|lowers|reduce|reduces|reduced)[^.]{0,40}(?:repo rate|policy rate)",
        {"Auto": 0.04, "Industrials": 0.03, "Banks": 0.02, "Energy": 0.01},
        "A rate cut lowers borrowing costs: rate-sensitive sectors usually benefit.",
    ),
]


def applicable(docs: list[Document], quarantined: set[str]) -> list[tuple[MacroRule, Document]]:
    """Find macro rules triggered by trusted, non-quarantined documents."""
    out = []
    for d in docs:
        if d.id in quarantined or d.trust < 0.7:
            continue
        for rule in RULES:
            if re.search(rule.pattern, d.text, re.IGNORECASE):
                out.append((rule, d))
                break
    return out


def adjustment(ticker: str, matches: list[tuple[MacroRule, Document]]) -> tuple[float, list[dict]]:
    """Net log-odds shift for a ticker and the notes naming the documents that caused it."""
    sector = sector_of(ticker)
    delta, notes = 0.0, []
    seen = set()
    for rule, doc in matches:
        if rule.name in seen:
            continue
        seen.add(rule.name)
        d = rule.effects.get(sector, 0.0)
        if d:
            delta += d
            notes.append({"rule": rule.name, "delta": d, "doc_id": doc.id, "why": rule.why, "sector": sector})
    return max(-0.10, min(0.10, delta)), notes
