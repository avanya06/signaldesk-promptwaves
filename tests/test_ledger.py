"""Tamper-evident forecast ledger: building, verifying and detecting edits."""

import copy
import json
from pathlib import Path

import pytest

from signaldesk import ledger

FORECASTS = {
    t: {"probability": p, "horizon_days": 20, "claims": [{"doc_id": f"d{i}"}, {"doc_id": "shared"}]}
    for i, (t, p) in enumerate({"TCS.NS": 0.497, "ITC.NS": 0.438, "INFY.NS": 0.55}.items())
}


def test_chain_links_every_entry_to_the_previous_hash():
    chain = ledger.build_ledger(FORECASTS, "2026-12-11")
    assert [e["ticker"] for e in chain] == ["INFY.NS", "ITC.NS", "TCS.NS"]  # stable order
    assert chain[0]["prev"] == ledger.GENESIS
    assert all(chain[i]["prev"] == chain[i - 1]["hash"] for i in range(1, len(chain)))
    assert ledger.verify(chain) == (True, None)


def test_probability_is_stored_as_basis_points_and_evidence_deduplicated():
    e = ledger.build_ledger(FORECASTS, "t")[2]  # TCS
    assert e["p_bp"] == 4970 and e["evidence"] == ["d0", "shared"]


@pytest.mark.parametrize("field", ["p_bp", "ticker", "evidence", "committed_at"])
def test_editing_any_field_breaks_the_chain_at_that_entry(field):
    chain = ledger.build_ledger(FORECASTS, "t")
    bad = copy.deepcopy(chain)
    bad[1][field] = 9999 if field == "p_bp" else ["x"] if field == "evidence" else "edited"
    assert ledger.verify(bad) == (False, 1)


def test_deleting_or_reordering_entries_is_detected():
    chain = ledger.build_ledger(FORECASTS, "t")
    assert ledger.verify(chain[1:])[0] is False
    assert ledger.verify([chain[1], chain[0], chain[2]])[0] is False


def test_hash_is_deterministic_and_independent_of_key_order():
    e = ledger.build_ledger(FORECASTS, "t")[0]
    shuffled = dict(reversed(list(e.items())))
    assert ledger.entry_hash(shuffled) == e["hash"] == ledger.entry_hash(e)


def test_ledger_can_continue_from_a_previous_run():
    first = ledger.build_ledger(FORECASTS, "run1")
    second = ledger.build_ledger(FORECASTS, "run2", prev_hash=first[-1]["hash"], start_index=len(first))
    assert ledger.verify(first + second) == (True, None)
    assert second[0]["index"] == 3


def test_published_snapshot_ledger_is_intact_and_matches_the_forecasts():
    snap = json.loads((Path(__file__).resolve().parents[1] / "public" / "data" / "snapshot.json").read_text())["base"]
    assert ledger.verify(snap["ledger"]) == (True, None)
    for e in snap["ledger"]:
        assert e["p_bp"] == round(snap["forecasts"][e["ticker"]]["probability"] * 10000)
