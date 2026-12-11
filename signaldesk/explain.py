"""Plain-language explanation for a first-time investor (English or Hindi/Hinglish)."""

from __future__ import annotations

from . import llm
from .config import company_name
from .guardrails import enforce

LANG_NAMES = {"en": "simple English", "hi": "simple Hinglish (Hindi written in English letters)"}


def _template(r: dict, lang: str) -> str:
    lines = []
    for t, f in r["forecasts"].items():
        p = f["probability"]
        name = company_name(t)
        near_flip = abs(p - 0.5) < 0.05
        if lang == "hi":
            lean = "Nifty se behtar" if p > 0.5 else "Nifty se kamzor"
            tag = " (lagbhag sikka uchalne jaisa, koi saaf edge nahi)" if near_flip else ""
            lines.append(f"- {name}: agle ~4 hafton mein {lean} rehne ki sambhavna {p:.0%}{tag}. {f['thesis']}")
        else:
            lean = "beat" if p > 0.5 else "lag"
            tag = " (close to a coin flip, no clear edge)" if near_flip else ""
            lines.append(
                f"- {name}: about {p:.0%} chance to {lean} the Nifty 50 over the next ~4 weeks{tag}. {f['thesis']}"
            )
    pf = r["portfolio"]
    if lang == "hi":
        head = "Aaj ka saar (practice portfolio, asli paisa nahi):"
        tail = f"Paper portfolio mein {pf['cash']:.0%} cash rakha gaya hai taaki risk kam rahe."
    else:
        head = "Today's summary (practice portfolio, no real money):"
        tail = f"The paper portfolio keeps {pf['cash']:.0%} in cash to limit risk."
    return head + "\n" + "\n".join(lines) + "\n" + tail


def explain(report: dict, lang: str = "en", use_llm: bool = True) -> str:
    """Explain the report in plain English or Hinglish, falling back to a safe template."""
    fallback = _template(report, lang)
    if use_llm and llm.available():
        facts = []
        for t, f in report["forecasts"].items():
            facts.append(
                f"{company_name(t)}: P(beat Nifty, 4 wks)={f['probability']:.0%}; thesis={f['thesis']}; "
                f"risks={'; '.join(f['risks'][:2])}; excluded_rumours={len(f['quarantined'])}"
            )
        facts.append(
            f"Paper portfolio cash={report['portfolio']['cash']:.0%}; positions={list(report['portfolio']['weights'])}"
        )
        sysmsg = (
            "You explain stock research to a first-time Indian investor in "
            f"{LANG_NAMES.get(lang, 'simple English')}. Short, friendly, no jargon. Education only: never say buy/sell, "
            "never promise returns, never say guaranteed or risk-free. Say what is uncertain. Max 180 words."
        )
        try:
            return enforce(
                llm.chat(sysmsg, "Facts (trusted, already verified):\n" + "\n".join(facts), max_tokens=500),
                fallback,
                lang,
            )
        except Exception:
            pass
    return enforce(fallback, fallback, lang)
