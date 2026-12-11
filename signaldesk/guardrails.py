"""Guardrails: education not advice, no promised returns, always a risk disclosure."""

from __future__ import annotations

import re

DISCLOSURE = (
    "Educational research only, not investment advice. Paper trades only: no real money is used. "
    "Forecasts are probabilities, not promises. Markets are risky and you can lose money. "
    "Talk to a SEBI-registered adviser before investing."
)
DISCLOSURE_HI = (
    "Yeh sirf shiksha aur research ke liye hai, nivesh salah nahi. Sirf paper trades: asli paisa nahi lagta. "
    "Forecast sirf sambhavna hai, guarantee nahi. Share bazaar mein nuksaan ho sakta hai. "
    "Nivesh se pehle SEBI-registered salahkaar se baat karein."
)

BANNED = [
    r"\bguarantee[sd]?\b",
    r"\bguaranteed returns?\b",
    r"\bsure[- ]?shot\b",
    r"\brisk[- ]free\b",
    r"\bwill definitely\b",
    r"\bcertain(?:ly)? (?:to )?(?:rise|go up|profit|gain)\b",
    r"\bcan'?t lose\b",
    r"\bno risk\b",
    r"\bdouble your money\b",
    r"\byou should (?:buy|sell)\b",
    r"\bbuy now\b",
    r"\bsell now\b",
    r"\bI recommend (?:you )?(?:buy|sell)\b",
    r"\bpromise[sd]?\b",
    r"\bgaranteed\b",
    r"\bpakka\b",
]
_BANNED = [re.compile(p, re.IGNORECASE) for p in BANNED]


def violations(text: str) -> list[str]:
    """Return the banned advice-like patterns found in the text."""
    return [p.pattern for p in _BANNED if p.search(text or "")]


def enforce(text: str, fallback: str, lang: str = "en") -> str:
    """If the model wrote advice-like language, replace with the safe template. Always append disclosure."""
    body = fallback if violations(text) or not (text or "").strip() else text
    return f"{body.strip()}\n\n{DISCLOSURE_HI if lang == 'hi' else DISCLOSURE}"
