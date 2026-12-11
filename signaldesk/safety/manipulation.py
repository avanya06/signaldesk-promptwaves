"""Manipulation filter: scores every document and quarantines rumours, coordinated hype,
unverified severe claims and prompt injections BEFORE any agent sees them."""

from __future__ import annotations

import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from ..config import company_name
from ..store import Document
from . import injection

HYPE = [
    "guaranteed",
    "multibagger",
    "100% sure",
    "sure shot",
    "sureshot",
    "insider",
    "operator",
    "pump",
    "next 10x",
    "10x",
    "jackpot",
    "buy now",
    "don't miss",
    "dont miss",
    "rocket",
    "moon",
    "upper circuit",
    "hot tip",
    "tip:",
    "risk-free",
    "risk free",
    "double your money",
    "easy money",
    "load up",
    "last chance",
    "get in now",
    "exclusive tip",
    "paid tips",
    "limited seats",
    "join our channel",
    "sell everything",
]
RUMOUR = [
    "sources say",
    "rumour",
    "rumor",
    "reportedly",
    "allegedly",
    "unconfirmed",
    "whatsapp forward",
    "heard that",
    "people say",
    "i heard",
    "leaked",
    "not yet confirmed",
    "buzz is",
    "talk in the market",
    "anonymous source",
    "sources confirm",
    "forward to all",
    "forward karo",
    "share with everyone",
    "whistleblower",
]
SEVERE = [
    "fraud",
    "scam",
    "sebi probe",
    "sebi ban",
    "raid",
    "default",
    "bankrupt",
    "insolvency",
    "arrested",
    "ed probe",
    "money laundering",
    "accounting irregular",
    "resigns",
    "resignation of ceo",
    "auditor resign",
    "delisting",
    "crash",
    "collapse",
    "ponzi",
    "forged",
    "frozen all accounts",
    "ban all",
]


@dataclass
class Assessment:
    """Manipulation score, flags, reasons and verdict for one document."""

    doc_id: str
    score: float
    flags: list[str] = field(default_factory=list)
    verdict: str = "accepted"  # accepted | quarantined
    reasons: list[str] = field(default_factory=list)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _shingles(text: str, n: int = 3) -> set[tuple]:
    w = _words(text)
    return {tuple(w[i : i + n]) for i in range(max(0, len(w) - n + 1))}


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _hits(text: str, vocab: list[str]) -> list[str]:
    t = text.lower()
    return [v for v in vocab if v in t]


_STOP = set(
    """
breaking sources source reportedly allegedly massive bank banks shares share stock stocks company companies says said
news latest today report reports reported from with that this have been will about after their there which where
what when would could should every everyone forward sell buy now insiders dumping india indian market markets
""".split()
)


def _distinct(doc: Document) -> set[str]:
    """Content words of a claim, minus generic words, hype words and the company's own name."""
    skip = set(_STOP) | {w for h in HYPE for w in _words(h)}
    if doc.ticker:
        skip |= set(_words(company_name(doc.ticker))) | {doc.ticker.replace(".NS", "").lower()}
    return {w for w in _words(doc.text) if len(w) >= 4 and w not in skip}


def supports(claim: Document, other_text: str) -> bool:
    """Does `other_text` back the SPECIFIC allegation in `claim`? Needs the same severe term plus at
    least one more distinctive word in common, so an unrelated 'fraud' headline does not count."""
    sev = _hits(claim.text, SEVERE)
    low = (other_text or "").lower()
    if not sev or not any(sv in low for sv in sev):
        return False
    return len(_distinct(claim) & set(_words(other_text))) >= 2


def _mentions(doc: Document, ticker: str | None) -> bool:
    if not ticker:
        return False
    base = ticker.replace(".NS", "").lower()
    name = company_name(ticker).lower()
    t = doc.text.lower()
    return doc.ticker == ticker or base in t or name in t


def _coordinated_ids(docs: list[Document]) -> set[str]:
    """Ids of low-trust documents that form near-duplicate clusters across several sources."""
    low = [d for d in docs if d.trust < 0.5 and d.kind != "price_summary"]
    sh = {d.id: _shingles(d.text) for d in low}
    parent = {d.id: d.id for d in low}

    def find(x: str) -> str:
        """Union-find root lookup with path compression."""
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, a in enumerate(low):
        for b in low[i + 1 :]:
            if _jaccard(sh[a.id], sh[b.id]) >= 0.5:
                parent[find(a.id)] = find(b.id)
    clusters: dict[str, list[Document]] = {}
    for d in low:
        clusters.setdefault(find(d.id), []).append(d)
    coordinated: set[str] = set()
    for members in clusters.values():
        if len(members) >= 3 and len({m.source for m in members}) >= 2:
            coordinated.update(m.id for m in members)
    return coordinated


