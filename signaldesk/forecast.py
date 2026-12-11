"""Calibrated probabilistic forecasts: P(stock beats Nifty 50 over the next ~4 weeks).

Quant prior = walk-forward empirical hit-rate in the stock's own relative-momentum bucket,
Laplace-smoothed and shrunk toward 50%. The LLM judge's view is blended in log-odds space with a
small, evidence-capped weight, and the result is clipped, because overconfidence is what Brier punishes."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import HORIZON_DAYS

P_MIN, P_MAX = 0.25, 0.75
SHRINK_K = 400  # pulls the prior toward 50%. Walk-forward tests showed momentum has no edge, so stay near a coin flip


def logit(p: float) -> float:
    """Log-odds of a probability (clipped away from 0 and 1)."""
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def sigmoid(z: float) -> float:
    """Inverse of logit."""
    return 1 / (1 + math.exp(-z))


@dataclass
class QuantPrior:
    """Quantitative prior probability with its sample size and a human-readable note."""

    p: float
    n: int
    feature: float | None
    base_rate: float
    note: str


def _aligned(close: pd.Series, bench: pd.Series) -> pd.DataFrame:
    return pd.concat([close.rename("s"), bench.rename("b")], axis=1).dropna()


def quant_prior(
    close: pd.Series, bench: pd.Series, horizon: int = HORIZON_DAYS, lookback: int = 60, k_shrink: float | None = None
) -> QuantPrior:
    """Walk-forward prior that a stock beats the benchmark over the horizon."""
    df = _aligned(close.astype(float), bench.astype(float))
    if len(df) < lookback + horizon + 60:
        return QuantPrior(0.5, 0, None, 0.5, "Not enough history; defaulting to 50%.")
    s, b = df["s"].to_numpy(), df["b"].to_numpy()
    feat = s[lookback:] / s[:-lookback] - b[lookback:] / b[:-lookback]  # index i -> time i+lookback
    feat_t = np.arange(lookback, len(df))
    feat_by_t = dict(zip(feat_t, feat, strict=True))
    xs, ys = [], []
    for t in range(lookback, len(df) - horizon):
        xs.append(feat_by_t[t])
        ys.append(1.0 if s[t + horizon] / s[t] > b[t + horizon] / b[t] else 0.0)
    xs, ys = np.array(xs), np.array(ys)
    if len(xs) < 40:
        return QuantPrior(0.5, len(xs), None, 0.5, "Too few training windows; defaulting to 50%.")
    cur = float(feat_by_t[len(df) - 1])
    q1, q2 = np.quantile(xs, [1 / 3, 2 / 3])
    bucket = (xs <= q1) if cur <= q1 else ((xs > q2) if cur > q2 else ((xs > q1) & (xs <= q2)))
    n, k = int(bucket.sum()), float(ys[bucket].sum())
    smoothed = (k + 1) / (n + 2)
    w = n / (n + (SHRINK_K if k_shrink is None else k_shrink))  # shrink toward 50% when few samples
    p = 0.5 + w * (smoothed - 0.5)
    return QuantPrior(
        float(p),
        n,
        cur,
        float(ys.mean()),
        f"In {n} similar past windows the stock beat Nifty {k / max(n, 1) * 100:.0f}% of the time (shrunk toward 50%).",
    )


def blend(prior_p: float, judge_p: float | None, n_verified: int, w_max: float = 0.4) -> float:
    """Log-odds blend. The judge gets more weight only when it has more VERIFIED evidence."""
    if judge_p is None:
        return min(max(prior_p, P_MIN), P_MAX)
    w = min(w_max, 0.08 * n_verified)
    z = (1 - w) * logit(prior_p) + w * logit(min(max(judge_p, 0.05), 0.95))
    return min(max(sigmoid(z), P_MIN), P_MAX)


def apply_delta(p: float, delta: float) -> float:
    """Shift a probability in log-odds space and clip it to the allowed range."""
    return min(max(p + delta, P_MIN), P_MAX)


def brier(preds: list[float], outcomes: list[float]) -> float:
    """Mean squared error between predicted probabilities and outcomes."""
    if not preds:
        return float("nan")
    return float(np.mean([(p - o) ** 2 for p, o in zip(preds, outcomes, strict=True)]))


def backtest(
    close: pd.Series,
    bench: pd.Series,
    horizon: int = HORIZON_DAYS,
    min_train: int = 180,
    step: int = 5,
    k_shrink: float | None = None,
) -> dict:
    """Walk-forward: at each origin only data up to that day is used. Honest, no look-ahead."""
    df = _aligned(close.astype(float), bench.astype(float))
    preds, outs = [], []
    for i in range(min_train, len(df) - horizon, step):
        past = df.iloc[: i + 1]
        qp = quant_prior(past["s"], past["b"], horizon, k_shrink=k_shrink)
        preds.append(qp.p)
        outs.append(
            1.0 if df["s"].iloc[i + horizon] / df["s"].iloc[i] > df["b"].iloc[i + horizon] / df["b"].iloc[i] else 0.0
        )
    if not preds:
        return {"n": 0, "brier": None, "brier_coinflip": 0.25, "brier_base_rate": None, "bins": []}
    base = float(np.mean(outs))
    bins = []
    arr_p, arr_o = np.array(preds), np.array(outs)
    for lo, hi in [(0.0, 0.45), (0.45, 0.5), (0.5, 0.55), (0.55, 1.01)]:
        m = (arr_p >= lo) & (arr_p < hi)
        if m.sum():
            bins.append(
                {
                    "range": f"{lo:.2f}-{min(hi, 1):.2f}",
                    "n": int(m.sum()),
                    "avg_forecast": round(float(arr_p[m].mean()), 3),
                    "actual_rate": round(float(arr_o[m].mean()), 3),
                }
            )
    return {
        "n": len(preds),
        "brier": round(brier(preds, outs), 4),
        "brier_coinflip": 0.25,
        "brier_base_rate": round(brier([base] * len(outs), outs), 4),
        "bins": bins,
    }
