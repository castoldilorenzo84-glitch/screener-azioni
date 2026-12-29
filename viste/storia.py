"""
storia.py — I salvataggi fatti nel tempo per ogni titolo: come sono cambiati prezzo e bilanci.
"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from utils.config import AIUTO_TIER, nome_tier, pulisci_ticker, valuta
from utils.data import fetch_watchlist_all, fetch_watchlist_ticker
from utils.scoring import compute_watchlist_scores
from utils.storage import (GoogleNonRisponde, delete_ticker_history, gdrive_available, get_ticker_evolution,
                           get_tracked_tickers, load_preferiti, save_snapshot)
from viste.comuni import fatto, nome


def mostra():
    st.caption("Ogni salvataggio fotografa prezzo e bilanci di quel giorno. Serve a vedere come cambia un'azienda "
               "e a far partire gli avvisi su Telegram.")
    if not gdrive_available():
        st.info("**Per la Storia serve Google Sheets**, che non è ancora collegato. "
                "La guida passo per passo è nel README del progetto, punto 4.")
        return

    # ── Carica dati ───────────────────────────────────────────────────────────────
    # Pulsante refresh cache
    col_h1, col_h2 = st.columns([4, 1])
    with col_h2:
        if st.button("Ricarica", width="stretch"):
            st.session_state["preferiti_df"] = None
            st.rerun()

    if st.session_state.get("preferiti_df") is None:
        try:
            with st.spinner("Leggo la storia..."):
                st.session_state["preferiti_df"] = load_preferiti()
        except GoogleNonRisponde:
            st.error("Google Sheets non risponde. I salvataggi non sono persi: riprova fra qualche minuto.")
            return

    pref_df: pd.DataFrame = st.session_state["preferiti_df"]
    tracked = get_tracked_tickers(pref_df)

    if saltati := st.session_state.pop("preferiti_saltati", None):
        st.warning(f"Non salvati: **{saltati}**. Yahoo non ha risposto, riprova fra qualche minuto.")

    # ── Sezione: Aggiungi ticker ai Preferiti ─────────────────────────────────────
    with st.expander("Salva i dati di oggi di un titolo", expanded=(len(tracked) == 0)):
        a1, a2, a3 = st.columns([2, 2, 1])
        with a1:
            new_pref = pulisci_ticker(st.text_input("Sigla (es. AAPL, ENI.MI)", key="new_pref_ticker"))
        with a2:
            note_new = st.text_input("Note (facoltative)", key="note_new_pref")
        with a3:
            st.write("")
            st.write("")
            if st.button("Salva", key="btn_add_pref", width="stretch"):
                if not new_pref:
                    st.warning("Scrivi una sigla.")
                else:
                    with st.spinner(f"Caricamento dati {new_pref}..."):
                        data = fetch_watchlist_ticker(new_pref)
                        # Lo score confronta più titoli: con uno solo resta vuoto
                    # Uno snapshot senza dati farebbe partire falsi avvisi al confronto successivo.
                    ok = data["risposto"] and save_snapshot(data, note=note_new, fonte="manuale")
                    if not data["risposto"]:
                        st.error(f"Yahoo non ha dato i bilanci di {new_pref}, quindi non ho salvato. "
                                 "Controlla come è scritto il ticker o riprova fra qualche minuto.")
                    elif ok:
                        fatto(f"Salvati i dati di oggi di {new_pref}")
                        st.session_state["preferiti_df"] = None
                        st.rerun()
                    else:
                        st.error("Google non risponde e i dati non sono stati salvati. Riprova fra poco.")

    # ── Aggiorna snapshot per tutti i preferiti ──────────────────────────────────
    if tracked:
        with st.expander("Salva i dati di oggi di tutti", expanded=False):
            st.write(f"Aggiungo un salvataggio nuovo per ognuno dei **{len(tracked)} titoli** qui sotto.")
            note_bulk = st.text_input("Note (facoltative)", key="note_bulk")
            if st.button("Salva tutti", key="btn_bulk_update"):
                prog = st.progress(0, text="Aggiornamento in corso...")
                saved = 0
                dati = fetch_watchlist_all(tracked, progress_cb=lambda pct, msg: prog.progress(pct * 0.7, text=msg))
                if len(dati) >= 3:   # con meno titoli lo score non ha senso
                    dati = compute_watchlist_scores(dati)
                for i, (ticker, riga) in enumerate(dati.iterrows()):
                    prog.progress(0.7 + 0.3 * (i + 1) / len(dati), text=f"Salvataggio {ticker}...")
                    if pd.notna(riga["prezzo"]) and riga["risposto"] and save_snapshot(
                        {"ticker": ticker, **riga.to_dict()}, note=note_bulk, fonte="aggiornamento"
                    ):
                        saved += 1
                prog.empty()
                saltati = dati.index[~dati["risposto"].astype(bool)]
                if len(saltati):
                    st.session_state["preferiti_saltati"] = ", ".join(saltati)
                fatto(f"Salvati {saved} titoli su {len(tracked)}", "✅" if saved == len(tracked) else "⚠️")
                st.session_state["preferiti_df"] = None
                st.rerun()

    if pref_df.empty or not tracked:
        st.info("Non c'è ancora nessun salvataggio. Comincia con un titolo qui sopra.")
        return

    # ── Selettore ticker ──────────────────────────────────────────────────────────
    sel_ticker = st.selectbox(
        "Titolo",
        options=tracked,
        key="pref_ticker_sel",
    )

    if not sel_ticker:
        return

    simbolo = valuta(sel_ticker)

    # ── Evoluzione del ticker selezionato ────────────────────────────────────────
    evo = get_ticker_evolution(sel_ticker, pref_df)
    if evo.empty:
        st.warning(f"Nessun salvataggio per {sel_ticker}.")
        return

    latest = evo.iloc[-1]
    first  = evo.iloc[0]
    n_snap = len(evo)

    st.subheader(f"Come è cambiato {nome(sel_ticker)}")
    st.caption(f"{n_snap} salvataggi, dal {first['data_snapshot'].strftime('%d/%m/%Y')} al {latest['data_snapshot'].strftime('%d/%m/%Y')}")

    # ── Header con metriche correnti vs prima snapshot ────────────────────────────
    def delta_metric(label, val_now, val_first, fmt=".2f", pct_mult=1):
        now  = float(val_now  * pct_mult) if pd.notna(val_now)  else None
        prev = float(val_first * pct_mult) if pd.notna(val_first) else None
        delta = now - prev if now is not None and prev is not None else None
        val_str  = f"{now:{fmt}}" if now  is not None else "—"
        dlt_str  = f"{delta:+{fmt}}" if delta is not None else None
        return label, val_str, dlt_str

    m1, m2, m3, m4, m5 = st.columns(5)
    _, v, d = delta_metric("Prezzo", latest.get("prezzo"), first.get("prezzo"), ".2f")
    m1.metric("Prezzo", v, d)
    _, v, d = delta_metric("1 anno", latest.get("ret_12m"), first.get("ret_12m"), ".1f", 100)
    m2.metric("1 anno (%)", v, d)
    _, v, d = delta_metric("Prezzo/utili", latest.get("pe"), first.get("pe"), ".1f")
    m3.metric("Prezzo/utili", v, d, delta_color="off")
    _, v, d = delta_metric("ROE", latest.get("roe"), first.get("roe"), ".1f", 100)
    m4.metric("Redditività (%)", v, d)
    _, v, d = delta_metric("Debito", latest.get("de_ratio"), first.get("de_ratio"), ".2f")
    m5.metric("Debito/capitale", v, d, delta_color="inverse")
    st.caption("Le frecce dicono quanto è cambiato dal primo salvataggio.")

    # ── Grafico evoluzione prezzo ─────────────────────────────────────────────────
    tab1, tab2, tab3 = st.tabs(["Prezzo", "Bilanci", "Tutti i salvataggi"])

    with tab1:
        if evo["prezzo"].notna().sum() >= 2:
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=evo["data_snapshot"], y=evo["prezzo"],
                mode="lines+markers",
                name="Prezzo",
                line=dict(color="#1a5276", width=2.5),
                marker=dict(size=7),
            ))
            # Zona colorata verde/rosso rispetto alla prima osservazione
            fig.add_hline(
                y=float(first["prezzo"]),
                line_dash="dash",
                line_color="#999",
                annotation_text=f"Inizio: {simbolo}{float(first['prezzo']):.2f}",
            )
            fig.update_layout(
                height=320,
                margin=dict(l=10, r=10, t=20, b=10),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="#f9f9f9",
                xaxis=dict(showgrid=True, gridcolor="#e0e0e0"),
                yaxis=dict(title="Prezzo", showgrid=True, gridcolor="#e0e0e0"),
            )
            st.plotly_chart(fig, width="stretch")
        else:
            st.info("Per il grafico servono almeno 2 salvataggi.")

    with tab2:
        # Grafico multi-linea metriche fondamentali
        metrics_to_plot = {
            "1 anno (%)": "ret_12m",
            "Redditività (%)":     "roe",
            "Oscillazione (%)": "vol_ann",
        }

        fig2 = go.Figure()
        colors = ["#1a5276", "#2d7a2d", "#b38600"]
        for i, (label, col) in enumerate(metrics_to_plot.items()):
            if col in evo.columns and evo[col].notna().sum() >= 2:
                y_vals = evo[col] * 100  # converti in %
                fig2.add_trace(go.Scatter(
                    x=evo["data_snapshot"], y=y_vals,
                    mode="lines+markers",
                    name=label,
                    line=dict(color=colors[i % len(colors)], width=2),
                    marker=dict(size=6),
                ))

        if fig2.data:
            fig2.update_layout(
                height=320,
                margin=dict(l=10, r=10, t=20, b=10),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="#f9f9f9",
                yaxis=dict(title="%", showgrid=True, gridcolor="#e0e0e0"),
                xaxis=dict(showgrid=True, gridcolor="#e0e0e0"),
                legend=dict(orientation="h"),
            )
            st.plotly_chart(fig2, width="stretch")

            # Prezzo/utili e debito su un altro grafico
            fig3 = go.Figure()
            for label, col, color in [("Prezzo/utili", "pe", "#8e44ad"), ("Debito/capitale", "de_ratio", "#c0392b")]:
                if col in evo.columns and evo[col].notna().sum() >= 2:
                    fig3.add_trace(go.Scatter(
                        x=evo["data_snapshot"], y=evo[col],
                        mode="lines+markers",
                        name=label,
                        line=dict(color=color, width=2),
                        marker=dict(size=6),
                    ))
            if fig3.data:
                fig3.update_layout(height=260, margin=dict(l=10, r=10, t=20, b=10),
                                   paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="#f9f9f9",
                                   legend=dict(orientation="h"))
                st.plotly_chart(fig3, width="stretch")
        else:
            st.info("Per il grafico servono almeno 2 salvataggi.")

    with tab3:
        # Tabella completa snapshot
        display_evo = evo.copy()
        for pct_col in ["ret_6m", "ret_12m", "vol_ann", "roe", "gross_margin", "div_yield"]:
            if pct_col in display_evo.columns:
                display_evo[pct_col] = pd.to_numeric(display_evo[pct_col], errors="coerce") * 100

        show_cols = [c for c in ["data_snapshot", "prezzo", "ret_6m", "ret_12m",
                                  "vol_ann", "pe", "roe", "de_ratio", "div_yield",
                                  "tier", "note", "fonte"] if c in display_evo.columns]

        if "tier" in display_evo.columns:
            display_evo["tier"] = display_evo["tier"].map(nome_tier)
        st.dataframe(
            display_evo[show_cols].sort_values("data_snapshot", ascending=False),
            width="stretch",
            hide_index=True,
            column_config={
                "data_snapshot": st.column_config.DatetimeColumn("Data", format="DD/MM/YYYY"),
                "tier": st.column_config.TextColumn("Qualità dati", help=AIUTO_TIER),
                "prezzo": st.column_config.NumberColumn("Prezzo", format="%.2f"),
                "ret_6m": st.column_config.NumberColumn("6 mesi", format="%.1f%%"),
                "ret_12m": st.column_config.NumberColumn("1 anno", format="%.1f%%"),
                "vol_ann": st.column_config.NumberColumn("Oscillazione", format="%.1f%%"),
                "pe": st.column_config.NumberColumn("Prezzo/utili", format="%.1f"),
                "roe": st.column_config.NumberColumn("Redditività", format="%.1f%%"),
                "de_ratio": st.column_config.NumberColumn("Debito/capitale", format="%.2f"),
                "div_yield": st.column_config.NumberColumn("Dividendo", format="%.2f%%"),
            },
        )

    # ── Eliminazione ─────────────────────────────────────────────────────────────
    with st.expander("Cancella la storia di questo titolo", expanded=False):
        st.warning(f"Cancella **tutti i salvataggi** di {sel_ticker}. Non si può annullare.")
        confirm = st.checkbox(f"Confermo: cancella tutto di {sel_ticker}")
        if st.button("Cancella per sempre", key="btn_del_pref"):
            if not confirm:
                st.error("Spunta la casella di conferma prima di procedere.")
            else:
                with st.spinner("Eliminazione in corso..."):
                    ok = delete_ticker_history(sel_ticker)
                if ok:
                    fatto(f"Storia di {sel_ticker} cancellata")
                    st.session_state["preferiti_df"] = None
                    st.rerun()
                else:
                    st.error("Google non risponde: non ho cancellato niente, oppure solo una parte. Riprova.")

    # ── Panoramica tutti i Preferiti ─────────────────────────────────────────────
    st.subheader("Tutti i titoli, ultimo salvataggio")

    # Salvato ilshot per ogni ticker
    latest_all = (
        pref_df.sort_values("data_snapshot")
        .groupby("ticker")
        .tail(1)   # non .last(): riempirebbe i vuoti con valori vecchi
        .reset_index(drop=True)
    )

    if not latest_all.empty:
        for pct_col in ["ret_6m", "ret_12m", "vol_ann", "roe", "div_yield"]:
            if pct_col in latest_all.columns:
                latest_all[pct_col] = pd.to_numeric(latest_all[pct_col], errors="coerce") * 100

        snap_counts = pref_df.groupby("ticker").size().reset_index(name="n_snapshot")
        latest_all = latest_all.merge(snap_counts, on="ticker", how="left")

        show_all = [c for c in ["nome", "prezzo", "ret_12m", "ticker", "settore",
                                 "pe", "roe", "tier", "data_snapshot", "n_snapshot"]
                    if c in latest_all.columns]
        if "tier" in latest_all.columns:
            latest_all["tier"] = latest_all["tier"].map(nome_tier)
        st.dataframe(
            latest_all[show_all],
            width="stretch",
            hide_index=True,
            column_config={
                "tier": st.column_config.TextColumn("Qualità dati", help=AIUTO_TIER),
                "prezzo":       st.column_config.NumberColumn("Prezzo", format="%.2f"),
                "ret_12m":      st.column_config.NumberColumn("1 anno", format="%.1f%%"),
                "pe":           st.column_config.NumberColumn("Prezzo/utili", format="%.1f"),
                "roe":          st.column_config.NumberColumn("Redditività", format="%.1f%%"),
                "data_snapshot":st.column_config.DatetimeColumn("Salvato il", format="DD/MM/YYYY"),
                "ticker": st.column_config.TextColumn("Sigla"), "nome": st.column_config.TextColumn("Titolo"),
                "settore": st.column_config.TextColumn("Settore"),
                "n_snapshot":   st.column_config.NumberColumn("Quanti salvataggi"),
            },
        )
