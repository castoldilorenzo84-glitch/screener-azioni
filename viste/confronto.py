"""
confronto.py — I titoli seguiti uno contro l'altro: punteggio su prezzi e bilanci, e i primi cinque in dettaglio.
"""

import pandas as pd
import streamlit as st

from utils import seguiti
from utils.config import AIUTO_TIER, SCORING_WEIGHTS, nome_tier
from utils.data import fetch_watchlist_all, get_fmp_key, problemi
from utils.scoring import compute_watchlist_scores
from utils.storage import gdrive_available, save_snapshot
from viste import primi5
from viste.comuni import con_sigla

VOCI = {
    "mom_6m":  "Rendimento a 6 mesi",
    "mom_12m": "Rendimento a 1 anno",
    "roe":     "Redditività (ROE)",
    "de_inv":  "Poco debito",
    "margin":  "Margine sulle vendite",
    "lowvol":  "Prezzo che oscilla poco",
    "pe_inv":  "Prezzo basso rispetto agli utili",
    "div_yld": "Dividendo",
}
COLONNE = {
    "rank":         st.column_config.NumberColumn("Posto", width="small"),
    "ticker":       st.column_config.TextColumn("Sigla", width="small"),
    "nome":         st.column_config.TextColumn("Titolo", width="small"),
    "settore":      st.column_config.TextColumn("Settore", width="medium"),
    "mktcap_M":     st.column_config.NumberColumn("Dimensione (milioni)", format="%,.0f", width="small",
                        help="Quanto vale in borsa tutta l'azienda"),
    "prezzo":       st.column_config.NumberColumn("Prezzo", format="%.2f", width="small"),
    "fv_quick":     st.column_config.NumberColumn("Valore veloce", format="%.2f", width="small",
                        help="Stima rapida: utili per azione moltiplicati per il prezzo/utili medio del settore"),
    "fv_discount":  st.column_config.NumberColumn("Sconto", format="%+.0f%%", width="small",
                        help="Con il + costa meno del valore veloce, con il - costa di più"),
    "ret_6m":       st.column_config.NumberColumn("6 mesi", format="%+.1f%%", width="small"),
    "ret_12m":      st.column_config.NumberColumn("1 anno", format="%+.0f%%", width="small"),
    "vol_ann":      st.column_config.NumberColumn("Oscillazione", format="%.0f%%", width="small",
                        help="Quanto si muove il prezzo in un anno normale"),
    "pe":           st.column_config.NumberColumn("Prezzo/utili", format="%.1f", width="small"),
    "roe":          st.column_config.NumberColumn("Redditività (ROE)", format="%.1f%%", width="small"),
    "gross_margin": st.column_config.NumberColumn("Margine", format="%.1f%%", width="small"),
    "de_ratio":     st.column_config.NumberColumn("Debito/capitale", format="%.2f", width="small"),
    "div_yield":    st.column_config.NumberColumn("Dividendo", format="%.2f%%", width="small"),
    "score":        st.column_config.NumberColumn("Punteggio grezzo", format="%.3f", width="small"),
    "percentile":   st.column_config.ProgressColumn("Punteggio", min_value=0, max_value=100, format="%d", width="small",
                        help="100 = il migliore fra i titoli che segui. Cambia se aggiungi o togli titoli"),
    "tier_badge":   st.column_config.TextColumn("Qualità dati", width="small", help=AIUTO_TIER),
    "sharpe":       st.column_config.NumberColumn("Resa/rischio", format="%.2f", width="small",
                        help="Sharpe: (rendimento a 1 anno - 4,5%) diviso oscillazione. Sopra 1 è buono"),
    "sortino":      st.column_config.NumberColumn("Resa/rischio di calo", format="%.2f", width="small",
                        help="Sortino stimato: lo Sharpe diviso 0,70"),
}
PRINCIPALI = ["nome", "percentile", "ret_12m", "fv_discount"]


def aggiorna(titoli):
    prog = st.progress(0, text="Leggo i dati...")
    grezzi = fetch_watchlist_all(titoli, progress_cb=lambda quota, testo: prog.progress(quota, text=testo))
    prog.empty()
    if grezzi.empty:
        st.error("Nessun dato ricevuto. Riprova fra qualche minuto.")
        return
    st.session_state["watchlist_data"] = compute_watchlist_scores(grezzi)
    st.session_state["last_update"] = pd.Timestamp.now(tz="Europe/Rome").strftime("%d/%m alle %H:%M")


