"""Offline tests for the agent orchestration (LLM replies faked) and CLI argument handling."""

import pytest

from signaldesk import agents, cli, config, llm
from signaldesk.store import Document


def _doc(i="px:A.NS:1", kind="price_summary", text="1-month return: -4.0%\nRSI(14): 75.0", trust=0.9):
    return Document(id=i, kind=kind, source="Yahoo Finance (yfinance)", text=text, ticker="A.NS", trust=trust)


# ----------------------------------------------------------------------------- claim parsing


def test_claims_from_normalises_bad_model_output():
    raw = {
        "stance": "MOON",  # not a valid stance
        "probability_outperform": "1.7",  # out of range
        "claims": [{"text": "x" * 900, "doc_id": "d1", "quote": "q"}, "not a dict", None] + [{"text": "t"}] * 8,
    }
    claims, p, stance = agents._claims_from(raw, "bull")
    assert stance == "neutral" and p is None
    assert len(claims) <= 5 and all(isinstance(c.text, str) for c in claims)
    assert len(claims[0].text) == 400


def test_claims_from_accepts_good_output():
    claims, p, stance = agents._claims_from(
        {"stance": "Bullish", "probability_outperform": 0.62, "claims": [{"text": "t", "doc_id": "d", "quote": "q"}]},
        "bull",
    )
    assert (p, stance, claims[0].agent) == (0.62, "bullish", "bull")
    assert agents._claims_from({"probability_outperform": "abc"}, "bear")[1] is None


# ----------------------------------------------------------------------------- analysts


def test_rule_based_analysts_quote_real_lines_from_the_documents():
    docs = [_doc()]
    out = agents.run_analyst("bear", "A.NS", docs, use_llm=False)
    assert out["mode"] == "rules"
    for c in out["claims"]:
        assert c.quote in docs[0].text  # every offline claim is a verbatim quote
    assert out["stance"] in ("bearish", "neutral", "bullish")


def test_llm_analyst_success(monkeypatch):
    monkeypatch.setattr(
        llm,
        "chat_json",
        lambda *a, **k: {
            "stance": "bullish",
            "probability_outperform": 0.7,
            "claims": [{"text": "t", "doc_id": "px:A.NS:1", "quote": "RSI"}],
        },
    )
    out = agents.run_analyst("bull", "A.NS", [_doc()], use_llm=True)
    assert out["mode"] == "llm" and out["p"] == 0.7 and out["stance"] == "bullish"


def test_llm_analyst_failure_falls_back_to_rules_and_records_the_error(monkeypatch):
    def boom(*a, **k):
        raise llm.LLMUnavailable("rate limited")

    monkeypatch.setattr(llm, "chat_json", boom)
    out = agents.run_analyst("bull", "A.NS", [_doc()], use_llm=True)
    assert out["mode"] == "fallback" and "rate limited" in out["error"]


def test_debate_runs_all_three_roles():
    out = agents.run_debate("A.NS", [_doc()], use_llm=False)
    assert sorted(r["role"] for r in out) == ["bear", "bull", "risk"]


# ----------------------------------------------------------------------------- judge


def _claim(stance="bullish", text="Profit up."):
    return agents.Claim(text, "d1", "profit up", "bull", stance)


def test_judge_without_llm_uses_average_and_verified_claims_only():
    j = agents.run_judge(
        "A.NS", [_claim("bullish"), _claim("bearish", "Debt high.")], [0.6, 0.4, None], 0.5, use_llm=False
    )
    assert j["mode"] == "rules" and j["p"] == pytest.approx(0.5)
    assert "Debt high." in j["risks"] and "1 verified point(s) support" in j["thesis"]


def test_judge_with_llm(monkeypatch):
    monkeypatch.setattr(
        llm,
        "chat_json",
        lambda *a, **k: {"probability_outperform": 0.58, "thesis": "T" * 2000, "key_risks": ["a", "b"]},
    )
    j = agents.run_judge("A.NS", [_claim()], [0.6], 0.5, use_llm=True)
    assert j["mode"] == "llm" and j["p"] == 0.58 and len(j["thesis"]) == 900 and j["risks"] == ["a", "b"]


def test_judge_out_of_range_probability_is_dropped(monkeypatch):
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"probability_outperform": 3, "thesis": "t", "key_risks": []})
    assert agents.run_judge("A.NS", [_claim()], [0.6], 0.5, use_llm=True)["p"] is None


def test_judge_failure_falls_back(monkeypatch):
    def boom(*a, **k):
        raise ValueError("no JSON object in reply")

    monkeypatch.setattr(llm, "chat_json", boom)
    j = agents.run_judge("A.NS", [_claim()], [0.6], 0.5, use_llm=True)
    assert j["mode"] == "fallback" and "no JSON" in j["error"]


def test_judge_with_no_verified_claims_never_calls_the_model(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("judge must not run on zero verified claims")

    monkeypatch.setattr(llm, "chat_json", boom)
    j = agents.run_judge("A.NS", [], [0.55], 0.5, use_llm=True)
    assert j["mode"] == "rules" and j["risks"]


# ----------------------------------------------------------------------------- cli


def test_tickers_parsing(monkeypatch):
    assert cli._tickers("tcs, infy.ns ,") == ["TCS.NS", "INFY.NS"]
    assert cli._tickers(None) == config.DEFAULT_UNIVERSE


def test_cli_requires_text_for_add_item():
    with pytest.raises(SystemExit):
        cli.main(["add-item"])
