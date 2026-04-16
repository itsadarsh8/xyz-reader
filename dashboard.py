"""Streamlit dashboard for the Polymarket AI Trading Bot."""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import time
from config import MAX_BET_SIZE_USDC, MIN_EDGE_THRESHOLD, MAX_MARKETS_TO_ANALYZE, DRY_RUN

st.set_page_config(
    page_title="Polymarket AI Trader",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Sidebar config ──────────────────────────────────────────────────────────

st.sidebar.title("Polymarket AI Trader")
st.sidebar.markdown("Powered by Claude Sonnet")

dry_run = st.sidebar.toggle("Dry Run (no real trades)", value=DRY_RUN)
max_bet = st.sidebar.number_input("Max Bet Size (USDC)", min_value=1.0, max_value=10000.0, value=MAX_BET_SIZE_USDC)
min_edge = st.sidebar.slider("Min Edge Threshold", 0.01, 0.30, MIN_EDGE_THRESHOLD, 0.01, format="%.2f")
n_markets = st.sidebar.slider("Markets to Analyze", 5, 50, MAX_MARKETS_TO_ANALYZE)
min_volume = st.sidebar.number_input("Min 24h Volume (USDC)", min_value=0.0, value=1000.0)

st.sidebar.divider()

if dry_run:
    st.sidebar.success("Dry Run ON — safe mode")
else:
    st.sidebar.error("LIVE TRADING — real money at risk")

# ── Main area ───────────────────────────────────────────────────────────────

st.title("Polymarket AI Trading Dashboard")

col1, col2, col3, col4 = st.columns(4)

# Lazy imports so the app loads fast
@st.cache_data(ttl=120, show_spinner=False)
def load_markets(limit: int, min_vol: float):
    from polymarket_client import fetch_active_markets, enrich_market
    raw = fetch_active_markets(limit=limit, min_volume=min_vol)
    return [enrich_market(m) for m in raw]


@st.cache_data(ttl=300, show_spinner=False)
def run_analysis(market_ids: tuple, min_edge_: float):
    from claude_analyzer import analyze_markets_batch
    markets = st.session_state.get("markets", [])
    return analyze_markets_batch(markets)


if "markets" not in st.session_state:
    st.session_state["markets"] = []
if "analyses" not in st.session_state:
    st.session_state["analyses"] = []
if "trade_results" not in st.session_state:
    st.session_state["trade_results"] = []


# ── Fetch Markets ────────────────────────────────────────────────────────────

fetch_col, analyze_col, trade_col = st.columns([1, 1, 1])

with fetch_col:
    if st.button("Fetch Markets", type="secondary", use_container_width=True):
        with st.spinner("Fetching markets from Polymarket..."):
            markets = load_markets(n_markets, min_volume)
            st.session_state["markets"] = markets
            st.session_state["analyses"] = []
            st.session_state["trade_results"] = []
        st.success(f"Loaded {len(markets)} markets")

with analyze_col:
    analyze_disabled = len(st.session_state["markets"]) == 0
    if st.button("Analyze with Claude", type="primary", use_container_width=True, disabled=analyze_disabled):
        markets = st.session_state["markets"]
        with st.spinner(f"Claude is analyzing {len(markets)} markets..."):
            from claude_analyzer import analyze_markets_batch
            analyses = analyze_markets_batch(markets)
            st.session_state["analyses"] = analyses
        bets = [a for a in analyses if a.get("bet")]
        st.success(f"Found {len(bets)} bet opportunities out of {len(analyses)} markets")

with trade_col:
    trade_disabled = len(st.session_state["analyses"]) == 0
    label = "Execute Bets (DRY RUN)" if dry_run else "Execute Bets (LIVE)"
    btn_type = "secondary" if dry_run else "primary"
    if st.button(label, type=btn_type, use_container_width=True, disabled=trade_disabled):
        analyses = st.session_state["analyses"]
        with st.spinner("Executing trades..."):
            from trader import execute_recommended_bets
            results = execute_recommended_bets(
                analyses,
                dry_run=dry_run,
                max_bet=max_bet,
                min_edge=min_edge,
            )
            st.session_state["trade_results"] = results
        st.success(f"Processed {len(results)} orders")

st.divider()

# ── Metrics ──────────────────────────────────────────────────────────────────

analyses = st.session_state["analyses"]
markets = st.session_state["markets"]

with col1:
    st.metric("Markets Loaded", len(markets))
with col2:
    bets = [a for a in analyses if a.get("bet")]
    st.metric("Bet Opportunities", len(bets))
with col3:
    high_conf = [a for a in bets if a.get("confidence") == "high"]
    st.metric("High Confidence", len(high_conf))
with col4:
    avg_edge = sum(abs(a.get("edge", 0)) for a in bets) / max(len(bets), 1)
    st.metric("Avg Edge", f"{avg_edge:.1%}")

# ── Analysis Results Table ───────────────────────────────────────────────────

if analyses:
    st.subheader("Market Analysis")

    tab_bets, tab_all = st.tabs(["Best Bets", "All Markets"])

    def build_df(data: list[dict]) -> pd.DataFrame:
        rows = []
        for a in data:
            rows.append({
                "Question": a.get("question", a.get("question", ""))[:80],
                "Outcome": a.get("recommended_outcome", "—"),
                "Market Price": f"{a.get('market_probability', 0):.1%}" if a.get("market_probability") else "—",
                "Our Estimate": f"{a.get('our_probability', 0):.1%}" if a.get("our_probability") else "—",
                "Edge": f"{a.get('edge', 0):+.1%}" if a.get("edge") else "—",
                "Confidence": a.get("confidence", "—").title(),
                "Bet": "YES" if a.get("bet") else "no",
                "Reasoning": a.get("reasoning", "")[:120],
            })
        return pd.DataFrame(rows)

    with tab_bets:
        if bets:
            df_bets = build_df(bets)
            st.dataframe(
                df_bets,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Bet": st.column_config.TextColumn(width="small"),
                    "Confidence": st.column_config.TextColumn(width="small"),
                    "Edge": st.column_config.TextColumn(width="small"),
                },
            )

            # Edge chart
            edge_data = pd.DataFrame({
                "Market": [a.get("question", "")[:40] + "..." for a in bets],
                "Edge": [a.get("edge", 0) * 100 for a in bets],
                "Confidence": [a.get("confidence", "low").title() for a in bets],
            })
            fig = px.bar(
                edge_data,
                x="Edge",
                y="Market",
                color="Confidence",
                color_discrete_map={"High": "#00cc44", "Medium": "#ffaa00", "Low": "#aaaaaa"},
                orientation="h",
                title="Edge by Market (%)",
                labels={"Edge": "Edge (%)"},
            )
            fig.update_layout(height=max(300, len(bets) * 40))
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No bets found. Try lowering the edge threshold or fetching more markets.")

    with tab_all:
        if analyses:
            df_all = build_df(analyses)
            st.dataframe(df_all, use_container_width=True, hide_index=True)

    # ── Individual Market Detail ─────────────────────────────────────────────
    st.subheader("Deep-Dive Analysis")
    market_options = {a.get("question", f"Market {i}")[:80]: a for i, a in enumerate(analyses)}
    selected_q = st.selectbox("Select a market", list(market_options.keys()))

    if selected_q:
        selected_market = market_options[selected_q]
        if st.button("Re-analyze with detailed reasoning"):
            with st.spinner("Running deep analysis..."):
                from claude_analyzer import analyze_single_market
                detailed = analyze_single_market(selected_market)
                st.session_state["detailed"] = detailed

        detail = st.session_state.get("detailed")
        if detail and detail.get("question", "")[:80] == selected_q[:80]:
            d_col1, d_col2 = st.columns(2)
            with d_col1:
                st.markdown(f"**Recommended Outcome:** {detail.get('recommended_outcome', '—')}")
                st.markdown(f"**Our Probability:** {detail.get('our_probability', 0):.1%}")
                st.markdown(f"**Market Probability:** {detail.get('market_probability', 0):.1%}")
                st.markdown(f"**Edge:** {detail.get('edge', 0):+.1%}")
                st.markdown(f"**Confidence:** {detail.get('confidence', '—').title()}")
                st.markdown(f"**Reasoning:** {detail.get('reasoning', '—')}")
            with d_col2:
                if detail.get("key_factors"):
                    st.markdown("**Key Factors:**")
                    for f in detail.get("key_factors", []):
                        st.markdown(f"- {f}")
                if detail.get("risks"):
                    st.markdown("**Risks:**")
                    for r in detail.get("risks", []):
                        st.markdown(f"- {r}")

# ── Trade Results ────────────────────────────────────────────────────────────

trade_results = st.session_state["trade_results"]
if trade_results:
    st.subheader("Trade Execution Results")
    df_trades = pd.DataFrame([{
        "Question": r.get("question", "")[:60],
        "Outcome": r.get("outcome", "—"),
        "Size (USDC)": f"${r.get('size_usdc', 0):.2f}",
        "Edge": f"{r.get('edge', 0):+.1%}" if r.get("edge") else "—",
        "Status": r.get("status", "—").upper(),
        "Message": r.get("message", r.get("reason", "")),
    } for r in trade_results])
    st.dataframe(df_trades, use_container_width=True, hide_index=True)

# ── Footer ───────────────────────────────────────────────────────────────────

st.divider()
st.caption("Prediction markets involve real financial risk. This tool is for research and entertainment. Always start with dry run mode and small position sizes.")
