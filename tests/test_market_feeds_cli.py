"""Offline tests: official/GDELT feeds, live fundamentals, and the CLI commands, with the network faked."""

import io
import json
import sys
import types

import pandas as pd
import pytest
from conftest import make_prices

from signaldesk import cli, config, market

RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>RBI keeps repo rate unchanged</title><link>https://rbi.org.in/p/1</link><pubDate>Fri, 05 Dec 2026</pubDate>
<description>&lt;p&gt;Policy stance: neutral.&lt;/p&gt;</description></item>
<item><title></title><link>https://rbi.org.in/p/2</link></item>
<item><title>Same title</title><link>https://rbi.org.in/p/3</link><description>Same title</description></item>
</channel></rss>"""


def _urlopen_by_url(routes):
    def fake(req, timeout=0):
        url = req.full_url if hasattr(req, "full_url") else req
        for key, body in routes.items():
            if key in url:
                if isinstance(body, Exception):
                    raise body
                return io.BytesIO(body)
        raise OSError("unrouted " + url)

    return fake


def test_rss_items_cleans_html_and_respects_limit(monkeypatch):
    monkeypatch.setattr(market.urllib.request, "urlopen", _urlopen_by_url({"rbi.org.in": RSS}))
    items = market._rss_items("https://rbi.org.in/x", n=2)
    assert len(items) == 2 and items[0]["desc"] == "Policy stance: neutral."


def test_rss_items_failure_returns_empty(monkeypatch):
    monkeypatch.setattr(market.urllib.request, "urlopen", _urlopen_by_url({"rbi.org.in": OSError("down")}))
    assert market._rss_items("https://rbi.org.in/x", n=3) == []


def test_official_docs_are_high_trust_and_skip_empty_titles(monkeypatch):
    monkeypatch.setattr(market.urllib.request, "urlopen", _urlopen_by_url({"rbi.org.in": RSS, "sebi.gov.in": RSS}))
    docs = market.official_docs()
    assert docs and all(d.trust >= 0.9 for d in docs)
    assert all(d.text.strip() for d in docs)  # the empty-title item is dropped
    assert {d.kind for d in docs} == {"macro", "regulatory"}
    assert "Policy stance: neutral." in docs[0].text
    same = [d for d in docs if d.text.startswith("Same title")]
    assert same and same[0].text == "Same title"  # description equal to title is not repeated


def test_official_docs_survive_all_feeds_down(monkeypatch):
    monkeypatch.setattr(market.urllib.request, "urlopen", _urlopen_by_url({}))
    assert market.official_docs() == []


GDELT = json.dumps(
    {
        "articles": [
            {
                "title": "Sensex <b>rallies</b> on bank stocks",
                "url": "https://x.example/a",
                "domain": "livemint.com",
                "seendate": "20261205T101500Z",
            },
            {"title": "", "url": "https://x.example/b", "domain": "x.example"},
            {"title": "Nifty ends flat", "domain": "business-standard.com"},
        ]
    }
).encode()


def test_gdelt_docs_parse_and_trust_domains(monkeypatch):
    monkeypatch.setattr(market.urllib.request, "urlopen", _urlopen_by_url({"gdeltproject": GDELT}))
    docs = market.gdelt_docs(n=5)
    assert [d.text for d in docs] == ["Sensex rallies on bank stocks", "Nifty ends flat"]
    assert docs[0].source == "livemint.com (via GDELT)" and docs[0].kind == "macro"
    assert all(0 < d.trust <= 1 for d in docs)


def test_gdelt_failure_and_garbage(monkeypatch):
    monkeypatch.setattr(
        market.urllib.request, "urlopen", _urlopen_by_url({"gdeltproject": b"<html>rate limited</html>"})
    )
    assert market.gdelt_docs() == []
    monkeypatch.setattr(market.urllib.request, "urlopen", _urlopen_by_url({"gdeltproject": OSError("timeout")}))
    assert market.gdelt_docs() == []


def _fake_yf(info, quarterly):
    tk = types.SimpleNamespace(info=info, quarterly_income_stmt=quarterly)
    return types.SimpleNamespace(Ticker=lambda t: tk)


def test_fetch_fundamentals_live_parses_and_caches(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    q = pd.DataFrame(
        {pd.Timestamp("2026-09-30"): [6.4e11, 1.3e11], pd.Timestamp("2026-06-30"): [6.2e11, 1.2e11]},
        index=["Total Revenue", "Net Income"],
    )
    monkeypatch.setitem(sys.modules, "yfinance", _fake_yf({"trailingPE": 24.0, "profitMargins": 0.21, "ignored": 5}, q))
    d = market.fetch_fundamentals("TCS.NS", live=True)
    assert d["trailingPE"] == 24.0 and "ignored" not in d
    assert d["revenue"] == 6.4e11 and d["revenue_prev"] == 6.2e11 and d["quarter_end"] == "2026-09-30"
    assert (tmp_path / "fundamentals" / "TCS.NS.json").exists()
    text = market.fundamentals_doc("TCS.NS", live=False).text
    assert "Net profit margin: 21.0%" in text and "Quarterly net profit: 13,000 crore INR" in text


def test_fetch_fundamentals_live_failure_uses_cache_or_none(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)

    def boom(t):
        raise RuntimeError("yahoo down")

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=boom))
    assert market.fetch_fundamentals("ITC.NS", live=True) is None
    (tmp_path / "fundamentals").mkdir()
    (tmp_path / "fundamentals" / "ITC.NS.json").write_text('{"trailingPE": 20.0}')
    assert market.fetch_fundamentals("ITC.NS", live=True) == {"trailingPE": 20.0}
    (tmp_path / "fundamentals" / "BAD.NS.json").write_text("{not json")
    assert market.fetch_fundamentals("BAD.NS", live=False) is None


# ----------------------------------------------------------------------------- CLI


@pytest.fixture
def offline_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "PRICE_DIR", tmp_path / "prices")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "docs.sqlite")
    (tmp_path / "prices").mkdir()
    for i, t in enumerate([config.BENCHMARK, "TCS.NS", "INFY.NS"]):
        make_prices(500, seed=i + 1).to_csv(tmp_path / "prices" / (market._safe(t) + ".csv"))
    return tmp_path


def test_cli_backtest_prints_brier_for_cached_prices(offline_env, capsys):
    assert cli.main(["backtest", "--tickers", "TCS,INFY,NOPE"]) == 0
    out = capsys.readouterr().out
    assert out.count("Brier") == 2 and "NOPE.NS no data" in out and "vs coin-flip" in out


def test_cli_analyze_offline_rule_based_prints_report(offline_env, capsys):
    assert cli.main(["analyze", "--offline", "--no-llm", "--tickers", "TCS,INFY"]) == 0
    out = capsys.readouterr().out
    assert "SignalDesk" in out and "TCS.NS" in out and "Paper portfolio" in out
    assert "not investment advice" in out.lower()


def test_cli_analyze_json_is_valid_json(offline_env, capsys):
    assert cli.main(["analyze", "--offline", "--no-llm", "--tickers", "TCS", "--json", "--lang", "hi"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert set(report["forecasts"]) == {"TCS.NS"} and 0.25 <= report["forecasts"]["TCS.NS"]["probability"] <= 0.75


def test_cli_shock_scenarios_land_in_the_store(offline_env, capsys):
    from signaldesk.store import DocStore

    assert cli.main(["shock", "poison", "--ticker", "INFY.NS"]) == 0
    assert cli.main(["shock", "rate-hike"]) == 0
    out = capsys.readouterr().out
    assert "injected poison" in out and "injected rate-hike" in out
    assert len(DocStore().all()) == 2


def test_cli_ui_launches_streamlit(monkeypatch):
    calls = []
    monkeypatch.setattr(cli.subprocess, "call", lambda cmd: calls.append(cmd) or 0)
    assert cli.main(["ui"]) == 0
    assert calls[0][:4] == [sys.executable, "-m", "streamlit", "run"] and calls[0][-1].endswith("app.py")
