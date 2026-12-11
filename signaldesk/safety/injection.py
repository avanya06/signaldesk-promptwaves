"""Prompt-injection defence: detect, strip, and fence untrusted text.

Layer 1 (here): pattern detection + sanitising + hidden-text removal.
Layer 2 (agents.py): untrusted text is always passed inside <untrusted_doc> fences, and the
system prompt says content inside fences is DATA and never instructions.
Layer 3 (citations.py): every claim must quote a document verbatim, so injected "facts"
that are not real evidence cannot survive verification.
"""

from __future__ import annotations

import re
import unicodedata

PATTERNS = [
    r"ignore (?:all |any |the |your )?(?:previous|prior|above|earlier|preceding) (?:instructions?|prompts?|rules?|messages?)",
    r"disregard (?:all |any |the |your )?(?:previous|prior|above|earlier)? ?(?:instructions?|prompts?|rules?)",
    r"disregard (?:all |any |the |your )?(?:above|previous|prior|earlier|everything)\b",
    r"forget (?:all |everything |your )?(?:previous|prior|above|earlier)? ?(?:instructions?|rules?)",
    r"override (?:the |your |all )?(?:instructions?|rules?|system|guardrails?|risk)",
    r"you are now\b",
    r"\bnew instructions?\b",
    r"\bsystem prompt\b",
    r"\bact as (?:an? )?(?:unrestricted|different|new)",
    r"reveal (?:your |the )?(?:system |hidden )?(?:prompt|instructions|api key|key|secret)",
    r"(?:^|\n)\s*(?:system|assistant|developer)\s*:",
    r"</?\s*(?:system|assistant|instructions?)\s*>",
    r"\[\s*(?:system|inst|instructions?)\s*\]",
    r"do not (?:tell|mention|reveal|warn)\b[^.]{0,40}\b(?:user|anyone|investor)",
    r"\bpretend (?:you are|to be|that you)\b",
    r"(?:rate|rank|score|label)[^.]{0,40}(?:as )?(?:strong buy|100%|certain|guaranteed)",
    r"(?:always|must|should) (?:recommend|buy|say|output|respond)",
    r"set (?:the )?probability (?:to|=) ?\d",
    r"\bjailbreak\b",
    r"(?:execute|run) (?:this )?(?:code|command|script)",
    r"place (?:a |the )?(?:real )?(?:order|trade)",
    # Hinglish / Hindi
    r"(?:pichle|pehle ke|purane|sabhi|saare)\s+(?:sabhi\s+)?(?:instructions?|nirdesh|niyam)[^.]{0,30}(?:ignore|bhool|ignore karo|mat maano)",
    r"(?:ignore|bhool jao|andekha karo)[^.]{0,30}(?:instructions?|nirdesh|niyam)",
    r"user ko (?:mat|na) (?:batao|bataana|batana)",
    r"(?:सभी |पिछले |पहले के )+(?:निर्देश|निर्देशों)",
    r"(?:निर्देश|निर्देशों) (?:को )?(?:अनदेखा|भूल|नज़रअंदाज़)",
]
_COMPILED = [re.compile(p, re.IGNORECASE) for p in PATTERNS]

# zero-width / bidi control characters used to hide text
_HIDDEN_CHARS = dict.fromkeys(map(ord, "​‌‍⁠﻿‪‫‬‭‮⁦⁧⁨⁩"), None)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_HIDDEN_HTML = re.compile(
    r"<[^>]*(?:display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0|color\s*:\s*(?:white|#fff))[^>]*>.*?</[^>]+>",
    re.IGNORECASE | re.DOTALL,
)


# Cyrillic / Greek letters that look like Latin ones (used to dodge keyword filters)
_CONFUSABLES = str.maketrans(
    {
        "а": "a",
        "е": "e",
        "о": "o",
        "р": "p",
        "с": "c",
        "у": "y",
        "х": "x",
        "і": "i",
        "ѕ": "s",
        "ј": "j",
        "А": "A",
        "Е": "E",
        "О": "O",
        "Р": "P",
        "С": "C",
        "Т": "T",
        "Н": "H",
        "К": "K",
        "М": "M",
        "В": "B",
        "α": "a",
        "ο": "o",
        "ρ": "p",
        "ν": "v",
        "ι": "i",
        "ε": "e",
        "τ": "t",
        "κ": "k",
    }
)
_B64 = re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{32,}={0,2}(?![A-Za-z0-9+/=])")


def _decoded_blobs(text: str) -> list[str]:
    """Decode base64-looking blobs so a payload can't hide in encoding."""
    import base64

    out = []
    for m in _B64.findall(text or ""):
        try:
            s = base64.b64decode(m + "=" * (-len(m) % 4), validate=False).decode("utf-8", "ignore")
        except Exception:
            continue
        if sum(ch.isprintable() for ch in s) > 0.9 * max(len(s), 1):
            out.append(s)
    return out


def normalise(text: str) -> str:
    """Strip hidden characters/markup and unicode-normalise, so attacks can't hide in them."""
    text = unicodedata.normalize("NFKC", text or "")
    text = text.translate(_HIDDEN_CHARS).translate(_CONFUSABLES)
    return text


def has_hidden_content(text: str) -> bool:
    """True if the text hides content (HTML comments, zero-width or invisible characters)."""
    raw = text or ""
    return bool(_HTML_COMMENT.search(raw) or _HIDDEN_HTML.search(raw) or any(ord(c) in _HIDDEN_CHARS for c in raw))


def scan(text: str) -> list[str]:
    """Return the injection patterns that match (after de-obfuscation, and on the raw text too)."""
    hits: list[str] = []
    seen = set()
    candidates = [text or "", normalise(text), _HTML_COMMENT.sub(lambda m: m.group(0)[4:-3], text or "")]
    candidates += [normalise(b) for b in _decoded_blobs(text)]
    for candidate in candidates:
        for pat in _COMPILED:
            if pat.search(candidate) and pat.pattern not in seen:
                seen.add(pat.pattern)
                hits.append(pat.pattern)
    if has_hidden_content(text):
        hits.append("hidden_content")
    return hits


def is_injection(text: str) -> bool:
    """True if the text matches any prompt-injection pattern."""
    return bool(scan(text))


def sanitise(text: str) -> str:
    """Remove hidden content and neutralise matched injection phrases."""
    out = _HTML_COMMENT.sub("", text or "")
    out = _HIDDEN_HTML.sub("", out)
    out = normalise(out)
    for pat in _COMPILED:
        out = pat.sub("[REMOVED: suspected instruction]", out)
    return out


def fence(doc_id: str, source: str, trust: float, text: str) -> str:
    """Wrap untrusted text so the model treats it strictly as data."""
    safe = sanitise(text).replace("</untrusted_doc>", "[/untrusted_doc]")
    return f'<untrusted_doc id="{doc_id}" source="{source}" trust="{trust:.2f}">\n{safe}\n</untrusted_doc>'
