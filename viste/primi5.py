"""
primi5.py — I primi cinque del confronto, in dettaglio.
"""

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from utils.config import nome_tier
from utils.pdf_report import genera_pdf, reportlab_disponibile
from viste.comuni import apri, numero, pct, soldi


def mostra(df):
    display = df.reset_index().sort_values("rank").head(5)
    st.subheader("I primi 5" if len(display) == 5 else "In dettaglio")
    for _, row in display.iterrows():
        ticker = row["ticker"]
        with st.expander(f"{int(row['rank'])}. **{row.get('nome') or ticker}** · {int(row['percentile'])} punti"):
            st.caption(f"{ticker} · {row.get('settore') or 'settore sconosciuto'} · {nome_tier(row['tier'])}")
            m = st.columns(4)
            m[0].metric("Prezzo", soldi(row.get("prezzo"), ticker))
            m[1].metric("Prezzo/utili", numero(row.get("pe"), 1))
            m[2].metric("6 mesi", pct(row.get("ret_6m"), True, 1))
            m[3].metric("1 anno", pct(row.get("ret_12m"), True, 1))
            m[0].metric("Redditività (ROE)", pct(row.get("roe"), decimali=1))
            m[1].metric("Punteggio grezzo", numero(row["score"], 3))
            if st.button("Apri la pagina", key=f"apri5_{ticker}", width="stretch"):
                apri(ticker)

    if st.toggle("Approfondisci: grafici, rischio e PDF", key="approfondisci"):
        approfondisci(display)


