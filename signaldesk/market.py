"""Live Indian market data. Sources (all cited in the UI and README):
  - Yahoo Finance via the `yfinance` library: NSE prices (tickers end in .NS), benchmark ^NSEI
  - Google News RSS: headlines with their original publisher (used for news + macro context)
Everything fetched is cached on disk so judging still works if a provider is down or rate-limits."""

from __future__ import annotations

import hashlib
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html import unescape

import numpy as np
import pandas as pd

from . import config
from .config import company_name
from .safety.trust import source_trust
from .store import Document

UA = {"User-Agent": "Mozilla/5.0 (signaldesk research bot)"}


def _safe(t: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", t)


def load_prices(ticker: str, live: bool = True, period: str = "2y") -> pd.DataFrame:
    """Daily OHLCV. Tries live Yahoo Finance first, falls back to the on-disk cache."""
    config.PRICE_DIR.mkdir(parents=True, exist_ok=True)
    path = config.PRICE_DIR / f"{_safe(ticker)}.csv"
    df = None
    if live:
        try:
            import yfinance as yf

            df = yf.Ticker(ticker).history(period=period, auto_adjust=True)
            if df is not None and not df.empty:
                df.index = pd.to_datetime(df.index).tz_localize(None)
                df.to_csv(path)
            else:
                df = None
        except Exception:
            df = None
    if df is None:
        if path.exists():
            df = pd.read_csv(path, index_col=0, parse_dates=True)
        else:
            return pd.DataFrame()
    return df.dropna(subset=["Close"])


def _rsi(close: pd.Series, n: int = 14) -> float:
    d = close.diff().dropna()
    up, down = d.clip(lower=0).rolling(n).mean(), (-d.clip(upper=0)).rolling(n).mean()
    if down.iloc[-1] == 0:
        return 100.0
    rs = up.iloc[-1] / down.iloc[-1]
    return float(100 - 100 / (1 + rs))


def _ret(close: pd.Series, days: int) -> float | None:
    return float(close.iloc[-1] / close.iloc[-1 - days] - 1) if len(close) > days else None


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:+.1f}%"


def price_summary_doc(ticker: str, df: pd.DataFrame, bench: pd.DataFrame | None = None) -> Document | None:
    """Turn price history into a citable price-summary document."""
    if df is None or len(df) < 30:
        return None
    close = df["Close"].astype(float)
    date = str(close.index[-1].date())
    r1, r3 = _ret(close, 21), _ret(close, 63)
    lines = [
        f"{ticker} price summary as of {date} (source: Yahoo Finance via yfinance)",
        f"Last close: {close.iloc[-1]:.2f} INR",
        f"1-month return: {_pct(r1)}",
        f"3-month return: {_pct(r3)}",
    ]
    if bench is not None and len(bench) > 63 and r3 is not None:
        b3 = _ret(bench["Close"].astype(float), 63)
        lines.append(f"Relative 3-month return vs Nifty 50: {_pct(r3 - b3)}")
    lines.append(f"RSI(14): {_rsi(close):.1f}")
    vol = float(close.pct_change().tail(60).std() * np.sqrt(252))
    lines.append(f"Annualised volatility (60d): {vol * 100:.1f}%")
    window = close.tail(252)
    lines.append(f"Distance from 52-week high: {_pct(float(close.iloc[-1] / window.max() - 1))}")
    dd = float((window / window.cummax() - 1).min())
    lines.append(f"Maximum drawdown (1y): {_pct(dd)}")
    return Document(
        id=f"px:{ticker}:{date}",
        kind="price_summary",
        source="Yahoo Finance (yfinance)",
        text="\n".join(lines),
        ticker=ticker,
        url=f"https://finance.yahoo.com/quote/{ticker}",
        published=date,
        trust=0.9,
    )


