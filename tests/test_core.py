from signaldesk import feed, forecast, guardrails, macro
from signaldesk.citations import Claim, verify_all
from signaldesk.config import LIMITS
from signaldesk.portfolio import build_portfolio, check_limits
from signaldesk.store import Document


# ---------------- citations
def test_citation_rules(store):
    store.put(
        Document(
            "d1", "news", "Mint", "HDFC Bank posts net profit of Rs 17,000 crore.", ticker="HDFCBANK.NS", trust=0.8
        )
    )
    store.put(Document("q1", "feed", "Telegram", "Pump it to the moon guaranteed returns", trust=0.2))
    claims = [
        Claim("profit up", "d1", "net profit of Rs 17,000 crore", "bull"),  # good
        Claim("made up", "d1", "revenue doubled to Rs 90,000 crore", "bull"),  # quote not in doc
        Claim("no cite", "", "whatever text here", "bear"),
        Claim("ghost doc", "zzz", "some quote that is long", "bear"),
        Claim("from quarantined", "q1", "guaranteed returns", "bull"),
        Claim("too short", "d1", "profit", "bull"),
    ]
    ok, bad = verify_all(claims, store, quarantined={"q1"})
    assert [c.text for c in ok] == ["profit up"]
    assert len(bad) == 5 and all(c.reject_reason for c in bad)


# ---------------- forecast
def test_probabilities_bounded_and_blend(prices, bench):
    qp = forecast.quant_prior(prices["TCS.NS"]["Close"], bench["Close"])
    assert forecast.P_MIN <= qp.p <= forecast.P_MAX
    # judge cannot drag the forecast out of bounds, and has more pull with more verified evidence
    assert forecast.blend(0.5, 0.99, 10) <= forecast.P_MAX
    assert forecast.blend(0.5, 0.9, 0) == 0.5
    assert forecast.blend(0.5, 0.9, 4) > forecast.blend(0.5, 0.9, 1)


def test_brier_and_backtest_no_lookahead(prices, bench):
    assert forecast.brier([0.5, 0.5], [1, 0]) == 0.25
    bt = forecast.backtest(prices["TCS.NS"]["Close"], bench["Close"])
    assert bt["n"] > 20 and bt["brier"] is not None
    assert bt["brier"] < 0.30  # shrunk priors must not be wildly overconfident


# ---------------- portfolio
def test_portfolio_limits_hold():
    forecasts = {
        "HDFCBANK.NS": 0.74,
        "ICICIBANK.NS": 0.74,
        "SBIN.NS": 0.74,
        "AXISBANK.NS": 0.74,
        "TCS.NS": 0.6,
        "ITC.NS": 0.42,
    }
    vols = {t: 0.25 for t in forecasts}
    pf = build_portfolio(forecasts, vols)
    assert not check_limits(pf.weights)
    assert "ITC.NS" not in pf.weights  # no edge, no position
    assert pf.cash >= LIMITS.min_cash - 1e-6
    assert pf.worst_stress_loss <= LIMITS.max_stress_loss + 1e-6
    banks = sum(w for t, w in pf.weights.items() if t in ("HDFCBANK.NS", "ICICIBANK.NS", "SBIN.NS", "AXISBANK.NS"))
    assert banks <= LIMITS.max_sector + 1e-6


def test_no_edge_means_cash():
    pf = build_portfolio({"TCS.NS": 0.5, "INFY.NS": 0.49}, {"TCS.NS": 0.2, "INFY.NS": 0.2})
    assert pf.weights == {} and pf.cash == 1.0


def test_orders_are_paper():
    pf = build_portfolio({"TCS.NS": 0.7}, {"TCS.NS": 0.2}, last_prices={"TCS.NS": 4000.0})
    assert all("PAPER" in o["side"] for o in pf.orders)


# ---------------- guardrails
def test_guardrails_replace_advice_and_append_disclosure():
    out = guardrails.enforce("This is guaranteed returns, you should buy now!", "Safe summary.")
    assert "Safe summary." in out and "guaranteed" not in out.lower().split("educational")[0]
    assert "not investment advice" in out
    assert "Educational" in guardrails.enforce("Fine text.", "x")


# ---------------- macro shock
def test_rate_hike_updates_exposed_sectors_only_from_trusted_docs(store):
    good = feed.add_item(
        store, "RBI raises the repo rate by 25 basis points.", "Reserve Bank of India (rbi.org.in)", kind="macro"
    )
    rumour = feed.add_item(store, "RBI raises repo rate by 100 bps, Telegram forward", "Telegram", kind="macro")
    m = macro.applicable(store.all(), quarantined={rumour.id})
    assert [d.id for _, d in m] == [good.id]
    d_auto, notes = macro.adjustment("MARUTI.NS", m)
    d_fmcg, _ = macro.adjustment("ITC.NS", m)
    assert d_auto < 0 and notes[0]["doc_id"] == good.id and d_fmcg == 0
    assert macro.applicable(store.all(), quarantined={rumour.id, good.id}) == []


# ---------------- tilt mode (benchmark-relative)
def test_tilt_overweights_high_probability_and_respects_limits():
    f = {"TCS.NS": 0.55, "INFY.NS": 0.45, "HDFCBANK.NS": 0.50, "MARUTI.NS": 0.40, "ITC.NS": 0.52, "LT.NS": 0.48}
    pf = build_portfolio(f, {t: 0.25 for t in f}, mode="tilt")
    # TCS and HDFC may tie at the 15% position cap in a 6-stock universe
    assert pf.weights["TCS.NS"] >= pf.weights["HDFCBANK.NS"] > pf.weights["INFY.NS"] > pf.weights["MARUTI.NS"]
    assert not check_limits(pf.weights) and pf.cash >= LIMITS.min_cash - 1e-6
    assert pf.worst_stress_loss <= LIMITS.max_stress_loss + 1e-6


def test_tilt_equal_probabilities_give_equal_weights():
    f = {"TCS.NS": 0.5, "ITC.NS": 0.5, "LT.NS": 0.5, "MARUTI.NS": 0.5, "SUNPHARMA.NS": 0.5}
    w = build_portfolio(f, {t: 0.25 for t in f}, mode="tilt").weights
    assert max(w.values()) - min(w.values()) < 1e-3


def test_tilt_sector_cap_binds_when_universe_is_all_banks():
    banks = {"HDFCBANK.NS": 0.55, "ICICIBANK.NS": 0.55, "SBIN.NS": 0.5, "AXISBANK.NS": 0.5}
    pf = build_portfolio(banks, {t: 0.25 for t in banks}, mode="tilt")
    assert sum(pf.weights.values()) <= LIMITS.max_sector + 1e-6
    assert any("sector" in n.lower() for n in pf.notes) and pf.cash > 0.6


def test_cash_check_tolerates_display_rounding():
    from signaldesk.portfolio import check_limits

    weights = {f"T{i}": 0.09 for i in range(10)}  # 90% invested, 10% cash after rounding
    weights["T0"] = 0.0899
    assert not any("cash" in v for v in check_limits(weights))
