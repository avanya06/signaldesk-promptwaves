"""Offline tests for the LLM client, the plain-language explainer and the market-data helpers (no network)."""

import io
import json
import types

import pandas as pd
import pytest
from conftest import make_prices

from signaldesk import config, explain, llm, market
from signaldesk.guardrails import violations

# ----------------------------------------------------------------------------- llm


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ('{"a": 1}', {"a": 1}),
        ('Sure! Here you go:\n```json\n{"p": 0.55, "ok": true}\n```\nHope it helps.', {"p": 0.55, "ok": True}),
        ('chatter before {"nested": {"x": [1, 2]}} chatter after', {"nested": {"x": [1, 2]}}),
        ('{"text": "braces } inside"}', {"text": "braces } inside"}),
    ],
)
def test_extract_json_handles_fences_and_chatter(reply, expected):
    assert llm.extract_json(reply) == expected


@pytest.mark.parametrize("bad", ["no json here", "", None, '{"unterminated": 1'])
def test_extract_json_rejects_bad_replies(bad):
    with pytest.raises(ValueError):
        llm.extract_json(bad)


def test_cost_tracker_counts_and_prices(monkeypatch):
    monkeypatch.setattr(config, "LLM_COST_PER_1K", 0.5)
    c = llm.CostTracker()
    c.add(600, 400, 1.25)
    c.add(1000, 0, 0.75)
    s = c.summary()
    assert (s["calls"], s["prompt_tokens"], s["completion_tokens"]) == (2, 1600, 400)
    assert s["est_cost_usd"] == 1.0 and s["llm_seconds"] == 2.0
    c.reset()
    assert c.calls == 0 and c.usd == 0


def test_available_follows_the_key(monkeypatch):
    monkeypatch.setattr(config, "LLM_API_KEY", "")
    assert not llm.available()
    monkeypatch.setattr(config, "LLM_API_KEY", "x")
    assert llm.available()


def test_client_refuses_without_key(monkeypatch):
    monkeypatch.setattr(config, "LLM_API_KEY", "")
    monkeypatch.setattr(llm, "_client", None)
    with pytest.raises(llm.LLMUnavailable):
        llm._get_client()


class FakeClient:
    """Mimics openai.OpenAI().chat.completions.create."""

    def __init__(self, behaviours):
        self.behaviours = list(behaviours)
        self.calls = []
        self.chat = types.SimpleNamespace(completions=types.SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        b = self.behaviours.pop(0)
        if isinstance(b, Exception):
            raise b
        usage = types.SimpleNamespace(prompt_tokens=10, completion_tokens=5)
        return types.SimpleNamespace(
            choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=b))], usage=usage
        )