_FUND_KEYS = [
    ("trailingPE", "Trailing P/E", "{:.1f}"),
    ("forwardPE", "Forward P/E", "{:.1f}"),
    ("priceToBook", "Price to book", "{:.1f}"),
    ("profitMargins", "Net profit margin", "{:.1%}"),
    ("revenueGrowth", "Revenue growth (YoY)", "{:.1%}"),
    ("earningsGrowth", "Earnings growth (YoY)", "{:.1%}"),
    ("returnOnEquity", "Return on equity", "{:.1%}"),
    ("debtToEquity", "Debt to equity", "{:.0f}"),
    ("dividendYield", "Dividend yield", "{:.2f}"),
]


def _fund_cache(ticker: str):
    return config.DATA_DIR / "fundamentals" / f"{_safe(ticker)}.json"


def fetch_fundamentals(ticker: str, live: bool = True) -> dict | None:
    """Company financials from Yahoo Finance (latest quarterly results + key ratios). Cached."""
    import json

    path = _fund_cache(ticker)
    data = None
    if live:
        try:
            import yfinance as yf

            tk = yf.Ticker(ticker)
            info = tk.info or {}
            data = {k: info.get(k) for k, _, _ in _FUND_KEYS if info.get(k) is not None}
            q = tk.quarterly_income_stmt
            if q is not None and not q.empty:
                for row, label in (("Total Revenue", "revenue"), ("Net Income", "net_income")):
                    if row in q.index:
                        vals = q.loc[row].dropna()
                        if len(vals):
                            data[label] = float(vals.iloc[0])
                            data[label + "_prev"] = float(vals.iloc[1]) if len(vals) > 1 else None
                            data["quarter_end"] = str(vals.index[0].date())
            if data:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(data))
        except Exception:
            data = None
    if not data and path.exists():
        try:
            data = json.loads(path.read_text())
        except Exception:
            data = None
    return data or None


def fundamentals_doc(ticker: str, live: bool = True) -> Document | None:
    """Company financials as a citable document (live, else cached)."""
    d = fetch_fundamentals(ticker, live)
    if not d:
        return None
    lines = [f"{ticker} company financials (source: Yahoo Finance company data)"]
    if d.get("quarter_end"):
        lines.append(f"Latest reported quarter ended: {d['quarter_end']}")
    cr = 1e7  # 1 crore
    if d.get("revenue"):
        lines.append(f"Quarterly revenue: {d['revenue'] / cr:,.0f} crore INR")
        if d.get("revenue_prev"):
            lines.append(f"Revenue change vs previous quarter: {(d['revenue'] / d['revenue_prev'] - 1) * 100:+.1f}%")
    if d.get("net_income"):
        lines.append(f"Quarterly net profit: {d['net_income'] / cr:,.0f} crore INR")
        if d.get("net_income_prev"):
            lines.append(
                f"Net profit change vs previous quarter: {(d['net_income'] / d['net_income_prev'] - 1) * 100:+.1f}%"
            )
    for key, label, fmt in _FUND_KEYS:
        if d.get(key) is not None:
            v = d[key]
            lines.append(f"{label}: {fmt.format(v)}")
    if len(lines) < 3:
        return None
    day = d.get("quarter_end") or time.strftime("%Y-%m-%d")
    return Document(
        id=f"fund:{ticker}:{day}",
        kind="fundamentals",
        source="Yahoo Finance (company financials)",
        text="\n".join(lines),
        ticker=ticker,
        url=f"https://finance.yahoo.com/quote/{ticker}/financials",
        published=day,
        trust=0.85,
    )


def _strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def fetch_google_news(query: str, n: int = 8, timeout: float = 8.0) -> list[dict]:
    """Fetch Google News RSS items for a query."""
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=en-IN&gl=IN&ceid=IN:en"
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            root = ET.fromstring(r.read())
    except Exception:
        return []
    items = []
    for it in list(root.iter("item"))[:n]:
        src = it.find("source")
        items.append(
            {
                "title": _strip_html(it.findtext("title") or ""),
                "link": it.findtext("link") or "",
                "published": it.findtext("pubDate") or "",
                "source": (src.text if src is not None and src.text else "Google News"),
                "source_url": (src.get("url") if src is not None else "") or "",
            }
        )
    return items


