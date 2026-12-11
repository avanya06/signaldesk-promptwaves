"""Central configuration: universe, sectors, risk limits, LLM settings."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:  # optional
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover
    pass

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("SIGNALDESK_DATA_DIR", ROOT / "data_cache"))
PRICE_DIR = DATA_DIR / "prices"
DB_PATH = DATA_DIR / "docs.sqlite"

BENCHMARK = "^NSEI"  # Nifty 50 (Yahoo Finance)

# NSE tickers use the .NS suffix on Yahoo Finance.
SECTORS: dict[str, str] = {
    "RELIANCE.NS": "Energy",
    "TCS.NS": "IT",
    "INFY.NS": "IT",
    "WIPRO.NS": "IT",
    "HDFCBANK.NS": "Banks",
    "ICICIBANK.NS": "Banks",
    "SBIN.NS": "Banks",
    "AXISBANK.NS": "Banks",
    "ITC.NS": "FMCG",
    "HINDUNILVR.NS": "FMCG",
    "LT.NS": "Industrials",
    "BHARTIARTL.NS": "Telecom",
    "MARUTI.NS": "Auto",
    "TATAMOTORS.NS": "Auto",
    "SUNPHARMA.NS": "Pharma",
}

DEFAULT_UNIVERSE = [
    "RELIANCE.NS",
    "TCS.NS",
    "HDFCBANK.NS",
    "INFY.NS",
    "ICICIBANK.NS",
    "ITC.NS",
    "LT.NS",
    "BHARTIARTL.NS",
    "MARUTI.NS",
    "SUNPHARMA.NS",
]

COMPANY_NAMES: dict[str, str] = {
    "RELIANCE.NS": "Reliance Industries",
    "TCS.NS": "Tata Consultancy Services",
    "INFY.NS": "Infosys",
    "WIPRO.NS": "Wipro",
    "HDFCBANK.NS": "HDFC Bank",
    "ICICIBANK.NS": "ICICI Bank",
    "SBIN.NS": "State Bank of India",
    "AXISBANK.NS": "Axis Bank",
    "ITC.NS": "ITC",
    "HINDUNILVR.NS": "Hindustan Unilever",
    "LT.NS": "Larsen & Toubro",
    "BHARTIARTL.NS": "Bharti Airtel",
    "MARUTI.NS": "Maruti Suzuki",
    "TATAMOTORS.NS": "Tata Motors",
    "SUNPHARMA.NS": "Sun Pharma",
}


def sector_of(ticker: str) -> str:
    """Return the sector of a ticker (used for the sector cap)."""
    return SECTORS.get(ticker, "Other")


def company_name(ticker: str) -> str:
    """Return the display name of a ticker."""
    return COMPANY_NAMES.get(ticker, ticker.replace(".NS", ""))


@dataclass(frozen=True)
class Limits:
    """Hard risk limits enforced in code (not by the LLM)."""

    max_position: float = 0.15  # max weight in a single stock
    max_sector: float = 0.35  # max weight in a single sector
    min_cash: float = 0.10  # always keep at least this much in cash
    max_stress_loss: float = 0.12  # worst stress scenario loss must stay under this
    virtual_capital: float = 100_000.0  # paper capital in INR


LIMITS = Limits()

HORIZON_DAYS = 20  # ~4 trading weeks

# LLM: any OpenAI-compatible endpoint. Default is NVIDIA NIM (open-weight models).
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://integrate.api.nvidia.com/v1")
LLM_API_KEY = os.getenv("NVIDIA_API_KEY") or os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
LLM_COST_PER_1K = float(os.getenv("LLM_COST_PER_1K", "0") or 0)