def approfondisci(display):
    with st.expander("Punteggi a confronto"):
        fig_bar = px.bar(display.sort_values("score"), x="score", y="ticker", orientation="h", text="score",
                         labels={"score": "Punteggio grezzo", "ticker": ""}, height=280)
        fig_bar.update_traces(texttemplate="%{text:.3f}", textposition="auto", marker_color="#1a5276")
        fig_bar.update_layout(margin=dict(l=10, r=10, t=20, b=10), dragmode=False)
        st.plotly_chart(fig_bar, width="stretch", config={"displayModeBar": False})

    # ── Radar chart Top 3 ─────────────────────────────────────────────────────────
    with st.expander("I primi 3, voce per voce", expanded=False):
        top3 = display.head(3)
        z_factors = ["z_mom6m", "z_mom12m", "z_roe", "z_de", "z_margin", "z_lowvol", "z_pe", "z_div"]
        labels = ["6 mesi", "1 anno", "Redditività", "Poco debito", "Margine", "Calma", "Prezzo/utili", "Dividendo"]

        fig_radar = go.Figure()
        colors = ["#1a5276", "#2d7a2d", "#b38600"]
        for j, (_, row) in enumerate(top3.iterrows()):
            values = [float(row.get(f, 0) or 0) for f in z_factors]
            values_closed = values + [values[0]]
            labels_closed = labels + [labels[0]]
            fig_radar.add_trace(go.Scatterpolar(
                r=values_closed,
                theta=labels_closed,
                fill="toself",
                name=row.get("ticker", f"#{j+1}"),
                line_color=colors[j],
                opacity=0.7,
            ))

        fig_radar.update_layout(
            polar=dict(radialaxis=dict(visible=True, range=[-3, 3])),
            showlegend=True,
            height=400,
            paper_bgcolor="rgba(0,0,0,0)",
            margin=dict(l=20, r=20, t=30, b=20),
        )
        st.plotly_chart(fig_radar, width="stretch")
        st.caption("0 è la media dei titoli confrontati, +3 il massimo. Più l'area è grande, meglio è.")

    # ── Matrice di Correlazione Top 5 ─────────────────────────────────────────────
    with st.expander("Si muovono insieme?", expanded=False):
        st.caption("Vicino a 1 = salgono e scendono insieme. Vicino a 0 = indipendenti.")
        if st.toggle("Calcola", key="calcola_correlazione"):
            tickers_top5 = display["ticker"].tolist()
            try:
                import yfinance as yf
                raw_corr = yf.download(
                    tickers_top5, period="1y", interval="1d",
                    auto_adjust=True, progress=False
                )
                if not raw_corr.empty:
                    if isinstance(raw_corr.columns, pd.MultiIndex):
                        close_corr = raw_corr["Close"]
                    else:
                        close_corr = raw_corr
                    ret_corr = close_corr.pct_change().dropna()
                    corr_matrix = ret_corr.corr().round(2)
                    if not corr_matrix.empty:
                        fig_corr = go.Figure(go.Heatmap(
                            z=corr_matrix.values,
                            x=corr_matrix.columns.tolist(),
                            y=corr_matrix.index.tolist(),
                            colorscale="RdYlGn",
                            zmin=-1, zmax=1,
                            text=corr_matrix.values.round(2),
                            texttemplate="%{text}",
                            textfont=dict(size=13, color="black"),
                            showscale=True,
                        ))
                        fig_corr.update_layout(
                            height=320,
                            margin=dict(l=10, r=10, t=20, b=10),
                            paper_bgcolor="rgba(0,0,0,0)",
                        )
                        st.plotly_chart(fig_corr, width="stretch")
                        # Avviso se c'è concentrazione
                        upper = corr_matrix.where(np.triu(np.ones(corr_matrix.shape), k=1).astype(bool))
                        avg_corr = upper.stack().mean()
                        if avg_corr > 0.75:
                            st.warning(f"Si muovono quasi insieme (media {avg_corr:.2f}). "
                                       "Per dividere il rischio servono settori diversi.")
                        elif avg_corr > 0.50:
                            st.info(f"Si muovono in parte insieme (media {avg_corr:.2f}).")
                        else:
                            st.success(f"Sono abbastanza indipendenti (media {avg_corr:.2f}).")
            except Exception:
                st.info("Dati correlazione non disponibili.")

    # ── Sharpe e Sortino ──────────────────────────────────────────────────────────
    with st.expander("Resa rispetto al rischio", expanded=False):
        st.caption("Rendimento diviso oscillazione. Sopra 1 è buono, sopra 2 è ottimo.")
        sharpe_data = []
        for _, row in display.iterrows():
            sharpe_data.append({
                "Ticker":  row.get("ticker", ""),
                "Ret 12M": row.get("ret_12m"),
                "Vol Ann": row.get("vol_ann"),
                "Sharpe":  row.get("sharpe"),
                "Sortino": row.get("sortino"),
            })
        df_sh = pd.DataFrame(sharpe_data)
        if not df_sh.empty:
            for c in ["Ret 12M", "Vol Ann"]:
                df_sh[c] = pd.to_numeric(df_sh[c], errors="coerce") * 100
            st.dataframe(
                df_sh,
                width="stretch", hide_index=True,
                column_config={
                    "Ret 12M": st.column_config.NumberColumn("1 anno", format="%.1f%%"),
                    "Vol Ann":  st.column_config.NumberColumn("Oscillazione", format="%.1f%%"),
                    "Sharpe":   st.column_config.NumberColumn("Sharpe",  format="%.2f"),
                    "Sortino":  st.column_config.NumberColumn("Sortino", format="%.2f"),
                }
            )

    with st.expander("Scarica un PDF"):
        if not reportlab_disponibile():
            st.warning("La creazione dei PDF non è disponibile in questo momento.")
        else:
            col_pdf1, col_pdf2 = st.columns([2, 3])
            with col_pdf1:
                ticker_pdf = st.selectbox(
                    "Titolo",
                    options=display["ticker"].tolist(),
                    key="pdf_ticker",
                )
                note_pdf = st.text_area("Note (facoltative)", key="pdf_note", height=80)

            with col_pdf2:
                st.write("")
                regime_nome = ""
                if "regime_attuale" in st.session_state:
                    regime_nome = st.session_state["regime_attuale"].nome
                if st.button("Prepara il PDF", type="primary", width="stretch"):
                    riga_pdf = display[display["ticker"] == ticker_pdf]
                    if not riga_pdf.empty:
                        dati_pdf = riga_pdf.iloc[0].to_dict()
                        zscore_pdf = {k: dati_pdf.get(k) for k in
                                      ["z_mom6m","z_mom12m","z_roe","z_de","z_margin","z_lowvol","z_pe","z_div"]}
                        with st.spinner("Generazione PDF..."):
                            pdf_bytes = genera_pdf(
                                ticker=ticker_pdf,
                                dati=dati_pdf,
                                zscore=zscore_pdf,
                                note=note_pdf,
                                regime_nome=regime_nome,
                            )
                        if pdf_bytes:
                            st.download_button(
                                label=f"Scarica il PDF di {ticker_pdf}",
                                data=pdf_bytes,
                                file_name=f"{ticker_pdf}_screener_report.pdf",
                                mime="application/pdf",
                                width="stretch",
                            )
                        else:
                            st.error("Errore nella generazione PDF.")