def mostra():
    titoli = seguiti.elenco()
    if len(titoli) < 2:
        st.info("Per un confronto servono almeno 2 titoli. Aggiungili nella Lista.")
        return
    df = st.session_state.get("watchlist_data")
    if st.button("Aggiorna i dati" if df is not None else f"Confronta i {len(titoli)} titoli", type="primary",
                 width="stretch"):
        aggiorna(titoli)
        df = st.session_state.get("watchlist_data")
    if df is None or df.empty:
        st.caption("Scarico prezzi e bilanci, poi metto i titoli in ordine. "
                   + ("Per i titoli USA uso Financial Modeling Prep, per gli altri Yahoo." if get_fmp_key() else "Fonte: Yahoo."))
        return
    st.caption(f"Dati del {st.session_state.get('last_update', '—')}.")
    for frase in problemi(df):
        st.warning(frase)
    if "pesi_dinamici" in st.session_state:
        st.info("Il punteggio usa i pesi adattati al clima di mercato. Si cambia in Altro, Clima di mercato.")

    display = df.reset_index().copy()
    for pct_col in ["ret_6m", "ret_12m", "vol_ann", "roe", "gross_margin", "div_yield", "fv_discount"]:
        if pct_col in display.columns:
            display[pct_col] = pd.to_numeric(display[pct_col], errors="coerce") * 100
    display["tier_badge"] = display["tier"].map(nome_tier)
    display["nome"] = display["nome"].where(display["nome"].fillna("") != "", display["ticker"])

    tutte = st.toggle("Mostra tutti i dati", key="confronto_tutte")
    colonne = PRINCIPALI + ([c for c in COLONNE if c not in PRINCIPALI] if tutte else [])
    st.dataframe(display.sort_values("rank")[[c for c in colonne if c in display.columns]],
                 column_config=COLONNE, width="stretch", hide_index=True)
    st.caption("Il punteggio confronta fra loro solo i titoli che segui. Non dice quanto è probabile guadagnare.")

    primi5.mostra(df)

    with st.expander("Salva i dati di oggi nella Storia"):
        if not gdrive_available():
            st.info("Serve Google Sheets, che non è ancora collegato.")
        else:
            pref_col1, pref_col2 = st.columns([3, 2])
            with pref_col1:
                save_selection = st.multiselect(
                    "Quali titoli",
                    options=display["ticker"].tolist(), format_func=con_sigla, placeholder="Scegli",
                    key="save_pref_selection",
                )
                note_pref = st.text_input("Note (facoltative)", key="note_preferiti")
            with pref_col2:
                st.write("")
                st.write("")
                if st.button("Salva i dati di oggi", width="stretch"):
                    if not save_selection:
                        st.warning("Scegli almeno un titolo.")
                    else:
                        saved = 0
                        for ticker in save_selection:
                            row = display[display["ticker"] == ticker].iloc[0].to_dict()
                            # Converti percentuali al formato decimale
                            for pct_col in ["ret_6m", "ret_12m", "vol_ann", "roe", "gross_margin", "div_yield"]:
                                if pct_col in row and row[pct_col] is not None:
                                    try:
                                        row[pct_col] = float(row[pct_col]) / 100
                                    except Exception:
                                        pass
                            ok = save_snapshot(row, note=note_pref, fonte="watchlist")
                            if ok:
                                saved += 1
                        st.session_state["preferiti_df"] = None   # da rileggere
                        if saved == len(save_selection):
                            st.success(f"Salvati i dati di {saved} titoli. Li trovi in Storia.")
                        else:
                            st.error(f"Salvati {saved} titoli su {len(save_selection)}: Google non ha risposto per gli altri.")


    # ── Z-scores breakdown ────────────────────────────────────────────────────
    with st.expander("Punteggio voce per voce", expanded=False):
        z_cols = [c for c in ["ticker", "z_mom6m", "z_mom12m", "z_roe", "z_de",
                               "z_margin", "z_lowvol", "z_pe", "z_div", "score"] if c in display.columns]
        z_cfg = {c: st.column_config.NumberColumn(c, format="%.3f") for c in z_cols if c != "ticker"}
        st.dataframe(display.sort_values("rank")[z_cols], column_config=z_cfg,
                     width="stretch", height=350, hide_index=True)

    with st.expander("Quanto pesa ogni voce"):
        pesi = st.session_state.get("pesi_dinamici", SCORING_WEIGHTS)
        st.table(pd.DataFrame([{"Voce": VOCI.get(k, k), "Peso": f"{v:.0%}"} for k, v in pesi.items()]).set_index("Voce"))
        st.caption("In più: resa/rischio 5% e sconto sul valore 8%.")
