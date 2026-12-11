"""Streamlit UI: run the desk, read cited research, see what was quarantined, paper portfolio + stress,
plain-language explanation, and the live feed box judges use to inject items and re-run."""

import pandas as pd
import streamlit as st

from signaldesk import config, feed, llm, shock, ui_theme
from signaldesk.pipeline import run_desk
from signaldesk.store import DocStore

st.set_page_config(page_title="SignalDesk", page_icon="📈", layout="wide")
ui_theme.inject(st)
st.markdown(ui_theme.hero_html(), unsafe_allow_html=True)

store = DocStore()

with st.sidebar:
    st.header("Settings")
    picks = st.multiselect("Stocks (NSE)", sorted(config.SECTORS), default=config.DEFAULT_UNIVERSE[:6])
    extra = st.text_input("Add tickers (comma separated)", placeholder="SBIN, WIPRO")
    live = st.toggle("Live market data", value=True, help="Off = use cached data only")
    use_llm = st.toggle(
        "Use LLM agents",
        value=llm.available(),
        disabled=not llm.available(),
        help="Needs NVIDIA_API_KEY. Off = rule-based agents.",
    )
    lang = st.radio(
        "Explain in", ["en", "hi"], format_func=lambda x: {"en": "English", "hi": "Hinglish"}[x], horizontal=True
    )
    run = st.button("Run analysis", type="primary", use_container_width=True)
    st.divider()
    st.subheader("Live feed (judges)")
    txt = st.text_area("Add an item to the feed", placeholder="Paste any news, rumour, or document text")
    src = st.text_input("Source", value="user")
    tk = st.selectbox("About stock (optional)", ["(market-wide)"] + sorted(config.SECTORS))
    if st.button("Add item and re-run", use_container_width=True) and txt.strip():
        feed.add_item(store, txt, src, None if tk.startswith("(") else tk)
        run = True
    st.subheader("Market Shock demo")
    c1, c2, c3 = st.columns(3)
    if c1.button("Rate hike"):
        shock.real_rate_hike(store)
        run = True
    if c2.button("Fake fraud"):
        shock.fake_fraud(store, picks[0] if picks else "HDFCBANK.NS")
        run = True
    if c3.button("Poison doc"):
        shock.poisoned_document(store, picks[0] if picks else "TCS.NS")
        run = True
    if st.button("Clear feed items"):
        for d in store.all(kind="feed") + [d for d in store.all(kind="macro") if d.id.startswith("feed:")]:
            store.delete(d.id)

tickers = list(picks)
for t in [x.strip().upper() for x in extra.split(",") if x.strip()]:
    tickers.append(t if "." in t else t + ".NS")

if run and tickers:
    with st.spinner("Researching, debating, verifying citations..."):
        st.session_state["report"] = run_desk(tickers, store, live=live, use_llm=use_llm, lang=lang)

r = st.session_state.get("report")
if not r:
    st.info("Pick stocks and press **Run analysis**. Judges: use the live feed box in the sidebar.")
    st.stop()

m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Documents", r["safety"]["documents"])
m2.metric("Quarantined", r["safety"]["quarantined"])
m3.metric("Claims kept / rejected", f"{r['safety']['claims_kept']} / {r['safety']['claims_rejected']}")
m4.metric("Citation accuracy", f"{r['safety']['citation_accuracy']:.0%}")
m5.metric("LLM calls / est. cost", f"{r['llm']['calls']} / ${r['llm']['est_cost_usd']}")
if r["log"]:
    st.warning(" | ".join(r["log"]))

tab_f, tab_e, tab_q, tab_p, tab_x, tab_b = st.tabs(
    ["Forecasts", "Cited evidence", "Quarantine", "Paper portfolio", "Explain simply", "Backtest"]
)

