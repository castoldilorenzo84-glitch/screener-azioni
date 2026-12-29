"""
titolo.py — Tutto su un titolo: in breve, valore stimato, grafico, dividendi.
Il titolo scelto resta lo stesso cambiando pagina ed è nell'indirizzo (?t=), quindi sopravvive a una ricarica.
"""

import streamlit as st

from utils import seguiti
from utils.config import pulisci_ticker
from viste import breve, dividendi, grafico, valore
from viste.comuni import fatto, in_classifica, nome, pct, prezzi, scegli_titolo, scelta, segui, soldi

SEZIONI = {"In breve": breve, "Valore": valore, "Grafico": grafico, "Dividendi": dividendi}

scelto = st.session_state.get("titolo") or pulisci_ticker(st.query_params.get("t", "")) or None
ticker = scegli_titolo("Titolo", scelto)
if ticker is None:
    st.info("Scegli un titolo qui sopra, oppure toccane uno in Trova.")
    st.stop()
st.session_state["titolo"] = ticker
if st.query_params.get("t") != ticker:
    st.query_params["t"] = ticker

st.title(nome(ticker))
storia = prezzi(ticker)
if storia is None:
    st.warning(f"Yahoo non dà il prezzo di {ticker}. Controlla la sigla o riprova fra qualche minuto.")
    if ticker not in in_classifica():
        if ticker in seguiti.elenco() and st.button("Togli dai Seguiti"):
            seguiti.togli([ticker])
            st.rerun()
        st.stop()
else:
    chiusure = storia["close"]
    a, b = st.columns(2)
    a.metric(f"Chiusura del {storia.index[-1]:%d/%m}", soldi(chiusure.iloc[-1], ticker),
             pct(chiusure.iloc[-1] / chiusure.iloc[-2] - 1, True, 1) if len(chiusure) > 1 else None)
    b.metric("In un anno" if len(chiusure) > 240 else "Da quando è quotato",
             pct(chiusure.iloc[-1] / chiusure.iloc[0] - 1, True))

azioni = st.container(horizontal=True)
if ticker in seguiti.elenco():
    if azioni.button("★ Lo segui", help="Tocca per non seguirlo più", width="stretch"):
        seguiti.togli([ticker])
        fatto(f"Tolto dai Seguiti: {nome(ticker)}")
        st.rerun()
elif azioni.button("☆ Segui", width="stretch"):
    segui([ticker])
    st.rerun()
if azioni.button("Registra acquisto", type="primary", width="stretch"):
    st.session_state["acquisto"] = ticker
    st.switch_page("pagine/portafoglio.py")

SEZIONI[scelta("Sezione", SEZIONI, "sezione")].mostra(ticker)
