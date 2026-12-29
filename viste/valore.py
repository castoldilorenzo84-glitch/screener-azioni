"""
valore.py — Quanto vale un titolo secondo 4 metodi, e come venderlo a tappe.
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from utils.price_targets import LivelliPrezzo, calc_livelli_prezzo, calc_scale_out
from utils.scoring import _PE_SETTORE
from viste.comuni import chiedi_prezzo, numero, pct, soldi

AUTOMATICO = "Automatico"


def mostra(ticker):
    wl_data = st.session_state.get("watchlist_data")
    with st.expander("Cambia il settore usato per il confronto"):
        settore = st.selectbox("Settore", [AUTOMATICO, *_PE_SETTORE], key=f"settore_{ticker}",
                               help="Serve a confrontare prezzo e utili con aziende simili")
    settore = "N/A" if settore == AUTOMATICO else settore

    dati_wl = None
    if wl_data is not None and ticker in wl_data.index:
        dati_wl = wl_data.loc[ticker].to_dict()

    with st.spinner("Stimo il valore..."):
        livelli: LivelliPrezzo = calc_livelli_prezzo(
            ticker,
            settore=settore,
            dati_watchlist=dati_wl,
        )

    if livelli is None:
        st.error(f"Yahoo non dà i dati di {ticker}. Controlla la sigla o riprova fra qualche minuto.")
        return

    # ── Giudizio ──────────────────────────────────────────────
    sconto = livelli.fair_value / livelli.prezzo_corrente - 1   # positivo = costa meno del valore stimato
    if livelli.valutazione == "Sottostimato":
        st.success(f"**Costa poco rispetto alla stima.** Il valore stimato è il {pct(sconto)} sopra il prezzo.")
    elif livelli.valutazione == "Sovrastimato":
        st.error(f"**Costa caro rispetto alla stima.** Il valore stimato è il {pct(-sconto)} sotto il prezzo.")
    else:
        st.info("**Prezzo in linea con la stima.**")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Prezzo di oggi", soldi(livelli.prezzo_corrente, ticker))
    m2.metric("Valore stimato", soldi(livelli.fair_value, ticker))
    m3.metric("Minimo stimato", soldi(livelli.minimo_stimato, ticker),
              "il prezzo è già sotto" if livelli.minimo_stimato > livelli.prezzo_corrente else None, delta_color="off",
              delta_arrow="off")
    m4.metric("Massimo stimato", soldi(livelli.massimo_stimato, ticker),
              pct(livelli.massimo_stimato / livelli.prezzo_corrente - 1, True) + " dal prezzo", delta_color="off",
              delta_arrow="off")

    # ── Grafico livelli ───────────────────────────────────────
    st.subheader("I livelli sul grafico")

    fig = go.Figure()

    # Zona minimo-massimo (area colorata di sfondo)
    fig.add_hrect(
        y0=livelli.minimo_stimato, y1=livelli.massimo_stimato,
        fillcolor="rgba(100,180,100,0.08)", line_width=0,
    )

    # Linee orizzontali dei livelli
    livelli_linee = [
        (livelli.minimo_stimato,   "Minimo stimato",   "#c0392b", "dash"),
        (livelli.fair_value,       "Valore stimato",    "#8e44ad", "dot"),
        (livelli.prezzo_corrente,  "Prezzo attuale",   "#1a5276",  "solid"),
        (livelli.target1,          "Tappa 1",         "#27ae60",  "dashdot"),
        (livelli.target2,          "Tappa 2",         "#2ecc71",  "dashdot"),
        (livelli.target3,          "Tappa 3",         "#1abc9c",  "dashdot"),
        (livelli.massimo_stimato,  "Massimo stimato",  "#e67e22",  "dash"),
    ]

    for val, nome, colore, dash in livelli_linee:
        fig.add_hline(
            y=val,
            line_dash=dash,
            line_color=colore,
            line_width=2 if nome == "Prezzo attuale" else 1.5,
            annotation_text=f"{nome}: {soldi(val, ticker)}",
            annotation_position="top left" if nome in ("Tappa 1", "Tappa 3", "Minimo stimato", "Valore stimato") else "top right",
            annotation_font_color=colore,
        )

    # Prezzo corrente come punto evidenziato
    fig.add_trace(go.Scatter(
        x=[0], y=[livelli.prezzo_corrente],
        mode="markers",
        marker=dict(size=14, color="#1a5276", symbol="diamond"),
        name="Prezzo attuale",
        showlegend=True,
    ))

    fig.update_layout(
        height=420,
        margin=dict(l=10, r=10, t=30, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="#f9f9f9",
        xaxis=dict(visible=False),
        yaxis=dict(title="Prezzo", showgrid=True, gridcolor="#e0e0e0"),
        showlegend=False,
    )
    st.plotly_chart(fig, width="stretch")

    # ── Dettaglio metodi di calcolo ───────────────────────────
    with st.expander("Come è calcolato il valore stimato", expanded=False):
        st.caption("È la media di 4 metodi, ognuno con il suo peso. È una stima: metodi diversi danno numeri molto diversi.")
        metodi_data = []
        pesi_display = {"P/E settore": "30%", "Graham Number": "25%", "DCF (10Y)": "30%", "MA 200": "15%"}
        for nome, val in livelli.metodi.items():
            metodi_data.append({
                "Metodo": nome,
                "Valore stimato": soldi(val, ticker),
                "Peso": pesi_display.get(nome, "—"),
                "Prezzo rispetto al valore": pct(livelli.prezzo_corrente / val - 1, True) if val > 0 else "—",
            })
        if metodi_data:
            st.dataframe(pd.DataFrame(metodi_data), width="stretch", hide_index=True)
        if livelli.note:
            st.info(f"💡 {livelli.note}")

    st.caption("Sono stime fatte su dati passati: il mercato può andare oltre qualsiasi livello. Usale come "
               "riferimento, non come decisione automatica.")
    if st.toggle("Prepara un piano di vendita a tappe", key="piano_a_tappe"):
        vendita_a_tappe(ticker, livelli)


def vendita_a_tappe(ticker, livelli):
    st.caption("Se il titolo sale, puoi vendere un po' alla volta. Le tappe partono dal prezzo di oggi e stanno sempre "
               "sopra: non dicono che il titolo salirà.")

    with st.container(horizontal=True):
        prezzo_entrata = chiedi_prezzo("Prezzo di acquisto", f"so_prezzo_{ticker}", livelli.prezzo_corrente,
                                       se_vuoto=livelli.prezzo_corrente)
        quantita = st.number_input(
            "Quante azioni",
            value=10, min_value=1, step=1,
            key=f"so_qty_{ticker}",
        )

    if prezzo_entrata is None:
        return
    quote = st.container(horizontal=True)
    with quote:
        pct1_inp = st.number_input(
            f"% da vendere a {soldi(livelli.target1, ticker)}",
            value=50, min_value=1, max_value=100, step=5,
            key=f"so_pct1_{ticker}",
        ) / 100.0

    with quote:
        pct2_inp = st.number_input(
            f"% del resto a {soldi(livelli.target2, ticker)}",
            value=50, min_value=1, max_value=100, step=5,
            key=f"so_pct2_{ticker}",
        ) / 100.0

    with quote:
        pct3_inp = st.number_input(
            f"% del resto a {soldi(livelli.target3, ticker)}",
            value=100, min_value=1, max_value=100, step=5,
            key=f"so_pct3_{ticker}",
        ) / 100.0

    # Calcolo piano
    piano = calc_scale_out(
        livelli=livelli,
        prezzo_entrata=prezzo_entrata,
        quantita=int(quantita),
        pct1=pct1_inp,
        pct2=pct2_inp,
        pct3=pct3_inp,
    )

    costo_totale = prezzo_entrata * quantita
    residuo_dopo_t1 = quantita - piano.qty1
    residuo_dopo_t2 = residuo_dopo_t1 - piano.qty2

    piano_data = [
        {
            "Tappa":              "Acquisto",
            "Prezzo":            soldi(prezzo_entrata, ticker),
            "Azioni":            quantita,
            "Quota":       "100%",
            "Guadagno":        "—",
            "Controvalore":      soldi(costo_totale, ticker),
            "Azioni rimaste":    quantita,
        },
        {
            "Tappa":              "Tappa 1",
            "Prezzo":            soldi(livelli.target1, ticker),
            "Azioni":            piano.qty1,
            "Quota":       f"{pct1_inp*100:.0f}% del totale",
            "Guadagno":        soldi(piano.profitto_atteso_t1, ticker, segno=True),
            "Controvalore":      soldi(piano.qty1 * livelli.target1, ticker),
            "Azioni rimaste":    residuo_dopo_t1,
        },
        {
            "Tappa":              "Tappa 2",
            "Prezzo":            soldi(livelli.target2, ticker),
            "Azioni":            piano.qty2,
            "Quota":       f"{pct2_inp*100:.0f}% del rimasto",
            "Guadagno":        soldi(piano.profitto_atteso_t2, ticker, segno=True),
            "Controvalore":      soldi(piano.qty2 * livelli.target2, ticker),
            "Azioni rimaste":    residuo_dopo_t2,
        },
        {
            "Tappa":              "Tappa 3",
            "Prezzo":            soldi(livelli.target3, ticker),
            "Azioni":            piano.qty3,
            "Quota":       f"{pct3_inp*100:.0f}% del rimasto",
            "Guadagno":        soldi(piano.profitto_atteso_t3, ticker, segno=True),
            "Controvalore":      soldi(piano.qty3 * livelli.target3, ticker),
            "Azioni rimaste":    residuo_dopo_t2 - piano.qty3,
        },
    ]

    df_piano = pd.DataFrame(piano_data)
    df_piano = df_piano[["Tappa", "Prezzo", "Azioni", "Guadagno", "Quota", "Controvalore", "Azioni rimaste"]]
    st.dataframe(df_piano, width="stretch", hide_index=True)

    # ── Riepilogo finale ──────────────────────────────────────
    r1, r2, r3, r4 = st.columns(4)
    r1.metric("Spesa", soldi(costo_totale, ticker))
    r2.metric("Se tocca ogni tappa", soldi(piano.profitto_totale_atteso, ticker, segno=True),
              delta=pct(piano.rendimento_atteso_pct, True, 1))
    r3.metric("Guadagno / rischio", numero(piano.risk_reward, 1),
              help="Guadagno fino alla tappa 3 diviso la perdita se esci al 10% sotto l'acquisto")
    r4.metric("Al massimo stimato", soldi((livelli.massimo_stimato - prezzo_entrata) * quantita, ticker, segno=True))

    # ── Grafico profitto per scenario ─────────────────────────
    with st.expander("Quanto guadagni o perdi a ogni prezzo", expanded=False):
        prezzi_range = np.linspace(
            livelli.minimo_stimato * 0.95,
            livelli.massimo_stimato * 1.05,
            200
        )
        pnl_total = []
        for p_uscita in prezzi_range:
            # Simula uscita totale a quel prezzo
            pnl = (p_uscita - prezzo_entrata) * quantita
            pnl_total.append(pnl)


        fig2 = go.Figure()
        fig2.add_trace(go.Scatter(
            x=list(prezzi_range), y=pnl_total,
            mode="lines",
            line=dict(color="#1a5276", width=2),
            name="Guadagno",
            fill="tozeroy",
            fillcolor="rgba(26,82,118,0.1)",
        ))
        # Linee verticali target
        for tgt, nome, col in [
            (livelli.target1, "T1", "#27ae60"),
            (livelli.target2, "T2", "#2ecc71"),
            (livelli.target3, "T3", "#1abc9c"),
            (livelli.fair_value, "Valore", "#8e44ad"),
        ]:
            fig2.add_vline(x=tgt, line_dash="dash", line_color=col,
                           annotation_text=nome, annotation_position="top")
        fig2.add_hline(y=0, line_dash="solid", line_color="#999")
        fig2.update_layout(
            height=300,
            margin=dict(l=10, r=10, t=30, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="#f9f9f9",
            xaxis=dict(title="Prezzo di uscita"),
            yaxis=dict(title="Guadagno"),
            showlegend=False,
        )
        st.plotly_chart(fig2, width="stretch")
