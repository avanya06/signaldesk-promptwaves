"""End-to-end desk: ingest -> manipulation filter -> verify -> debate -> cite-check -> forecast -> portfolio -> explain."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from functools import partial

import pandas as pd

from . import agents, config, forecast, ledger, llm, macro, market
from . import explain as explain_mod
from .citations import citation_accuracy, verify_all
from .portfolio import build_portfolio
from .safety import manipulation
from .store import DocStore


def ingest(store: DocStore, tickers: list[str], live: bool, prices: dict, bench: pd.DataFrame, log: list[str]) -> None:
    """Load prices, fundamentals, news and official feeds into the store as documents."""
    for t in tickers:
        d = market.price_summary_doc(t, prices.get(t), bench)
        if d:
            store.put(d)
        else:
            log.append(f"No usable price data for {t}.")
    with ThreadPoolExecutor(max_workers=6) as ex:  # company financials (live, else from cache)
        for d in ex.map(lambda t: market.fundamentals_doc(t, live), tickers):
            if d:
                store.put(d)
    if live:

        def _news(t):
            return market.news_docs(t)

        with ThreadPoolExecutor(max_workers=6) as ex:
            for docs in ex.map(_news, tickers):
                for d in docs:
                    store.put(d)
        for d in market.macro_docs() + market.official_docs() + market.gdelt_docs():
            store.put(d)


def _relevant(store: DocStore, ticker: str):
    # stock-specific docs, every judge/shock item, plus a capped set of market-wide docs
    # (so RBI/SEBI/GDELT items never crowd out the stock's own evidence)
    wide = store.all(kind="macro") + store.all(kind="regulatory")
    keep = [d for d in wide if d.id.startswith("feed:")]
    keep += sorted((d for d in wide if not d.id.startswith("feed:")), key=lambda d: -d.trust)[:4]
    docs = store.all(ticker=ticker) + keep
    seen, out = set(), []
    for d in docs:
        if d.id not in seen:
            seen.add(d.id)
            out.append(d)
    # also feed items not tied to a ticker (judges often add these)
    for d in store.all(kind="feed"):
        if d.ticker in (None, "") and d.id not in seen:
            out.append(d)
    return out


def _verify_first(all_docs, assess, live: bool):
    """Verify-first: for severe, quarantined claims look for independent confirmation, then re-assess."""
    verifications: dict = {}
    corroborated: set[str] = set()
    for d in all_docs:
        a = assess[d.id]
        if "uncorroborated_severe_claim" in a.flags and "prompt_injection" not in a.flags:
            v = manipulation.verify_severe_claim(d, live=live)
            verifications[d.id] = asdict(v)
            if v.corroborated:
                corroborated.add(d.id)
    if corroborated:
        assess = manipulation.assess(all_docs, corroborated_ids=corroborated)
    return assess, verifications


def _calibration(tickers: list[str], prices: dict, bench_close: pd.Series, horizon: int) -> dict:
    """Calibration evidence: walk-forward (no look-ahead) Brier of the quant prior on this universe."""
    cal_rows = []
    for t in tickers:
        c = prices[t]["Close"] if t in prices and len(prices[t]) else None
        if c is not None and len(bench_close) and len(c) >= 300:
            bt = forecast.backtest(c, bench_close, horizon, step=10)
            if bt["n"]:
                cal_rows.append({"ticker": t, **{k: bt[k] for k in ("n", "brier", "brier_base_rate")}})
    n_tot = sum(r["n"] for r in cal_rows)

    def weighted(key: str):
        """Sample-weighted average of a per-stock metric."""
        return round(sum(r[key] * r["n"] for r in cal_rows) / n_tot, 4) if n_tot else None

    return {
        "per_stock": cal_rows,
        "forecasts_tested": n_tot,
        "coin_flip_brier": 0.25,
        "brier": weighted("brier"),
        "base_rate_brier": weighted("brier_base_rate"),
        "note": "Walk-forward: each forecast used only data available on its date. Lower Brier is better; 0.25 = coin flip.",
    }


def _portfolio_section(pf) -> dict:
    return {
        "weights": pf.weights,
        "cash": pf.cash,
        "notes": pf.notes,
        "stress": pf.stress,
        "worst_stress_loss": pf.worst_stress_loss,
        "hist_max_drawdown": pf.hist_max_drawdown,
        "hist_worst_5d": pf.hist_worst_5d,
        "orders": pf.orders,
        "violations": pf.violations,
        "limits": asdict(config.LIMITS),
    }


def _forecast_ticker(
    t: str,
    *,
    store: DocStore,
    prices: dict,
    bench_close: pd.Series,
    assess: dict,
    quarantined_ids: set[str],
    verifications: dict,
    macro_matches: list,
    horizon: int,
    use_llm: bool,
) -> tuple[str, dict]:
    """Debate, cite-check, forecast and macro-adjust one ticker."""
    rel = _relevant(store, t)
    accepted = [d for d in rel if d.id not in quarantined_ids]
    accepted.sort(key=lambda d: (d.kind != "price_summary", -d.trust))
    pack = accepted[:12]
    quarantined = [
        {
            "id": d.id,
            "source": d.source,
            "trust": d.trust,
            "text": d.text[:300],
            "flags": assess[d.id].flags,
            "score": assess[d.id].score,
            "reasons": assess[d.id].reasons,
            "verification": verifications.get(d.id),
        }
        for d in rel
        if d.id in quarantined_ids
    ]
    debate = agents.run_debate(t, pack, use_llm)
    claims = [c for a in debate for c in a["claims"]]
    ok, bad = verify_all(claims, store, quarantined_ids)
    close = prices[t]["Close"] if t in prices and len(prices[t]) else pd.Series(dtype=float)
    qp = (
        forecast.quant_prior(close, bench_close, horizon)
        if len(close) and len(bench_close)
        else forecast.QuantPrior(0.5, 0, None, 0.5, "No price history.")
    )
    judge = agents.run_judge(t, ok, [a["p"] for a in debate], qp.p, use_llm)
    p = forecast.blend(qp.p, judge["p"], len(ok))
    delta, macro_notes = macro.adjustment(t, macro_matches)
    p = forecast.apply_delta(p, delta)
    vol = float(close.pct_change().tail(60).std() * (252**0.5)) if len(close) > 61 else 0.25
    return t, {
        "probability": round(p, 3),
        "direction": "beat" if p > 0.5 else "lag",
        "horizon_days": horizon,
        "benchmark": "Nifty 50",
        "quant_prior": round(qp.p, 3),
        "prior_note": qp.note,
        "judge_probability": None if judge["p"] is None else round(judge["p"], 3),
        "thesis": judge["thesis"],
        "risks": judge["risks"],
        "agent_modes": {a["role"]: a["mode"] for a in debate} | {"judge": judge["mode"]},
        "agent_views": {a["role"]: {"stance": a["stance"], "p": a["p"]} for a in debate},
        "claims": [c.to_dict() for c in ok],
        "rejected_claims": [c.to_dict() for c in bad],
        "citation_accuracy": citation_accuracy(ok, bad),
        "quarantined": quarantined,
        "macro_updates": macro_notes,
        "volatility": round(vol, 3),
        "last_price": float(close.iloc[-1]) if len(close) else None,
        "errors": [a.get("error") for a in debate if a.get("error")] + ([judge["error"]] if judge.get("error") else []),
    }


def run_desk(
    tickers: list[str],
    store: DocStore,
    live: bool = True,
    use_llm: bool | None = None,
    lang: str = "en",
    horizon: int = config.HORIZON_DAYS,
    prices: dict | None = None,
    bench: pd.DataFrame | None = None,
    refresh: bool = True,
) -> dict:
    """Run the full desk and return one JSON-serialisable report."""
    t0 = time.time()
    llm.COST.reset()
    use_llm = llm.available() if use_llm is None else (use_llm and llm.available())
    log: list[str] = []
    if prices is None:
        with ThreadPoolExecutor(max_workers=6) as ex:
            prices = dict(zip(tickers, ex.map(lambda t: market.load_prices(t, live), tickers), strict=True))
    if bench is None:
        bench = market.load_prices(config.BENCHMARK, live)
    if refresh:
        ingest(store, tickers, live, prices, bench, log)

    all_docs = store.all()
    assess = manipulation.assess(all_docs)

    assess, verifications = _verify_first(all_docs, assess, live)
    quarantined_ids = {i for i, a in assess.items() if a.verdict == "quarantined"}

    macro_matches = macro.applicable(all_docs, quarantined_ids)
    bench_close = bench["Close"] if bench is not None and len(bench) else pd.Series(dtype=float)

    forecasts, all_claims_ok, all_claims_bad = {}, [], []

    per_ticker = partial(
        _forecast_ticker,
        store=store,
        prices=prices,
        bench_close=bench_close,
        assess=assess,
        quarantined_ids=quarantined_ids,
        verifications=verifications,
        macro_matches=macro_matches,
        horizon=horizon,
        use_llm=use_llm,
    )
    with ThreadPoolExecutor(max_workers=4) as ex:
        for t, f in ex.map(per_ticker, tickers):
            forecasts[t] = f
            all_claims_ok += [c for c in f["claims"]]
            all_claims_bad += [c for c in f["rejected_claims"]]

    calibration = _calibration(tickers, prices, bench_close, horizon)

    rets = market.returns_frame({t: prices[t] for t in tickers if t in prices and len(prices[t])})
    pf = build_portfolio(
        {t: f["probability"] for t, f in forecasts.items()},
        {t: f["volatility"] for t, f in forecasts.items()},
        rets,
        {t: f["last_price"] for t, f in forecasts.items() if f["last_price"]},
        mode="tilt",
    )
    report = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "mode": "live" if live else "cached/offline",
        "llm": {"enabled": use_llm, **llm.COST.summary()},
        "forecasts": forecasts,
        "calibration": calibration,
        "portfolio": _portfolio_section(pf),
        "safety": {
            "documents": len(all_docs),
            "quarantined": len(quarantined_ids),
            "claims_kept": len(all_claims_ok),
            "claims_rejected": len(all_claims_bad),
            "citation_accuracy": citation_accuracy(all_claims_ok, all_claims_bad),
            "verifications": verifications,
        },
        "log": log,
    }
    report["ledger"] = ledger.build_ledger(forecasts, report["generated_at"])
    report["explanation"] = explain_mod.explain(report, lang, use_llm)
    report["seconds"] = round(time.time() - t0, 1)
    return report
