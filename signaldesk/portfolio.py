"""Risk-managed PAPER portfolio. Limits are enforced in code; the LLM never sizes positions.
No real money, no brokerage connection: output is a list of paper orders only."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import LIMITS, Limits, sector_of

# Stress scenarios: sector -> instantaneous shock (default applies to unlisted sectors)
SCENARIOS: dict[str, dict[str, float]] = {
    "Market crash (-10%)": {"*": -0.10},
    "Banking shock": {"Banks": -0.15, "*": -0.03},
    "Rate-hike shock": {"Auto": -0.08, "Industrials": -0.06, "Banks": -0.04, "*": -0.02},
    "IT / global slowdown": {"IT": -0.12, "*": -0.02},
}


@dataclass
class PortfolioResult:
    """Weights, cash, stress results and limit checks for the paper portfolio."""

    weights: dict[str, float]
    cash: float
    notes: list[str] = field(default_factory=list)
    stress: list[dict] = field(default_factory=list)
    worst_stress_loss: float = 0.0
    hist_max_drawdown: float | None = None
    hist_worst_5d: float | None = None
    orders: list[dict] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)


def check_limits(weights: dict[str, float], limits: Limits = LIMITS) -> list[str]:
    """Return any violations of position, sector and cash limits."""
    v = []
    for t, w in weights.items():
        if w > limits.max_position + 1e-9:
            v.append(f"{t} weight {w:.1%} > position limit {limits.max_position:.0%}")
    sectors: dict[str, float] = {}
    for t, w in weights.items():
        sectors[sector_of(t)] = sectors.get(sector_of(t), 0) + w
    for s, w in sectors.items():
        if w > limits.max_sector + 1e-9:
            v.append(f"{s} weight {w:.1%} > sector limit {limits.max_sector:.0%}")
    if 1 - sum(weights.values()) < limits.min_cash - 1e-3:  # weights are rounded to 0.1%
        v.append(f"cash {1 - sum(weights.values()):.1%} < minimum {limits.min_cash:.0%}")
    return v


def _scenario_loss(weights: dict[str, float], shocks: dict[str, float]) -> float:
    loss = 0.0
    for t, w in weights.items():
        loss += w * shocks.get(sector_of(t), shocks.get("*", 0.0))
    return -loss  # positive number = loss


def stress_test(weights: dict[str, float]) -> list[dict]:
    """Estimate portfolio loss under each stress scenario."""
    return [{"scenario": n, "portfolio_loss": round(_scenario_loss(weights, s), 4)} for n, s in SCENARIOS.items()]


def build_portfolio(
    forecasts: dict[str, float],
    vols: dict[str, float],
    returns: pd.DataFrame | None = None,
    last_prices: dict[str, float] | None = None,
    limits: Limits = LIMITS,
    mode: str = "conviction",
) -> PortfolioResult:
    """mode="conviction": only hold stocks with a clear forecast edge (else cash).
    mode="tilt": benchmark-relative. Start from an equal-weight core of the whole universe and tilt
    toward stocks with higher forecast probability, away from lower ones. Hard limits apply either way."""
    notes: list[str] = []
    investable = 1 - limits.min_cash
    if mode == "tilt" and forecasts:
        m = {t: min(2.0, max(0.25, 1 + 6 * (p - 0.5))) for t, p in forecasts.items()}  # 50% -> 1.0x, 40% -> 0.4x
        tot_m = sum(m.values())
        w = {t: investable * x / tot_m for t, x in m.items()}
        notes.append(
            f"Tilt mode: equal-weight core of {len(forecasts)} stocks, tilted by forecast "
            f"(overweight p>50%, underweight p<50%); {limits.min_cash:.0%} kept as cash."
        )
    else:
        # 1) edge-over-vol sizing, only for stocks with a meaningful positive edge
        raw = {t: (p - 0.5) / max(vols.get(t, 0.25), 0.10) for t, p in forecasts.items() if p - 0.5 >= 0.02}
        if not raw:
            return PortfolioResult(
                {}, 1.0, ["No stock had a forecast edge of at least 2 points; staying 100% in cash."]
            )
        total = sum(raw.values())
        w = {t: investable * r / total for t, r in raw.items()}

    # 2) hard caps (clip only: anything clipped goes to cash)
    for t in list(w):
        if w[t] > limits.max_position:
            notes.append(f"Capped {t} at {limits.max_position:.0%} (was {w[t]:.1%}).")
            w[t] = limits.max_position
    sectors: dict[str, list[str]] = {}
    for t in w:
        sectors.setdefault(sector_of(t), []).append(t)
    for s, members in sectors.items():
        tot = sum(w[t] for t in members)
        if tot > limits.max_sector:
            f = limits.max_sector / tot
            notes.append(f"Scaled {s} sector from {tot:.1%} to {limits.max_sector:.0%}.")
            for t in members:
                w[t] *= f

    # 3) stress-test and de-risk if the worst scenario breaches the limit
    stress = stress_test(w)
    worst = max(s["portfolio_loss"] for s in stress)
    if worst > limits.max_stress_loss:
        f = limits.max_stress_loss / worst
        notes.append(
            f"Worst stress loss {worst:.1%} > limit {limits.max_stress_loss:.0%}: scaled all positions by {f:.2f}."
        )
        w = {t: x * f for t, x in w.items()}
        stress = stress_test(w)
        worst = max(s["portfolio_loss"] for s in stress)

    w = {t: round(x, 4) for t, x in w.items() if x > 0.001}
    cash = round(1 - sum(w.values()), 4)

    res = PortfolioResult(w, cash, notes, stress, round(worst, 4))
    res.violations = check_limits(w, limits)

    # 4) historical risk of these weights
    if returns is not None and w:
        cols = [t for t in w if t in returns.columns]
        if cols:
            pr = sum(returns[t] * w[t] for t in cols)
            eq = (1 + pr).cumprod()
            res.hist_max_drawdown = round(float((eq / eq.cummax() - 1).min()), 4)
            res.hist_worst_5d = round(float((1 + pr).rolling(5).apply(np.prod, raw=True).min() - 1), 4)

    # 5) paper orders
    for t, x in sorted(w.items(), key=lambda kv: -kv[1]):
        notional = x * limits.virtual_capital
        px = (last_prices or {}).get(t)
        res.orders.append(
            {
                "ticker": t,
                "side": "BUY (PAPER)",
                "weight": x,
                "notional_inr": round(notional, 0),
                "qty": int(notional // px) if px else None,
                "sector": sector_of(t),
            }
        )
    return res