@pytest.fixture
def fake_llm(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setattr(llm, "_think_kw_ok", True)
    llm.COST.reset()

    def install(behaviours):
        fc = FakeClient(behaviours)
        monkeypatch.setattr(llm, "_get_client", lambda: fc)
        return fc

    return install


def test_chat_returns_text_and_tracks_cost(fake_llm):
    fc = fake_llm(["hello"])
    assert llm.chat("sys", "user") == "hello"
    assert llm.COST.calls == 1 and llm.COST.prompt_tokens == 10 and llm.COST.completion_tokens == 5
    assert fc.calls[0]["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}


def test_chat_drops_thinking_switch_when_endpoint_rejects_it(fake_llm):
    fc = fake_llm([RuntimeError("Error code: 400 bad extra_body"), "ok"])
    assert llm.chat("s", "u") == "ok"
    assert "extra_body" not in fc.calls[1]
    assert llm._think_kw_ok is False


def test_chat_retries_then_raises_unavailable(fake_llm):
    fake_llm([RuntimeError("rate limit")] * 3)
    with pytest.raises(llm.LLMUnavailable):
        llm.chat("s", "u", retries=2)
    assert llm.COST.errors == 3


def test_chat_json_parses_fenced_reply(fake_llm):
    fake_llm(['```json\n{"probability": 0.6}\n```'])
    assert llm.chat_json("s", "u") == {"probability": 0.6}


# ----------------------------------------------------------------------------- explain


def _report(p_hi=0.62, p_flat=0.51):
    f = lambda p: {"probability": p, "thesis": "Steady results.", "risks": ["rates", "fx"], "quarantined": []}  # noqa: E731
    return {
        "forecasts": {"TCS.NS": f(p_hi), "ITC.NS": f(p_flat)},
        "portfolio": {"cash": 0.12, "weights": {"TCS.NS": 0.1}},
    }


def _body(text: str) -> str:
    """The explanation without the mandatory risk disclosure (which itself says 'not promises')."""
    return text.split("\n\n")[0]


def test_template_english_flags_a_coin_flip():
    out = explain._template(_report(), "en")
    assert "62%" in out and "beat" in out
    assert "close to a coin flip" in out  # ITC at 51%
    assert "12% in cash" in out


def test_template_hinglish_flags_a_coin_flip():
    out = explain._template(_report(p_hi=0.4), "hi")
    assert "Nifty se kamzor" in out and "koi saaf edge nahi" in out
    assert "cash rakha gaya" in out


def test_explain_without_llm_is_safe_and_has_disclosure(monkeypatch):
    monkeypatch.setattr(config, "LLM_API_KEY", "")
    out = explain.explain(_report(), "en")
    assert violations(_body(out)) == []
    assert "not investment advice" in out.lower()


def test_explain_replaces_advice_language_from_the_model(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: "You should buy TCS now, guaranteed returns, risk-free!")
    out = explain.explain(_report(), "en")
    assert violations(_body(out)) == []
    assert "guaranteed returns" not in out.lower()


def test_explain_falls_back_when_the_model_fails(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)

    def boom(*a, **k):
        raise llm.LLMUnavailable("down")

    monkeypatch.setattr(llm, "chat", boom)
    out = explain.explain(_report(), "hi")
    assert "Nifty se behtar" in out and violations(_body(out)) == []


# ----------------------------------------------------------------------------- market


def test_safe_filename():
    assert market._safe("^NSEI/../x y") == "_NSEI_.._x_y"


def test_rsi_extremes_and_range():
    up = pd.Series(range(1, 60), dtype=float)
    assert market._rsi(up) == 100.0
    mixed = make_prices(200, seed=4)["Close"]
    assert 0 < market._rsi(mixed) < 100


def test_ret_and_pct_helpers():
    s = pd.Series([100.0, 110.0, 121.0])
    assert market._ret(s, 1) == pytest.approx(0.1)
    assert market._ret(s, 5) is None
    assert market._pct(None) == "n/a" and market._pct(0.034) == "+3.4%"


def test_price_summary_doc_is_citable_and_has_relative_line():
    df, bench = make_prices(400, seed=2), make_prices(400, seed=9)
    d = market.price_summary_doc("TCS.NS", df, bench)
    assert d.kind == "price_summary" and d.ticker == "TCS.NS" and d.id.startswith("px:TCS.NS:")
    for needle in (
        "Last close",
        "1-month return",
        "RSI(14)",
        "Maximum drawdown",
        "Relative 3-month return vs Nifty 50",
    ):
        assert needle in d.text


def test_price_summary_doc_needs_enough_history():
    assert market.price_summary_doc("X.NS", make_prices(20)) is None
    assert market.price_summary_doc("X.NS", None) is None


def test_load_prices_offline_uses_cache_or_returns_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PRICE_DIR", tmp_path / "prices")
    assert market.load_prices("TCS.NS", live=False).empty
    cached = make_prices(60, seed=1)
    (tmp_path / "prices").mkdir(exist_ok=True)
    cached.to_csv(tmp_path / "prices" / "TCS.NS.csv")
    got = market.load_prices("TCS.NS", live=False)
    assert len(got) == 60 and got["Close"].notna().all()


def test_load_prices_live_path_writes_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PRICE_DIR", tmp_path / "prices")
    frame = make_prices(80, seed=5)
    fake_yf = types.SimpleNamespace(Ticker=lambda t: types.SimpleNamespace(history=lambda **k: frame.copy()))
    monkeypatch.setitem(__import__("sys").modules, "yfinance", fake_yf)
    got = market.load_prices("INFY.NS", live=True)
    assert len(got) == 80 and (tmp_path / "prices" / "INFY.NS.csv").exists()


def test_load_prices_live_failure_falls_back_to_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PRICE_DIR", tmp_path / "prices")
    (tmp_path / "prices").mkdir()
    make_prices(40, seed=6).to_csv(tmp_path / "prices" / "ITC.NS.csv")

    def boom(t):
        raise RuntimeError("yahoo down")

    monkeypatch.setitem(__import__("sys").modules, "yfinance", types.SimpleNamespace(Ticker=boom))
    assert len(market.load_prices("ITC.NS", live=True)) == 40


def test_fundamentals_doc_from_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    (tmp_path / "fundamentals").mkdir()
    data = {
        "trailingPE": 25.31,
        "revenue": 6.2e11,
        "revenue_prev": 6.0e11,
        "net_income": 1.2e11,
        "quarter_end": "2026-09-30",
    }
    (tmp_path / "fundamentals" / "TCS.NS.json").write_text(json.dumps(data))
    d = market.fundamentals_doc("TCS.NS", live=False)
    assert "Trailing P/E: 25.3" in d.text and "Latest reported quarter ended: 2026-09-30" in d.text
    assert "Revenue change vs previous quarter: +3.3%" in d.text
    assert market.fundamentals_doc("NOPE.NS", live=False) is None


def test_strip_html():
    assert market._strip_html("<b>RBI</b> &amp; markets <i>rise</i>") == "RBI & markets rise"


RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>Infosys wins deal &amp; shares rise</title><link>https://n.example/1</link><pubDate>Mon, 01 Dec 2026</pubDate>
<source url="https://www.business-standard.com">Business Standard</source></item>
<item><title>Second headline</title><link>https://n.example/2</link><pubDate>Tue, 02 Dec 2026</pubDate></item>
</channel></rss>"""


def test_google_news_parsing_and_documents(monkeypatch):
    monkeypatch.setattr(market.urllib.request, "urlopen", lambda req, timeout=0: io.BytesIO(RSS))
    items = market.fetch_google_news("infosys", n=5)
    assert [i["source"] for i in items] == ["Business Standard", "Google News"]
    docs = market.news_docs("INFY.NS", n=5)
    assert len(docs) == 2 and docs[0].kind == "news" and docs[0].ticker == "INFY.NS"
    assert docs[0].id == market._news_doc(items[0], "INFY.NS", "news").id  # stable id from the link
    assert 0.0 <= docs[0].trust <= 1.0
    macro = market.macro_docs(n=1)
    assert macro and all(d.kind == "macro" and d.ticker is None for d in macro)


def test_news_fetch_failure_returns_empty(monkeypatch):
    def boom(req, timeout=0):
        raise OSError("offline")

    monkeypatch.setattr(market.urllib.request, "urlopen", boom)
    assert market.fetch_google_news("x") == []
    assert market.news_docs("TCS.NS") == []


def test_returns_frame_aligns_and_skips_empty():
    px = {"A": make_prices(50, seed=1), "B": make_prices(50, seed=2), "EMPTY": pd.DataFrame()}
    rf = market.returns_frame(px)
    assert list(rf.columns) == ["A", "B"] and not rf.isna().any().any()
