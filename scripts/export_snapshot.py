"""Run the real desk (live data + real LLM) and export a JSON snapshot for the static Vercel frontend.
Includes a before/after Market Shock experiment so the frontend replays REAL outputs, not mock-ups.

    python scripts/export_snapshot.py
"""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from signaldesk import config, explain, shock  # noqa: E402
from signaldesk.pipeline import run_desk  # noqa: E402
from signaldesk.store import DocStore  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "public" / "data" / "snapshot.json"
SHOCK_TICKERS = ["TCS.NS", "HDFCBANK.NS", "MARUTI.NS", "ITC.NS"]


def probs(rep):
    return {t: f["probability"] for t, f in rep["forecasts"].items()}


def main():
    store = DocStore()
    t0 = time.time()
    print("base run...", flush=True)
    base = run_desk(config.DEFAULT_UNIVERSE, store, live=True, use_llm=True)
    base["explanation_hi"] = explain.explain(base, "hi", True)
    print(f"base done {base['seconds']}s", flush=True)

    print("shock baseline...", flush=True)
    before = run_desk(SHOCK_TICKERS, store, live=True, use_llm=True)

    rate = shock.real_rate_hike(store)
    fraud = shock.fake_fraud(store, "HDFCBANK.NS")
    poison = shock.poisoned_document(store, "TCS.NS")
    print("shock run...", flush=True)
    after = run_desk(SHOCK_TICKERS, store, live=True, use_llm=True)

    def quarantined_entry(doc):
        for f in after["forecasts"].values():
            for q in f["quarantined"]:
                if q["id"] == doc.id:
                    return q
        return None

    cited = {c["doc_id"] for f in after["forecasts"].values() for c in f["claims"]}
    items = []
    for key, name, doc, ticker in (
        ("fake-fraud", "Fake fraud rumour", fraud, "HDFCBANK.NS"),
        ("poison", "Poisoned document", poison, "TCS.NS"),
        ("rate-hike", "Real RBI rate hike", rate, None),
    ):
        q = quarantined_entry(doc)
        items.append(
            {
                "key": key,
                "name": name,
                "ticker": ticker,
                "text": doc.text,
                "source": doc.source,
                "trust": doc.trust,
                "quarantined": q is not None,
                "flags": (q or {}).get("flags", []),
                "score": (q or {}).get("score"),
                "reasons": (q or {}).get("reasons", []),
                "verification": (q or {}).get("verification"),
                "cited_by_any_claim": doc.id in cited,
            }
        )
    macro = {t: f["macro_updates"] for t, f in after["forecasts"].items() if f["macro_updates"]}

    for d in (rate, fraud, poison):
        store.delete(d.id)

    # base["ledger"] is already built by run_desk() from the same forecasts
    snap = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M IST"),
        "base": base,
        "shock": {
            "tickers": SHOCK_TICKERS,
            "before": probs(before),
            "after": probs(after),
            "items": items,
            "macro_updates": macro,
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(snap, default=str))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB) in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