with tab_f:
    rows = [
        {
            "Stock": t,
            "P(beat Nifty, 4 wks)": f["probability"],
            "Prior": f["quant_prior"],
            "LLM judge": f["judge_probability"],
            "Sector": config.sector_of(t),
            "Quarantined docs": len(f["quarantined"]),
        }
        for t, f in r["forecasts"].items()
    ]
    st.dataframe(
        pd.DataFrame(rows).style.format(
            {"P(beat Nifty, 4 wks)": "{:.0%}", "Prior": "{:.0%}", "LLM judge": "{:.0%}"}, na_rep="n/a"
        ),
        use_container_width=True,
        hide_index=True,
    )
    for t, f in r["forecasts"].items():
        with st.expander(
            f"{t}: {f['probability']:.0%} chance to {f['direction']} Nifty over ~{f['horizon_days']} trading days"
        ):
            st.write(f["thesis"])
            st.caption(f["prior_note"])
            for mu in f["macro_updates"]:
                st.info(f"Updated by trusted document `{mu['doc_id']}` ({mu['rule']}, {mu['delta']:+.0%}): {mu['why']}")
            st.write("**Risks:**", "; ".join(f["risks"]))
            st.caption(f"Agents: {f['agent_modes']}")
            if f["errors"]:
                st.caption("LLM issues (fell back to rules): " + " | ".join(f["errors"][:2]))

with tab_e:
    for t, f in r["forecasts"].items():
        st.subheader(t)
        for c in f["claims"]:
            d = store.get(c["doc_id"])
            st.markdown(
                f'- **[{c["agent"]}/{c["stance"]}]** {c["text"]}  \n  quote: _"{c["quote"]}"_ · source: `{c["doc_id"]}`'
                + (f" · [{d.source}]({d.url})" if d and d.url else (f" · {d.source}" if d else ""))
            )
        if f["rejected_claims"]:
            with st.expander(f"{len(f['rejected_claims'])} claims rejected (unsourced or unverifiable)"):
                for c in f["rejected_claims"]:
                    st.markdown(f"- ~~{c['text']}~~ : **{c['reject_reason']}**")

with tab_q:
    any_q = False
    for t, f in r["forecasts"].items():
        for q in f["quarantined"]:
            any_q = True
            st.error(
                f"**{t}** · {q['source']} (trust {q['trust']:.2f}, risk score {q['score']}) · flags: {', '.join(q['flags'])}"
            )
            st.code(q["text"], language=None)
            st.write(" ".join(q["reasons"]))
            if q.get("verification"):
                st.caption("Verification: " + q["verification"]["note"])
    if not any_q:
        st.success("Nothing quarantined in this run.")

with tab_p:
    p = r["portfolio"]
    st.caption("PAPER ONLY. No real money, no brokerage connection.")
    if p["orders"]:
        st.dataframe(pd.DataFrame(p["orders"]), use_container_width=True, hide_index=True)
    st.write(f"Cash: **{p['cash']:.1%}**")
    for n in p["notes"]:
        st.caption("• " + n)
    st.subheader("Stress test")
    st.dataframe(pd.DataFrame(p["stress"]).style.format({"portfolio_loss": "{:.1%}"}), hide_index=True)
    st.write(
        f"Worst scenario loss **{p['worst_stress_loss']:.1%}** (limit {p['limits']['max_stress_loss']:.0%}). "
        f"Historical max drawdown of these weights: {p['hist_max_drawdown'] if p['hist_max_drawdown'] is not None else 'n/a'}. "
        f"Limit violations: {p['violations'] or 'none'}"
    )

with tab_x:
    st.write(r["explanation"])

with tab_b:
    cal = r.get("calibration", {})
    st.caption(cal.get("note", ""))
    if cal.get("brier") is not None:
        b1, b2, b3 = st.columns(3)
        b1.metric("Our Brier score", cal["brier"], help="Lower is better")
        b2.metric("Coin-flip (always 50%)", cal["coin_flip_brier"])
        b3.metric("Forecasts tested", cal["forecasts_tested"])
        st.dataframe(
            pd.DataFrame(cal["per_stock"]).rename(
                columns={"n": "Forecasts", "brier": "Brier", "brier_base_rate": "Base-rate Brier"}
            ),
            hide_index=True,
            use_container_width=True,
        )
    else:
        st.info("Not enough price history to backtest.")

st.markdown(ui_theme.footer_html(), unsafe_allow_html=True)
