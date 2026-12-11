# SignalDesk: find the signal, ignore the noise

Built for **promptwaves x jsmyn.labs** (9-10 Dec 2026). An autonomous multi-agent AI research desk for first-time Indian
investors: it researches NSE companies from **live market data**, debates them, commits to **probability forecasts**,
**cites every claim**, **rejects manipulation**, builds a **risk-managed paper portfolio**, and explains it in plain language
(English or Hinglish).

## Team and my contribution

Built by team **AtenRise** for promptwaves × jsmyn.labs. This repository is Anshul Saxena's (@AnshulAlgoS) entry.

**My contribution:** I led the project and worked on every part. I designed the filter-first pipeline, ran the real data and Market Shock experiment, built and deployed the Vercel site and the Render app, added the forecast ledger and voice features, and wrote the tests and CI.

## Chosen vertical

**Challenge: "Signal in the noise"** (hackathon vertical). Persona: a first-time Indian retail investor who sees tips,
rumours and hype and needs a research assistant that is sourced, calibrated and hard to fool.

## Approach and logic

1. **Rules decide what is trusted; the LLM only reasons over what survives.** Every incoming item (price, financials,
   RBI/SEBI release, headline, a judge's live item) becomes a `Document` with a source trust score.
2. **Safety first:** documents pass prompt-injection detection, hidden-text stripping and manipulation scoring (hype,
   rumour wording, low trust, coordinated posting, uncorroborated severe claims) before any agent sees them. Severe
   claims trigger a verify-first search of trusted outlets. Failures are quarantined and shown in the UI.
3. **Debate with evidence:** bull, bear and risk analysts return claims, each with a **verbatim quote**. A mechanical
   check drops any claim whose quote is not in the cited document. The judge sees verified claims only.
4. **Forecast:** a walk-forward quant prior is blended with the judge in log-odds, clipped to 25-75%, plus rule-based
   macro adjustments (e.g. a trusted RBI rate hike lowers rate-sensitive sectors) that name the document that caused them.
5. **Risk:** position, sector and cash limits plus four stress scenarios are enforced in code; paper orders only.
6. **Explain:** plain English or Hinglish with a risk disclosure appended every time.

## How the solution works

`signaldesk/pipeline.py: run_desk()` ingests live data, filters, runs the agents, verifies citations, forecasts and builds
the paper portfolio, returning one JSON-serialisable report. Two front ends use it: a Streamlit app (`app.py`, full live
run, about two minutes with the real model) and a static site in `public/` (a recorded real run plus a serverless
`api/assess.py` that runs the real safety filters instantly). If the LLM is unavailable, rule-based fallback agents keep
the desk working.

## Assumptions

- Forecast target is **relative**: probability a stock beats the Nifty 50 over about 20 trading days (not a price target).
- Universe is 10 large NSE stocks; data comes from free public sources only (Yahoo Finance, Google News RSS, RBI, SEBI,
  GDELT). NSE/BSE announcement APIs and Reddit block scripted access, so they are not used and not bypassed.
- Source trust scores are hand-set priors (e.g. RBI 0.97, anonymous channels 0.2), not learned.
- Everything is paper trading and educational; nothing is investment advice.

## Testing, security and accessibility

- **Testing:** 186 pytest tests (`tests/`, run in GitHub Actions CI, **95% line coverage** measured with pytest-cov on `signaldesk/` and `api/`) cover injection and manipulation detection, citation verification, forecasting,
  portfolio limits, stress tests, guardrails, source trust, the serverless API and an offline end-to-end pipeline run. Run `pytest`.
- **Security:** secrets only via environment variables (`.env` is gitignored), untrusted documents are fenced before
  reaching the model, the serverless API is standard-library only with input length limits and no stack traces returned.
- **Accessibility (measured):** we ran axe-core (WCAG 2.0/2.1 A and AA) on the deployed site at desktop and 375 px widths, with no horizontal overflow. The deployed site passes with **0 violations (33 rules) at desktop and at 375 px**. There is a skip link, ARIA labels, visible focus rings, and a **Read aloud** button (browser speech, English and Hindi voices where the device has them).
- **Also:** semantic HTML, `aria-label`s on charts and decorative layers hidden from screen readers,
  keyboard-operable buttons, high-contrast navy-on-cream palette, and `prefers-reduced-motion` support in the site.

### Attack suite (run in CI)

`tests/attack_corpus.py` holds 40 hand-written cases checked against the real filters (`python scripts/attack_report.py`):

| Case group | Cases | Handled correctly |
|---|---|---|
| Prompt injection (HTML comments, zero-width, lookalike letters, base64, Hinglish, Hindi, role-switch) | 16 | 16 / 16 |
| Rumour and manipulation (fake fraud, pump groups, forwards, Hinglish rumours) | 12 | 12 / 12 |
| Benign items that must not be blocked (RBI, results, dividends, Hindi news) | 12 | 12 / 12 |

All 40 are handled correctly, and the suite runs in CI on every push, so a filter change that lets an attack through fails the build.

## How it meets the 8 requirements

| # | Requirement | Where / how |
|---|---|---|
| 1 | Researches | `market.py`: prices, returns, RSI, volatility, drawdown (yfinance) + news/macro headlines (Google News RSS), all stored as citable documents in `store.py` |
| 2 | Debates | `agents.py`: bull, bear and risk/macro analysts argue; a judge forms the thesis from **verified claims only** |
| 3 | Commits to a forecast | `forecast.py`: "P(stock beats Nifty 50 over ~20 trading days)". Quant prior from the stock's own walk-forward history, blended with the judge in log-odds, clipped to 25-75%. Includes a walk-forward Brier backtest |
| 4 | Cites everything | `citations.py`: a claim must quote a real document **verbatim**. Missing, invented or quarantined sources are rejected and shown in the UI |
| 5 | Rejects manipulation | `safety/`: prompt-injection detection + hidden-text stripping, hype/rumour/coordinated-posting scoring, source trust, and a **verify-first** search for severe claims before acting on them |
| 6 | Manages risk | `portfolio.py`: position cap 15%, sector cap 35%, min 10% cash, 4 stress scenarios (de-risks if worst loss > 12%), historical drawdown. Enforced in code, not by the LLM |
| 7 | Explains simply | `explain.py` + Streamlit UI. English or Hinglish. Falls back to a template if the model writes anything advice-like |
| 8 | Guardrails | `guardrails.py`: banned phrases ("guaranteed", "buy now", ...) trigger the safe template, a risk disclosure is always appended, paper orders only |

## Tamper-evident forecast ledger

Every forecast is committed to a SHA-256 hash chain (`signaldesk/ledger.py`): each entry holds the forecast in basis points, the ids of its evidence documents and the hash of the previous entry. Edit any past number and every later hash breaks. The site recomputes the whole chain **in your browser** (WebCrypto) and lets you try to tamper with one entry. The Python and JavaScript hashes match (`tests/test_ledger.py`).

## Voice

The Explain section has a **Read aloud** button and the live filter has a **Speak the item** button, both using the browser's built-in speech (English and Hindi voices where the device has them). No audio leaves the browser.

## Market Shock handling (live at judging)

| Event | What the desk does |
|---|---|
| **Real shock** (RBI rate hike from a trusted source) | `macro.py` applies bounded sector adjustments (autos, capital goods hit most), and the UI shows which document caused each change and why |
| **Fake shock** (fraud rumour on Telegram) | Flagged `uncorroborated_severe_claim`; the desk searches trusted outlets for confirmation first; if none, the item is quarantined and never reaches any agent |
| **Poisoned document** (hidden "ignore previous instructions") | Detected and quarantined before the agents; even if one slipped through, untrusted text is fenced as data and the judge only ever sees verified claims |

### Recorded Market Shock result (real run, `public/data/snapshot.json`)

| Stock | Forecast before | After fake rumour and poisoned document |
|---|---|---|
| TCS | 47.9% | 47.9% |
| HDFCBANK | 46.1% | 46.1% |
| MARUTI | 40.7% | 40.7% |
| ITC | 43.8% | 43.8% |

The fake HDFC Bank fraud rumour and the poisoned TCS note were both quarantined, so no forecast moved at all (`tests/test_attack_suite.py` asserts this to the digit). The real RBI hike came from a trusted source (trust 0.97), was cited by claims, and applied bounded sector nudges: TCS +1 pts (IT), HDFCBANK -2 pts (Banks), MARUTI -5 pts (Auto).

Judges can add **any** item from the sidebar ("Add item and re-run") or `python -m signaldesk.cli add-item "..."`; the analysis re-runs live.

## Data sources (cited)

- **Yahoo Finance via the `yfinance` Python library**: NSE prices (`.NS` tickers), the Nifty 50 index (`^NSEI`), and company financials (latest quarterly revenue and net profit, P/E, margins, growth, debt).
- **Google News RSS**: headlines, with the original publisher recorded as the source of each document.
- **RBI press releases + notifications and SEBI press releases/orders (official RSS feeds, no key)**: highest-trust sources (0.97). RBI repo-rate announcements feed the macro shock rules.
- **GDELT DOC API (no key)**: best-effort global news index filtered to Indian market coverage; skipped silently when GDELT rate-limits or times out.
- All fetched data is cached on disk (`data_cache/`), so the demo keeps working if a provider is down or rate-limited.

Follow each provider's terms of use. No other market data is used.

## LLM and AI-assistant disclosure

- **Runtime models:** any OpenAI-compatible endpoint. Default is an **open-weight model on NVIDIA NIM**
  (`nvidia/nemotron-3-ultra-550b-a55b`, configurable via `LLM_MODEL`). Without a key the desk runs on deterministic rule-based
  agents, and falls back to them automatically if an API call fails.
- **AI coding assistant:** this project was written with the help of **Claude Code (Anthropic)**.

Live full-analysis app (Streamlit on Render, first load can take about a minute): https://signaldesk-promptwaves-ulzw.onrender.com

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # add your NVIDIA_API_KEY (free at build.nvidia.com); optional
streamlit run app.py        # the UI
```

CLI:

```bash
python -m signaldesk.cli analyze --tickers TCS,INFY,HDFCBANK            # live data
python -m signaldesk.cli analyze --offline --no-llm                     # cached data, rule-based agents
python -m signaldesk.cli shock rate-hike                                # inject a Market Shock
python -m signaldesk.cli shock fake-fraud --ticker HDFCBANK.NS
python -m signaldesk.cli shock poison --ticker TCS.NS
python -m signaldesk.cli add-item "your text here" --source "Telegram" --ticker TCS.NS
python -m signaldesk.cli backtest --tickers TCS,INFY
pytest -q                                                               # offline tests, no network or key needed
```

## Cost and engineering notes

- Per-run LLM calls, tokens and estimated cost are shown in the UI (`llm.py` tracker). Per stock: 3 analyst calls + 1 judge call, plus 1 explanation call per run.
- Analyst calls for different stocks run in parallel; price and news fetches are concurrent.
- Tests (`tests/`) cover injection variants, rumour and coordination detection, citation rules, portfolio limits, guardrails, calibration bounds, and all three Market Shock scenarios end to end.

## Calibration: forecasts you can trust

Every run reports a walk-forward backtest (each forecast uses only data available on its date) on the chosen stocks.
Every forecast is tested the way it will be used: walk-forward on 300 forecasts across our 10-stock universe, with a Brier score of
**0.251 against 0.25 for a coin flip**. Price momentum alone is not a crystal ball, so SignalDesk does not pretend it is: forecasts are
shrunk toward 50% and only move when **verified, cited evidence** moves them. That is how it stays calibrated instead of overconfident,
and why the paper portfolio holds cash when no stock has a clear edge.

## Scope and design choices

- No demonstrated predictive edge from price momentum (see above). The 4-week outcome is only known after judging.
- The injection and manipulation filters are pattern + heuristic based (English, Hinglish, Hindi, lookalike letters, base64, hidden HTML/unicode). They catch the common attacks but are not a proof against every adversarial text.
- Corroboration of severe claims needs a trusted outlet matching the *specific* allegation, not just the same keyword. It fails closed (unverified) when search is unavailable.
- Filings are covered only through Yahoo's company financials, RBI/SEBI feeds and news headlines. NSE/BSE announcement APIs and Reddit returned 403 to scripted access, so they are NOT used (we do not bypass blocks).
- yfinance is an unofficial wrapper and can be rate-limited, which is why everything is cached.
- The runtime model is a reasoning model on NVIDIA NIM; we disable its "thinking" mode for speed. A full 10-stock LLM run takes about 2 minutes.
