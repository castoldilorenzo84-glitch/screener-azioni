"""
indice.py — Cerca per indice: scarica un indice intero, colora i titoli e porta i migliori nei Seguiti
Borsa → Indice → Scarica → Tabella → Seguiti
"""

import streamlit as st
import pandas as pd
import numpy as np
import time
from utils.config import MERCATI, settore_standard
from utils.data import get_tickers_for_index, fetch_universe_data, senza_fondamentali
from utils.scoring import apply_universe_ratings, select_auto_top_n, compute_universe_score
from viste.comuni import nome, segui
from utils.settori import get_sector_momentum, build_sector_table, sector_status_label, sector_bonus


# ─── helpers UI ──────────────────────────────────────────────────────────────

def _fmt_pct(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "—"
    return f"{v:+.1%}"

def _fmt_num(v, dec=1):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "—"
    return f"{v:,.{dec}f}"

def _color_row(row):
    """Ritorna stile CSS per una riga basato sul rating."""
    mapping = {"verde": "#e8f8e8", "giallo": "#fffce0", "rosso": "#fde8e8"}
    bg = mapping.get(row.get("rating", ""), "")
    return [f"background-color: {bg}" for _ in row]

def _badge(rating: str) -> str:
    labels = {"verde": "🟢", "giallo": "🟡", "rosso": "🔴"}
    return labels.get(rating, "—")


# ─── pagina principale ───────────────────────────────────────────────────────

st.title("Cerca per indice")
st.caption("Scegli un indice, scaricalo e aggiungi ai Seguiti i titoli che ti interessano.")

# ── Pannello Momentum Settoriale ─────────────────────────────────────────────
with st.expander("Quali settori stanno andando meglio", expanded=False):
    with st.spinner("Caricamento momentum settori..."):
        sector_mom = get_sector_momentum()

    if sector_mom:
        df_sect = build_sector_table(sector_mom)
        st.caption("Rendimento degli ETF settoriali USA rispetto all'S&P 500 negli ultimi 3 mesi.")

        col_s1, col_s2, col_s3 = st.columns(3)
        favo  = [k for k,v in sector_mom.items() if v["status"] == "favorevole"]
        neutr = [k for k,v in sector_mom.items() if v["status"] == "neutro"]
        sfavo = [k for k,v in sector_mom.items() if v["status"] == "sfavorevole"]
        with col_s1:
            st.success(f"🟢 **Favorevoli ({len(favo)})**\n\n" + "\n\n".join(f"• {s}" for s in favo) if favo else "🟢 Nessuno")
        with col_s2:
            st.warning(f"🟡 **Neutri ({len(neutr)})**\n\n" + "\n\n".join(f"• {s}" for s in neutr) if neutr else "🟡 Nessuno")
        with col_s3:
            st.error(f"🔴 **Sfavorevoli ({len(sfavo)})**\n\n" + "\n\n".join(f"• {s}" for s in sfavo) if sfavo else "🔴 Nessuno")

        st.dataframe(
            df_sect,
            width="stretch",
            hide_index=True,
            column_config={
                "Ret 3M":     st.column_config.NumberColumn("3 mesi", format="%.1f%%"),
                "Vs S&P 500": st.column_config.NumberColumn("Contro il mercato", format="%.1f%%"),
                "Ret 6M":     st.column_config.NumberColumn("6 mesi", format="%.1f%%"),
            }
        )
        st.caption("I settori forti spostano un po' più in alto i loro titoli nella tabella, quelli deboli più in basso.")
    else:
        st.info("Dati settoriali non disponibili. Controlla la connessione.")

# ── Controlli selezione ──────────────────────────────────────────────────────
col1, col2, col3 = st.columns([2, 2, 1])

with col1:
    borsa = st.selectbox(
        "Paese",
        options=list(MERCATI.keys()),
        key="sel_borsa",
    )

with col2:
    indici_disponibili = MERCATI[borsa]["indici"]
    indice = st.selectbox(
        "Indice",
        options=indici_disponibili,
        key="sel_indice",
    )

with col3:
    st.write("")
    st.write("")
    carica_btn = st.button("Scarica i dati", type="primary", width="stretch")

# ── Legenda ──────────────────────────────────────────────────────────────────
with st.expander("Cosa vogliono dire i colori", expanded=False):
    lcol1, lcol2, lcol3 = st.columns(3)
    with lcol1:
        st.success("**🟢 Verde** — Opportunità\n\nAlmeno 3 di questi: prezzo/utili fra 5 e 35 · redditività (ROE) sopra 8% · debito/capitale sotto 1,5 · in salita da 6 mesi · vale più di 2 miliardi")
    with lcol2:
        st.warning("**🟡 Giallo** — Da valutare\n\nMeno di 3 criteri su 5, o dati mancanti.")
    with lcol3:
        st.error("**🔴 Rosso** — Segnali negativi\n\nNe basta uno: in perdita o prezzo/utili sopra 60 · redditività negativa · debito/capitale sopra 3 · sceso più del 30% in un anno")

# ── Caricamento dati ─────────────────────────────────────────────────────────
if carica_btn:
    st.session_state["universe_data"] = None

    with st.spinner(f"Caricamento {indice} in corso..."):
        prog = st.progress(0, text="Leggo l'elenco dei titoli...")

        def update_prog(pct, msg):
            prog.progress(pct, text=msg)

        # 1. Lista ticker
        tickers_df = get_tickers_for_index(indice)
        if tickers_df.empty:
            st.error("Non riesco a leggere l'elenco dei titoli. Riprova fra qualche minuto.")
            st.stop()

        update_prog(0.05, f"Trovati {len(tickers_df)} titoli. Scarico i prezzi...")

        # 2. Fetch dati completi
        df = fetch_universe_data(tickers_df, progress_cb=update_prog)

        # 3. Applica rating
        df = apply_universe_ratings(df)

        # 4. Score per ranking + bonus settoriale
        df["__score"] = df.apply(compute_universe_score, axis=1)

        # Applica bonus/malus settoriale se disponibile
        if sector_mom:
            df["__score"] = df.apply(
                lambda row: row["__score"] + sector_bonus(
                    str(row.get("settore", "")), sector_mom
                ), axis=1
            )
            df["settore_status"] = df["settore"].apply(
                lambda s: sector_status_label(sector_mom.get(settore_standard(s), {}).get("status", ""))
            )
        else:
            df["settore_status"] = "⚪ N/D"

        df = df.sort_values("__score", ascending=False).reset_index(drop=True)

        prog.progress(1.0, "Completato!")
        time.sleep(0.3)
        prog.empty()

    st.session_state["universe_data"], st.session_state["universe_indice"] = df, indice
    total = len(df)
    verdi  = (df["rating"] == "verde").sum()
    gialli = (df["rating"] == "giallo").sum()
    rossi  = (df["rating"] == "rosso").sum()
    st.success(f"✅ **{total} titoli scaricati** — 🟢 {verdi} Verdi  🟡 {gialli} Gialli  🔴 {rossi} Rossi")

    mancanti = senza_fondamentali(df)
    if mancanti > 0.2 * total:
        st.warning(f"⚠️ Per {mancanti} titoli su {total} mancano i bilanci: "
                   "il loro colore si basa quasi solo sui prezzi. Riprova più tardi.")

# ── Tabella Universe ─────────────────────────────────────────────────────────
df: pd.DataFrame = st.session_state.get("universe_data")

if df is not None and not df.empty:

    # Filtri rapidi
    frow1, frow2, frow3, frow4 = st.columns([1, 1, 1, 1])
    with frow1:
        filter_rating = st.multiselect(
            "Colore",
            options=["🟢 Verde", "🟡 Giallo", "🔴 Rosso"],
            default=["🟢 Verde", "🟡 Giallo"],
            key="filter_rating",
        )
    with frow2:
        filter_settore = st.multiselect(
            "Settore",
            options=sorted(df["settore"].dropna().unique().tolist()),
            key="filter_settore", placeholder="Tutti",
        )
    with frow3:
        filter_mktcap = st.slider(
            "Dimensione minima (milioni)",
            min_value=0, max_value=50000, value=0, step=500,
            key="filter_mktcap",
        )
    with frow4:
        search_ticker = st.text_input("Nome o sigla", key="search_ticker").upper().strip()

    # Applica filtri
    display_df = df.copy()
    rating_map_inv = {"🟢 Verde": "verde", "🟡 Giallo": "giallo", "🔴 Rosso": "rosso"}
    if filter_rating:
        allowed = [rating_map_inv[r] for r in filter_rating]
        display_df = display_df[display_df["rating"].isin(allowed)]
    if filter_settore:
        display_df = display_df[display_df["settore"].isin(filter_settore)]
    if filter_mktcap > 0:
        display_df = display_df[display_df["mktcap_M"].fillna(0) >= filter_mktcap]
    if search_ticker:
        display_df = display_df[
            display_df["ticker"].str.upper().str.contains(search_ticker) |
            display_df["nome"].str.upper().str.contains(search_ticker, na=False)
        ]

    st.caption(f"{st.session_state.get('universe_indice', '')}: **{len(display_df)}** titoli su {len(df)}, dal migliore al peggiore")

    # Checkbox selezione manuale
    display_df = display_df.copy()
    display_df.insert(0, "✅ Seleziona", False)

    # Prepara colonne formattate per display
    display_df["Rating"] = display_df["rating"].map(_badge)
    show_cols = ["✅ Seleziona", "nome", "Rating", "ret_12m", "ticker", "settore", "settore_status",
                 "mktcap_M", "prezzo", "ret_6m", "vol_ann", "pe", "roe", "de_ratio"]
    # Rimuovi settore_status se non esiste
    show_cols = [c for c in show_cols if c in display_df.columns or c in ["✅ Seleziona", "Rating"]]

    col_config = {
        "✅ Seleziona":   st.column_config.CheckboxColumn("✅", width="small"),
        "ticker":         st.column_config.TextColumn("Sigla", width="small"),
        "nome":           st.column_config.TextColumn("Titolo", width="small"),
        "settore":        st.column_config.TextColumn("Settore", width="medium"),
        "settore_status": st.column_config.TextColumn("Settore ora", width="small"),
        "mktcap_M":       st.column_config.NumberColumn("Dimensione (milioni)", format="%,.0f", width="small"),
        "prezzo":         st.column_config.NumberColumn("Prezzo", format="%.2f", width="small"),
        "ret_6m":         st.column_config.NumberColumn("6 mesi", format="%+.1f%%", width="small"),
        "ret_12m":        st.column_config.NumberColumn("1 anno", format="%+.0f%%", width="small"),
        "vol_ann":        st.column_config.NumberColumn("Oscillazione", format="%.1f%%", width="small"),
        "pe":             st.column_config.NumberColumn("Prezzo/utili", format="%.1f", width="small"),
        "roe":            st.column_config.NumberColumn("Redditività (ROE)", format="%.1f%%", width="small"),
        "de_ratio":       st.column_config.NumberColumn("Debito/capitale", format="%.2f", width="small"),
        "Rating":         st.column_config.TextColumn("Colore", width="small"),
    }

    # Percentuali: converti per display
    for pct_col in ["ret_6m", "ret_12m", "vol_ann", "roe"]:
        if pct_col in display_df.columns:
            display_df[pct_col] = pd.to_numeric(display_df[pct_col], errors="coerce") * 100

    edited = st.data_editor(
        display_df[show_cols].reset_index(drop=True),
        column_config=col_config,
        width="stretch",
        height=500,
        hide_index=True,
        key="universe_table",
    )

    # ── Pulsanti di selezione ────────────────────────────────────────────────
    spuntati = int(edited["✅ Seleziona"].sum())
    st.subheader("Aggiungi ai Seguiti")

    btn_col1, btn_col2, btn_col3 = st.columns([2, 2, 3])

    with btn_col1:
        n_auto = st.number_input(
            "Quanti dei migliori",
            min_value=5, max_value=50, value=20, step=5,
            key="n_auto",
            help="Meglio non più di 20: i bilanci gratuiti hanno un limite giornaliero"
        )
        btn_auto = st.button(
            "Aggiungi i migliori",
            type="secondary" if spuntati else "primary",
            width="stretch",
            help="Seleziona i migliori N: prima tutte le verdi, poi le gialle per score",
        )

    with btn_col2:
        st.write("")
        btn_manuale = st.button(
            f"Aggiungi i {spuntati} spuntati" if spuntati > 1 else "Aggiungi quello spuntato" if spuntati else "Aggiungi quelli spuntati",
            type="primary" if spuntati else "secondary",
            width="stretch",
            help="Trasferisci i ticker che hai flaggato manualmente con la checkbox",
        )

    with btn_col3:
        current_wl = st.session_state.get("watchlist_tickers", [])
        if current_wl:
            st.page_link("pagine/seguiti.py", label=f"Vai ai Seguiti ({len(current_wl)})", icon="⭐")
            st.caption(", ".join(map(nome, current_wl[:8])) + ("..." if len(current_wl) > 8 else ""))
        else:
            st.caption("Non segui ancora nessun titolo.")

    # ── Azione: selezione automatica ─────────────────────────────────────────
    if btn_auto:
        auto_tickers = select_auto_top_n(df, n=int(n_auto))
        segui(auto_tickers)
        st.rerun()

    # ── Azione: selezione manuale ─────────────────────────────────────────────
    if btn_manuale:
        selected_rows = edited[edited["✅ Seleziona"] == True]
        if selected_rows.empty:
            st.warning("Spunta prima qualche titolo nella tabella.")
        else:
            selected_tickers = selected_rows["ticker"].tolist()
            segui(selected_tickers)
            st.rerun()

    # ── Mini statistiche ─────────────────────────────────────────────────────
    with st.expander("Numeri dell'indice", expanded=False):
        s1, s2, s3, s4, s5 = st.columns(5)
        with s1:
            st.metric("Titoli", len(df))
        with s2:
            st.metric("🟢 Verdi", (df["rating"] == "verde").sum())
        with s3:
            st.metric("🟡 Gialli", (df["rating"] == "giallo").sum())
        with s4:
            st.metric("🔴 Rossi", (df["rating"] == "rosso").sum())
        with s5:
            avg_ret = df["ret_12m"].mean()
            st.metric("Media a 1 anno", f"{avg_ret*100:+.1f}%" if pd.notna(avg_ret) else "—")

else:
    # Placeholder prima del caricamento
    st.info("Scegli un indice e premi **Scarica i dati**. Per un indice grande come S&P 500 può servire qualche minuto.")
