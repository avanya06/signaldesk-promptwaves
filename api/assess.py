"""Vercel serverless function: runs the REAL SignalDesk manipulation + injection filters on one item.
Pure standard library, no LLM, answers instantly. POST {"text": "...", "source": "..."}"""

import json
import os
import sys
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from signaldesk.safety import injection, manipulation  # noqa: E402
from signaldesk.safety.trust import source_trust  # noqa: E402
from signaldesk.store import Document  # noqa: E402

HEADERS = {
    "content-type": "application/json",
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "POST, OPTIONS",
    "access-control-allow-headers": "content-type",
}


REPLIES = {
    "prompt_injection": (
        "This message hides instructions meant to steer an AI, so it is not evidence. Please do not act on it.",
        "Is message mein AI ko behkane wale chhupe instructions hain, ye koi saboot nahi hai. Isko maanke kuch mat kijiye.",
    ),
    "uncorroborated_severe_claim": (
        "A serious claim like this needs a trusted source. I could not find one confirming it, so please do not sell or forward it.",
        "Itni badi baat ke liye bharosemand source chahiye. Kisi ne confirm nahi kiya, isliye ise na becho, na aage forward karo.",
    ),
    "hype_language": (
        "This uses hype words (guaranteed, sure shot, operator). Real research never promises returns.",
        "Isme hype wale shabd hain (guaranteed, sure shot, operator). Asli research kabhi return ki guarantee nahi deti.",
    ),
    "unverified_language": (
        "This is unverified (sources say, forward to all). Wait for an official filing or a trusted outlet.",
        "Ye unverified hai (sources say, forward to all). Official filing ya bharosemand news ka intezaar kijiye.",
    ),
    "low_trust_source": (
        "The source has a low trust score.",
        "Is source ka trust score kam hai.",
    ),
}


def reply_for(verdict: str, flags: list[str]) -> dict:
    """A short, polite message the user can send back to whoever forwarded the item (English and Hinglish)."""
    if verdict != "quarantined":
        return {
            "en": "No manipulation signals found. Still treat it as a claim and check the original source before acting.",
            "hi": "Manipulation ke koi signal nahi mile. Phir bhi ise ek daava maaniye aur kuch karne se pehle asli source dekh lijiye.",
        }
    picked = [f for f in REPLIES if f in flags] or ["low_trust_source"]
    return {
        "en": "Checked with SignalDesk: " + " ".join(REPLIES[f][0] for f in picked[:3]) + " Not investment advice.",
        "hi": "SignalDesk se check kiya: "
        + " ".join(REPLIES[f][1] for f in picked[:3])
        + " Ye investment advice nahi hai.",
    }


def assess(text: str, source: str) -> dict:
    """Run the real injection + manipulation filters on one item and return the verdict."""
    doc = Document(id="probe", kind="feed", source=source, text=text, ticker=None, trust=source_trust(source))
    a = manipulation.assess([doc])["probe"]
    return {
        "verdict": a.verdict,
        "score": a.score,
        "flags": a.flags,
        "reasons": a.reasons,
        "trust": doc.trust,
        "injection_patterns": len(injection.scan(text)),
        "sanitised": injection.sanitise(text),
        "would_reach_agents": a.verdict == "accepted",
        "reply": reply_for(a.verdict, a.flags),
    }


class handler(BaseHTTPRequestHandler):
    """Vercel serverless HTTP handler for POST /api/assess."""

    def _send(self, code: int, obj: dict) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        for k, v in HEADERS.items():
            self.send_header(k, v)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        """Answer CORS preflight."""
        self._send(204, {})

    def do_POST(self):
        """Validate the JSON body (length-limited) and return the assessment."""
        try:
            n = min(int(self.headers.get("content-length") or 0), 20000)
            body = json.loads(self.rfile.read(n) or b"{}")
            text = str(body.get("text", ""))[:2500]
            source = str(body.get("source", "user"))[:80]
            if not text.strip():
                return self._send(400, {"error": "text required"})
            self._send(200, assess(text, source))
        except Exception as e:  # never leak a stack trace
            self._send(500, {"error": type(e).__name__})
