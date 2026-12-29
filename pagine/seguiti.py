"""
seguiti.py — I titoli che segui: la lista, il confronto fra loro e la storia dei salvataggi.
"""

import pandas as pd
import streamlit as st

from utils import seguiti
from utils.data import fetch_prices_batch
from viste import confronto, storia
from viste.comuni import apri, con_sigla, fatto, guida_google, nome, pct, scegli_titolo, scelta, segui, soldi


def lista():
    s = st.session_state
    if s["seguiti_stato"] == "errore":
        st.error("Google Sheets non risponde: la lista qui sotto può essere incompleta e le ultime modifiche "
                 "non sono salvate.")
        if st.button("Riprova"):
            seguiti.riprova()
            st.rerun()
    elif s["seguiti_stato"] == "indirizzo" and seguiti.elenco():
        st.info("La lista è salvata nell'indirizzo di questa pagina: **aggiungila ai preferiti del telefono** per "
                "ritrovarla. Con Google Sheets collegato si salva da sola.")
        guida_google()

    giro = s.setdefault("seguiti_giro", 0)
    if nuovo := scegli_titolo("Aggiungi un titolo", chiave=f"seguiti_nuovo_{giro}"):
        segui([nuovo])
        s["seguiti_giro"] = giro + 1   # svuota la casella
        st.rerun()

    titoli = seguiti.elenco()
    if not titoli:
        st.info("Non segui ancora nessun titolo. Cercane uno qui sopra o premi «Segui» nella sua pagina.")
        return
    with st.spinner("Leggo i prezzi..."):
        prezzi = fetch_prices_batch(tuple(titoli), period="1y")
    with st.container(key="righe_seguiti"):
        for t in titoli:
            serie = prezzi[t] if t in prezzi else pd.Series(dtype=float)
            serie = (serie.iloc[:, 0] if serie.ndim == 2 else serie).dropna()   # con un solo titolo è una tabella
            testo = f"**{nome(t)}** · prezzo non disponibile"
            if len(serie):
                dal = pd.to_datetime(s["seguiti_date"].get(t), errors="coerce")
                prima = serie[serie.index.tz_localize(None) <= dal] if pd.notna(dal) else []
                da_quando = f" · {pct(serie.iloc[-1] / prima.iloc[-1] - 1, True, 1)} da quando lo segui" if len(prima) else ""
                testo = f"**{nome(t)}** · {soldi(serie.iloc[-1], t)}{da_quando}"
            if st.button(testo, key=f"apri_{t}", width="stretch"):
                apri(t)
    with st.expander("Togli titoli o aggiungine molti insieme"):
        via = st.pills("Da togliere", titoli, format_func=con_sigla, selection_mode="multi", key=f"via_{len(titoli)}")
        if st.button("Togli", disabled=not via):
            seguiti.togli(via)
            fatto(f"Tolti dai Seguiti: {len(via)}")
            st.rerun()
        molti = st.text_input("Sigle da aggiungere", placeholder="Es. AAPL, MSFT, ENI.MI", key=f"molti_{giro}")
        if st.button("Aggiungi", disabled=not molti):
            segui(molti.replace(",", " ").split())
            s["seguiti_giro"] = giro + 1
            st.rerun()


st.title("Titoli che segui")
{"Lista": lista, "Confronto": confronto.mostra, "Storia": storia.mostra}[
    scelta("Vista", ["Lista", "Confronto", "Storia"], "vista_seguiti")]()
