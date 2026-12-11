"""Source trust scoring. Higher = more reliable. Used by the manipulation filter."""

from __future__ import annotations

OFFICIAL = ("nseindia", "bseindia", "rbi.org", "sebi.gov", "pib.gov", "mospi", "finmin", "reserve bank", "rbi")
PRESS = (
    "reuters",
    "bloomberg",
    "economictimes",
    "economic times",
    "livemint",
    "mint",
    "moneycontrol",
    "business-standard",
    "business standard",
    "thehindu",
    "the hindu",
    "financialexpress",
    "financial express",
    "ndtv",
    "cnbc",
    "hindustantimes",
    "hindustan times",
    "yahoo",
    "indianexpress",
    "indian express",
    "businesstoday",
    "business today",
    "wsj",
    "ft.com",
    "forbes",
    "bbc",
)
SOCIAL = (
    "twitter",
    "x.com",
    "telegram",
    "whatsapp",
    "reddit",
    "stocktwits",
    "youtube",
    "facebook",
    "instagram",
    "tipster",
    "discord",
    "quora",
    "blog",
    "forum",
)


def source_trust(source_or_url: str) -> float:
    """Trust score for a source or URL: official 0.97, press 0.8, unknown 0.4, social 0.2."""
    s = (source_or_url or "").lower()
    if any(k in s for k in SOCIAL):
        return 0.2
    if any(k in s for k in OFFICIAL):
        return 0.97
    if any(k in s for k in PRESS):
        return 0.8
    return 0.4
