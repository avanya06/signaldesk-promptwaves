import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from signaldesk.store import DocStore  # noqa: E402


def make_prices(n=500, drift=0.0004, vol=0.012, seed=1, start=100.0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end="2026-12-08", periods=n)
    close = start * np.exp(np.cumsum(rng.normal(drift, vol, n)))
    return pd.DataFrame({"Close": close, "Open": close, "High": close, "Low": close, "Volume": 1000}, index=idx)


@pytest.fixture
def store():
    return DocStore(":memory:")


@pytest.fixture
def prices():
    tickers = ["TCS.NS", "INFY.NS", "HDFCBANK.NS", "MARUTI.NS", "ITC.NS", "LT.NS"]
    return {t: make_prices(seed=i + 3, drift=0.0003 + 0.0002 * (i % 3)) for i, t in enumerate(tickers)}


@pytest.fixture
def bench():
    return make_prices(seed=99, drift=0.0003, vol=0.008, start=20000)
