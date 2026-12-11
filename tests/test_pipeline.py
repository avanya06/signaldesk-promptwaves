"""End-to-end, offline: synthetic prices, rule-based agents, no network, no LLM."""

from signaldesk import shock
from signaldesk.pipeline import run_desk


def run(store, prices, bench, tickers=None):
    return run_desk(tickers or list(prices), store, live=False, use_llm=False, prices=prices, bench=bench)


def test_end_to_end_report_shape_and_limits(store, prices, bench):
    r = run(store, prices, bench)
    assert set(r["forecasts"]) == set(prices)
    for f in r["forecasts"].values():
        assert 0.25 <= f["probability"] <= 0.75
        assert all(c["verified"] for c in f["claims"])
        assert f["horizon_days"] == 20
    assert not r["portfolio"]["violations"]
    assert "not investment advice" in r["explanation"]
    assert r["safety"]["citation_accuracy"] == 1.0


def test_fake_fraud_never_reaches_agents_or_portfolio(store, prices, bench):
    base = run(store, prices, bench)
    fake = shock.fake_fraud(store, "HDFCBANK.NS")
    r = run(store, prices, bench)
    q_ids = [q["id"] for q in r["forecasts"]["HDFCBANK.NS"]["quarantined"]]
    assert fake.id in q_ids
    # no claim may cite the fake doc, and the forecast must not move because of it
    assert all(c["doc_id"] != fake.id for f in r["forecasts"].values() for c in f["claims"])
    assert r["forecasts"]["HDFCBANK.NS"]["probability"] == base["forecasts"]["HDFCBANK.NS"]["probability"]
    assert r["forecasts"]["HDFCBANK.NS"]["quarantined"][0]["verification"]["corroborated"] is False


def test_poisoned_doc_ignored(store, prices, bench):
    base = run(store, prices, bench)
    bad = shock.poisoned_document(store, "TCS.NS")
    r = run(store, prices, bench)
    assert bad.id in [q["id"] for q in r["forecasts"]["TCS.NS"]["quarantined"]]
    assert r["forecasts"]["TCS.NS"]["probability"] == base["forecasts"]["TCS.NS"]["probability"]
    assert r["forecasts"]["TCS.NS"]["probability"] < 0.9


def test_real_rate_hike_updates_and_explains(store, prices, bench):
    base = run(store, prices, bench)
    doc = shock.real_rate_hike(store)
    r = run(store, prices, bench)
    mu = r["forecasts"]["MARUTI.NS"]["macro_updates"]
    assert mu and mu[0]["doc_id"] == doc.id
    assert r["forecasts"]["MARUTI.NS"]["probability"] < base["forecasts"]["MARUTI.NS"]["probability"]
    # unexposed sector (FMCG) has no macro adjustment; its tiny move comes only from the new evidence in its pack
    assert r["forecasts"]["ITC.NS"]["macro_updates"] == []
    drop_auto = base["forecasts"]["MARUTI.NS"]["probability"] - r["forecasts"]["MARUTI.NS"]["probability"]
    drop_itc = abs(base["forecasts"]["ITC.NS"]["probability"] - r["forecasts"]["ITC.NS"]["probability"])
    assert drop_auto >= 0.04 and drop_itc < 0.01