def _news_doc(item: dict, ticker: str | None, kind: str) -> Document:
    h = hashlib.sha1((item["link"] or item["title"]).encode()).hexdigest()[:10]
    return Document(
        id=f"news:{h}",
        kind=kind,
        source=item["source"],
        text=item["title"],
        ticker=ticker,
        url=item["link"],
        published=item["published"],
        trust=source_trust(f"{item['source']} {item['source_url']}"),
    )


def news_docs(ticker: str, n: int = 8) -> list[Document]:
    """News headlines for a ticker as documents."""
    items = fetch_google_news(f"{company_name(ticker)} NSE stock", n=n)
    return [_news_doc(i, ticker, "news") for i in items]


def macro_docs(n: int = 6) -> list[Document]:
    """Market-wide macro headlines as documents."""
    docs = []
    for q in ("RBI repo rate monetary policy India", "India inflation CPI RBI"):
        docs += [_news_doc(i, None, "macro") for i in fetch_google_news(q, n=n)]
    return docs


def _rss_items(url: str, n: int, timeout: float = 10.0) -> list[dict]:
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            root = ET.fromstring(r.read())
    except Exception:
        return []
    out = []
    for it in list(root.iter("item"))[:n]:
        out.append(
            {
                "title": _strip_html(it.findtext("title") or ""),
                "link": it.findtext("link") or "",
                "published": it.findtext("pubDate") or "",
                "desc": _strip_html(it.findtext("description") or "")[:300],
            }
        )
    return out


OFFICIAL_FEEDS = [
    ("Reserve Bank of India press releases (rbi.org.in)", "https://rbi.org.in/pressreleases_rss.xml", "macro", 6),
    ("Reserve Bank of India notifications (rbi.org.in)", "https://rbi.org.in/notifications_rss.xml", "macro", 4),
    ("SEBI press releases and orders (sebi.gov.in)", "https://www.sebi.gov.in/sebirss.xml", "regulatory", 8),
]


def official_docs() -> list[Document]:
    """RBI and SEBI official feeds: the highest-trust sources (no API key needed)."""
    docs = []
    for source, url, kind, n in OFFICIAL_FEEDS:
        for it in _rss_items(url, n):
            if not it["title"]:
                continue
            text = it["title"] + (". " + it["desc"] if it["desc"] and it["desc"] != it["title"] else "")
            h = hashlib.sha1((it["link"] or it["title"]).encode()).hexdigest()[:10]
            docs.append(
                Document(
                    id=f"off:{h}",
                    kind=kind,
                    source=source,
                    text=text,
                    url=it["link"],
                    published=it["published"],
                    trust=source_trust(source),
                )
            )
    return docs


def gdelt_docs(n: int = 10, timeout: float = 15.0) -> list[Document]:
    """GDELT global news index (no key): recent Indian market coverage. One query, because GDELT rate-limits."""
    import json

    q = urllib.parse.quote('(Sensex OR Nifty OR "NSE" OR "Indian stocks" OR "Dalal Street") sourcecountry:IN')
    url = f"https://api.gdeltproject.org/api/v2/doc/doc?query={q}&mode=artlist&format=json&maxrecords={n}&timespan=2d&sort=datedesc"
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            arts = json.loads(r.read().decode("utf-8", "ignore")).get("articles", [])
    except Exception:
        return []
    docs = []
    for a in arts:
        title = _strip_html(a.get("title", ""))
        if not title:
            continue
        dom = a.get("domain", "")
        h = hashlib.sha1((a.get("url") or title).encode()).hexdigest()[:10]
        docs.append(
            Document(
                id=f"gdelt:{h}",
                kind="macro",
                source=f"{dom} (via GDELT)",
                text=title,
                url=a.get("url", ""),
                published=a.get("seendate", ""),
                trust=source_trust(dom),
            )
        )
    return docs


def returns_frame(prices: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Daily returns for several tickers as one aligned DataFrame."""
    cols = {t: df["Close"].astype(float).pct_change() for t, df in prices.items() if df is not None and len(df)}
    return pd.DataFrame(cols).dropna(how="all").fillna(0.0)
