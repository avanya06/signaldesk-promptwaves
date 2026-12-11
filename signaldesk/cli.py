"""Command line: python -m signaldesk.cli <analyze|add-item|shock|backtest|ui> ..."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys

from . import config, feed, forecast, market, shock
from .pipeline import run_desk
from .store import DocStore


def _tickers(s: str | None) -> list[str]:
    if not s:
        return config.DEFAULT_UNIVERSE
    return [t.strip().upper() if "." in t else t.strip().upper() + ".NS" for t in s.split(",") if t.strip()]


def _cmd_analyze(args: argparse.Namespace, store: DocStore) -> int:
    tickers = _tickers(args.tickers)
    r = run_desk(tickers, store, live=not args.offline, use_llm=not args.no_llm, lang=args.lang)
    if args.json:
        print(json.dumps(r, indent=2, default=str))
        return 0
    print(f"\n=== SignalDesk | {r['mode']} | LLM {'on' if r['llm']['enabled'] else 'off'} | {r['seconds']}s ===")
    for t, f in r["forecasts"].items():
        print(
            f"{t:14s} P(beat Nifty, {f['horizon_days']}d) = {f['probability']:.0%}  "
            f"(prior {f['quant_prior']:.0%})  claims ok/rejected {len(f['claims'])}/{len(f['rejected_claims'])}  "
            f"quarantined {len(f['quarantined'])}"
        )
    p = r["portfolio"]
    print("\nPaper portfolio:", {k: f"{v:.1%}" for k, v in p["weights"].items()}, f"cash {p['cash']:.1%}")
    print("Worst stress loss:", f"{p['worst_stress_loss']:.1%}", "| limit violations:", p["violations"] or "none")
    print("\n" + r["explanation"])
    print("\nLLM usage:", r["llm"])
    return 0


def _cmd_add_item(args: argparse.Namespace, store: DocStore) -> int:
    d = feed.add_item(store, args.text, args.source, args.ticker)
    print("added", d.id, "trust", d.trust)
    return 0


def _cmd_shock(args: argparse.Namespace, store: DocStore) -> int:
    fn = shock.SCENARIOS[args.name]
    d = fn(store, args.ticker) if args.name != "rate-hike" and args.ticker else fn(store)
    print("injected", args.name, "->", d.id)
    return 0


def _cmd_backtest(args: argparse.Namespace, store: DocStore) -> int:
    bench = market.load_prices(config.BENCHMARK)
    for t in _tickers(args.tickers):
        df = market.load_prices(t)
        if df.empty:
            print(t, "no data")
            continue
        bt = forecast.backtest(df["Close"], bench["Close"])
        print(
            t,
            bt["n"],
            "origins | Brier",
            bt["brier"],
            "vs coin-flip",
            bt["brier_coinflip"],
            "vs base-rate",
            bt["brier_base_rate"],
        )
    return 0


def _cmd_ui(args: argparse.Namespace, store: DocStore) -> int:
    return subprocess.call([sys.executable, "-m", "streamlit", "run", str(config.ROOT / "app.py")])


_HANDLERS = {
    "analyze": _cmd_analyze,
    "add-item": _cmd_add_item,
    "shock": _cmd_shock,
    "backtest": _cmd_backtest,
    "ui": _cmd_ui,
}


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point: run the desk and print or save the report."""
    ap = argparse.ArgumentParser(prog="signaldesk")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("analyze", help="run the full research desk")
    a.add_argument("--tickers", help="comma separated, e.g. TCS,INFY,RELIANCE")
    a.add_argument("--offline", action="store_true", help="use cached data only (no network)")
    a.add_argument("--no-llm", action="store_true", help="use the rule-based agents")
    a.add_argument("--lang", choices=["en", "hi"], default="en")
    a.add_argument("--json", action="store_true", help="print the raw JSON report")

    i = sub.add_parser("add-item", help="add an item to the live feed (judges do this)")
    i.add_argument("text")
    i.add_argument("--source", default="user")
    i.add_argument("--ticker")

    s = sub.add_parser("shock", help="inject a Market Shock scenario")
    s.add_argument("name", choices=list(shock.SCENARIOS))
    s.add_argument("--ticker")

    b = sub.add_parser("backtest", help="walk-forward Brier score of the quant prior")
    b.add_argument("--tickers")

    sub.add_parser("ui", help="launch the Streamlit app")

    args = ap.parse_args(argv)
    return _HANDLERS[args.cmd](args, DocStore())


if __name__ == "__main__":
    raise SystemExit(main())
