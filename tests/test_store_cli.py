"""Tests for the document store, citation checks, coordinated-post detection and the CLI."""

import pytest

from signaldesk import cli, feed
from signaldesk.citations import Claim, citation_accuracy, verify_all
from signaldesk.safety import manipulation
from signaldesk.store import Document


def _doc(i: str, text: str, source: str = "Telegram", trust: float = 0.2, ticker: str | None = "TCS.NS") -> Document:
    return Document(id=i, kind="feed", source=source, text=text, ticker=ticker, trust=trust)


def test_store_put_get_delete_roundtrip(store):
    d = _doc("a", "hello world")
    store.put(d)
    assert store.get("a").text == "hello world"
    store.delete("a")
    assert store.get("a") is None


def test_store_filters_by_ticker_and_kind(store):
    store.put(_doc("a", "x", ticker="TCS.NS"))
    store.put(_doc("b", "y", ticker="INFY.NS"))
    assert [d.id for d in store.all(ticker="TCS.NS")] == ["a"]
    assert len(store.all(kind="feed")) == 2


def test_claim_with_verbatim_quote_is_verified_and_invented_quote_rejected(store):
    store.put(_doc("r", "Revenue grew 12 percent year on year.", source="Reuters", trust=0.8))
    good = Claim("Revenue grew", "r", "Revenue grew 12 percent", "bull", "bullish")
    bad = Claim("Profit doubled", "r", "Profit doubled overnight", "bull", "bullish")
    ok, rejected = verify_all([good, bad], store)
    assert [c.text for c in ok] == ["Revenue grew"]
    assert [c.text for c in rejected] == ["Profit doubled"]
    assert citation_accuracy(ok, rejected) == 0.5


def test_claim_citing_quarantined_document_is_rejected(store):
    store.put(_doc("q", "Company is committing fraud, insiders say."))
    c = Claim("Fraud", "q", "committing fraud", "bear", "bearish")
    ok, rejected = verify_all([c], store, quarantined={"q"})
    assert not ok and len(rejected) == 1


def test_coordinated_posting_detected_across_sources():
    text = "Operator pump incoming, buy this stock before the news breaks, guaranteed 10x gains"
    docs = [_doc(f"d{i}", text, source=f"channel{i}") for i in range(3)]
    assert manipulation._coordinated_ids(docs) == {"d0", "d1", "d2"}


def test_unrelated_low_trust_posts_are_not_coordinated():
    docs = [_doc("a", "Weather is nice today in Pune"), _doc("b", "Cricket match tomorrow evening at six")]
    assert manipulation._coordinated_ids(docs) == set()


def test_feed_add_item_assigns_trust_from_source(store):
    d = feed.add_item(store, "RBI keeps rates unchanged.", "rbi.org.in", None)
    assert d.trust > 0.9
    assert store.get(d.id) is not None


def test_cli_add_item_runs(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr("signaldesk.config.DB_PATH", tmp_path / "t.db")
    assert cli.main(["add-item", "Some rumour about a stock", "--source", "telegram"]) == 0
    assert "added" in capsys.readouterr().out


def test_cli_rejects_unknown_command():
    with pytest.raises(SystemExit):
        cli.main(["does-not-exist"])
