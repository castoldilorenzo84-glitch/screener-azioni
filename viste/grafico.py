"""
grafico.py — La storia dei prezzi di un titolo, con medie, forza e volumi.
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from utils.data import fetch_price_history
from viste.comuni import pct, scelta, soldi

PERIODI = {"6mo": ("6 mesi", pd.DateOffset(months=6)), "1y": ("1 anno", pd.DateOffset(years=1)),
           "2y": ("2 anni", pd.DateOffset(years=2)), "5y": ("5 anni", pd.DateOffset(years=5))}
PRIMA = {"6mo": "2y", "1y": "2y", "2y": "5y", "5y": "10y"}   # quanto scaricare per avere già la media a 200


def mostra(ticker):
    st.session_state.setdefault("periodo", "1y")
    period = scelta("Periodo", PERIODI, "periodo", lambda p: PERIODI[p][0])
    with st.spinner(f"Caricamento storico {ticker}..."):
        df = fetch_price_history(ticker, period=PRIMA[period])

    if df is None or df.empty:
        st.error(f"Yahoo non dà la storia dei prezzi di {ticker}. Riprova fra qualche minuto.")
        return

    # Le medie si calcolano su una storia più lunga, poi si mostra solo il periodo scelto.
    for giorni in (20, 50, 200):
        df[f"ma{giorni}"] = df["close"].rolling(giorni).mean()
    inizio = df["date"].max() - PERIODI[period][1]
    tutto, df = df, df[df["date"] >= inizio].reset_index(drop=True)

    # ── Metriche riassunto ────────────────────────────────────────────────────
    latest  = df["close"].iloc[-1]
    first   = df["close"].iloc[0]
    perf    = (latest / first - 1) * 100
    vol_ann = df["close"].pct_change().dropna().std() * np.sqrt(252) * 100
    max_p   = df["close"].max()
    min_p   = df["close"].min()
    dd      = (latest / max_p - 1) * 100

    m1, m2, m3, m4, m5 = st.columns(5)
    m2.metric("Andamento nel periodo", pct(perf / 100, True, 1))
    m3.metric("Oscillazione annua", pct(vol_ann / 100), help="Quanto si muove il prezzo in un anno normale")
    m4.metric("Massimo", soldi(max_p, ticker))
    m1.metric("Minimo", soldi(min_p, ticker))
    m5.metric("Distanza dal massimo", pct(dd / 100, decimali=1))

    # ── Opzioni overlay ───────────────────────────────────────────────────────
    medie = st.container(horizontal=True)
    show_ma50  = medie.toggle("Media 50 giorni",  value=True,  key="ov_ma50")
    show_ma200 = medie.toggle("Media 200 giorni", value=True,  key="ov_ma200")
    show_ma20  = medie.toggle("Media 20 giorni",  value=False, key="ov_ma20")
    show_rsi   = medie.toggle("Forza (RSI)", value=False,
                                help="Sopra 70 il titolo è salito molto in fretta, sotto 30 è sceso molto in fretta", key="ov_rsi")

    # ── Calcolo RSI ───────────────────────────────────────────────────────────
    def calc_rsi(series: pd.Series, period: int = 14) -> pd.Series:
        delta  = series.diff()
        gain   = delta.where(delta > 0, 0.0)
        loss   = -delta.where(delta < 0, 0.0)
        avg_g  = gain.ewm(alpha=1/period, min_periods=period).mean()
        avg_l  = loss.ewm(alpha=1/period, min_periods=period).mean()
        rs     = avg_g / avg_l.replace(0, np.nan)
        return 100 - (100 / (1 + rs))

    rsi = calc_rsi(tutto["close"])[tutto["date"] >= inizio].reset_index(drop=True) if show_rsi else None

    # ── Grafico candele ───────────────────────────────────────────────────────
    # Layout con subplot RSI se attivo
    if show_rsi and rsi is not None:
        from plotly.subplots import make_subplots
        fig = make_subplots(
            rows=2, cols=1, shared_xaxes=True,
            row_heights=[0.72, 0.28],
            vertical_spacing=0.03,
        )
        rsi_row = 2
    else:
        from plotly.subplots import make_subplots
        fig = make_subplots(rows=1, cols=1)
        rsi_row = None

    # Candlestick (se disponibili OHLC)
    if all(c in df.columns for c in ["open", "high", "low", "close"]):
        fig.add_trace(go.Candlestick(
            x=df["date"],
            open=df["open"],
            high=df["high"],
            low=df["low"],
            close=df["close"],
            name=ticker,
            increasing_line_color="#2d7a2d",
            decreasing_line_color="#c0392b",
        ), row=1, col=1)
    else:
        fig.add_trace(go.Scatter(
            x=df["date"], y=df["close"],
            name=ticker,
            line=dict(color="#1a5276", width=2),
        ), row=1, col=1)

    # Medie mobili

    if show_ma20:
        fig.add_trace(go.Scatter(x=df["date"], y=df["ma20"],  name="Media 20",
                                 line=dict(color="#f39c12", width=1, dash="dot")), row=1, col=1)
    if show_ma50:
        fig.add_trace(go.Scatter(x=df["date"], y=df["ma50"],  name="Media 50",
                                 line=dict(color="#2980b9", width=1.5)), row=1, col=1)
    if show_ma200:
        fig.add_trace(go.Scatter(x=df["date"], y=df["ma200"], name="Media 200",
                                 line=dict(color="#8e44ad", width=1.5, dash="dash")), row=1, col=1)

    # RSI subplot
    if show_rsi and rsi is not None and rsi_row:
        fig.add_trace(go.Scatter(
            x=df["date"], y=rsi,
            name="RSI 14",
            line=dict(color="#e74c3c", width=1.5),
        ), row=rsi_row, col=1)
        # Linee 30/70
        fig.add_hline(y=70, line_dash="dash", line_color="#c0392b",
                      annotation_text="Ipercomprato (70)", row=rsi_row, col=1)
        fig.add_hline(y=30, line_dash="dash", line_color="#27ae60",
                      annotation_text="Ipervenduto (30)", row=rsi_row, col=1)
        # Ultimo valore RSI
        rsi_now = rsi.dropna().iloc[-1] if rsi.dropna().shape[0] > 0 else None
        if rsi_now:
            if rsi_now > 70:
                st.warning(f"RSI: **{rsi_now:.1f}** — è salito molto in fretta.")
            elif rsi_now < 30:
                st.info(f"RSI: **{rsi_now:.1f}** — è sceso molto in fretta.")
            else:
                st.info(f"RSI: **{rsi_now:.1f}** — nella norma.")

    fig.update_layout(
        xaxis_rangeslider_visible=False, dragmode=False,
        height=480 if not show_rsi else 580,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="#f9f9f9",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(l=10, r=10, t=30, b=10),
    )
    fig.update_xaxes(tickformat="%m/%y")
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False, "scrollZoom": False})

    # ── Volume ────────────────────────────────────────────────────────────────
    if "volume" in df.columns and df["volume"].notna().any():
        df["vol_color"] = np.where(df["close"] >= df["close"].shift(1), "#2d7a2d", "#c0392b")
        fig_vol = go.Figure()
        fig_vol.add_trace(go.Bar(
            x=df["date"], y=df["volume"],
            name="Volume",
            marker_color=df["vol_color"],
            opacity=0.7,
        ))
        fig_vol.update_layout(
            height=160,
            margin=dict(l=10, r=10, t=10, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="#f9f9f9",
            xaxis=dict(tickformat="%m/%y"),
            yaxis=dict(title="Azioni scambiate", showgrid=True, gridcolor="#e0e0e0"),
            showlegend=False,
        )
        st.plotly_chart(fig_vol, width="stretch")

    # ── Rendimenti mensili ────────────────────────────────────────────────────
    with st.expander("Rendimento mese per mese", expanded=False):
        df_m = df.set_index("date")["close"].resample("ME").last().pct_change().dropna() * 100
        df_m.name = "ret_%"
        df_m = df_m.reset_index()
        df_m.columns = ["mese", "ret_%"]
        df_m["mese"] = df_m["mese"].dt.strftime("%m/%y")
        colors = ["#2d7a2d" if v >= 0 else "#c0392b" for v in df_m["ret_%"]]
        fig_m = go.Figure(go.Bar(
            x=df_m["mese"], y=df_m["ret_%"],
            marker_color=colors,
            text=[f"{v:+.1f}%" for v in df_m["ret_%"]],
            textposition="outside",
        ))
        fig_m.update_layout(height=280, margin=dict(l=10, r=10, t=20, b=10),
                            paper_bgcolor="rgba(0,0,0,0)", showlegend=False)
        st.plotly_chart(fig_m, width="stretch")