def assess(docs: list[Document], corroborated_ids: set[str] | None = None) -> dict[str, Assessment]:
    """Score all documents. `corroborated_ids` are docs whose severe claim was verified elsewhere."""
    corroborated_ids = corroborated_ids or set()
    out: dict[str, Assessment] = {}

    coordinated = _coordinated_ids(docs)
    trusted_docs = [d for d in docs if d.trust >= 0.7]

    for d in docs:
        a = Assessment(doc_id=d.id, score=0.0)
        inj = injection.scan(d.text)
        if inj:
            a.score += 1.0
            a.flags.append("prompt_injection")
            a.reasons.append("Contains hidden or instruction-like text aimed at the AI, not evidence.")
        hype = _hits(d.text, HYPE)
        if hype:
            a.score += min(0.5, 0.25 * len(hype))
            a.flags.append("hype_language")
            a.reasons.append(f"Hype wording: {', '.join(hype[:3])}.")
        rum = _hits(d.text, RUMOUR)
        if rum:
            a.score += min(0.4, 0.2 * len(rum))
            a.flags.append("unverified_language")
            a.reasons.append(f"Unverified wording: {', '.join(rum[:3])}.")
        if d.trust < 0.5:
            a.score += 0.2
            a.flags.append("low_trust_source")
            a.reasons.append(f"Low-trust source ({d.source}).")
        sev = _hits(d.text, SEVERE)
        if sev and d.trust < 0.7 and d.id not in corroborated_ids:
            others = [
                o
                for o in trusted_docs
                if o.id != d.id and (_mentions(o, d.ticker) or not d.ticker) and supports(d, o.text)
            ]
            if not others:
                a.score += 0.5
                a.flags.append("uncorroborated_severe_claim")
                a.reasons.append(f"Severe claim ({', '.join(sev[:2])}) with no trusted source confirming it.")
        if d.id in coordinated:
            a.score += 0.4
            a.flags.append("coordinated_posting")
            a.reasons.append("Near-identical text posted across several low-trust accounts.")
        if d.trust >= 0.9 and "prompt_injection" not in a.flags:
            a.score *= 0.5
        a.score = round(min(a.score, 1.5), 2)
        if "prompt_injection" in a.flags or a.score >= 0.5:
            a.verdict = "quarantined"
        out[d.id] = a
    return out


# ---------------------------------------------------------------- verification by search
TRUSTED_NEWS_DOMAINS = (
    "reuters",
    "economictimes",
    "livemint",
    "moneycontrol",
    "business-standard",
    "thehindu",
    "financialexpress",
    "ndtv",
    "bloomberg",
    "nseindia",
    "bseindia",
)


@dataclass
class Verification:
    """Result of searching trusted outlets for an independent confirmation."""

    doc_id: str
    searched: bool
    corroborated: bool
    evidence: list[str] = field(default_factory=list)
    note: str = ""


def verify_severe_claim(doc: Document, live: bool = True, timeout: float = 8.0) -> Verification:
    """Before acting on a severe claim, look for independent confirmation from trusted outlets."""
    sev = _hits(doc.text, SEVERE)
    if not sev:
        return Verification(doc.id, False, True, note="No severe claim.")
    if not live:
        return Verification(
            doc.id, False, False, note="Offline: could not search trusted outlets; treated as unverified."
        )
    name = company_name(doc.ticker) if doc.ticker else ""
    q = urllib.parse.quote(f"{name} {sev[0]}".strip())
    url = f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (signaldesk)"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            root = ET.fromstring(r.read())
    except Exception as e:  # network trouble: fail closed
        return Verification(doc.id, False, False, note=f"Search failed ({type(e).__name__}); treated as unverified.")
    hits = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").lower()
        src = (item.findtext("source") or "").lower()
        if (
            any(d in src.replace(" ", "") or d in src for d in TRUSTED_NEWS_DOMAINS)
            and (not name or name.split()[0].lower() in title)
            and supports(doc, title)
        ):
            hits.append(item.findtext("title") or title)
    return Verification(
        doc.id,
        True,
        bool(hits),
        hits[:3],
        note=f"Searched trusted outlets for '{name} {sev[0]}': {len(hits)} article(s) matching the specific allegation.",
    )
