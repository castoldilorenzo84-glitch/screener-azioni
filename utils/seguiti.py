"""
seguiti.py — La lista dei titoli seguiti, unico punto che la legge e la modifica.
Con Google Sheets la lista è salvata nel foglio "Watchlist"; senza, resta nell'indirizzo della pagina.
Un errore di Google non è una lista vuota: le modifiche restano in attesa e si ritentano.
"""

from datetime import date
from typing import Dict, Iterable

import streamlit as st

from utils.config import pulisci_ticker
from utils.segreti import leggi_segreto
from utils.storage import SHEET_NAME_DEFAULT, apri_foglio, gdrive_available

COLONNE = ["ticker", "data"]
PARAMETRO = "seguiti"


def _sincronizza() -> None:
    """Applica al foglio le modifiche in attesa, poi prende la lista dal foglio."""
    s = st.session_state
    try:
        ws = apri_foglio(leggi_segreto("GSHEET_NAME", SHEET_NAME_DEFAULT), "Watchlist", COLONNE)
        if ws is None:
            raise ConnectionError
        valori = ws.get_all_values()
        if not valori or valori[0][:len(COLONNE)] != COLONNE:   # foglio creato a metà o a mano
            ws.insert_row(COLONNE, 1)
            valori = [COLONNE, *(v for v in valori if any(v))]
        dal_foglio = {v[0]: v[1] for v in valori[1:] if v[0]}
        for i in reversed(range(1, len(valori))):
            if valori[i][0] in s["seguiti_da_togliere"]:
                ws.delete_rows(i + 1)
                dal_foglio.pop(valori[i][0], None)
        nuovi = {t: s["seguiti_date"][t] for t in s["seguiti_da_aggiungere"] if t not in dal_foglio}
        if nuovi:
            ws.append_rows([[t, d] for t, d in nuovi.items()])
            dal_foglio |= nuovi
    except Exception:
        s["seguiti_stato"] = "errore"
        return
    s["seguiti_da_aggiungere"], s["seguiti_da_togliere"] = [], []
    _imposta(dal_foglio)
    s["seguiti_stato"] = "salvata"


def _imposta(lista: Dict[str, str]) -> None:
    s = st.session_state
    if set(lista) != set(s["watchlist_tickers"]):
        s["watchlist_data"] = None   # il confronto vale solo per la lista con cui è stato calcolato
    s["watchlist_tickers"], s["seguiti_date"] = list(lista), dict(lista)


def carica() -> None:
    """Da chiamare a ogni giro: legge la lista una volta per sessione."""
    s = st.session_state
    if "seguiti_stato" not in s:
        s["seguiti_date"], s["seguiti_da_aggiungere"], s["seguiti_da_togliere"] = {}, [], []
        s["watchlist_tickers"], s["watchlist_data"] = [], None
        if gdrive_available():
            _sincronizza()
        else:
            s["seguiti_stato"] = "indirizzo"
            voci = [v.partition(":") for v in st.query_params.get(PARAMETRO, "").split(",") if v]
            _imposta({pulisci_ticker(t): d for t, _, d in voci if pulisci_ticker(t)})
    if s["seguiti_stato"] == "indirizzo":
        testo = ",".join(f"{t}:{s['seguiti_date'][t]}" for t in s["watchlist_tickers"])
        if testo and st.query_params.get(PARAMETRO) != testo:
            st.query_params[PARAMETRO] = testo
        elif not testo and PARAMETRO in st.query_params:
            del st.query_params[PARAMETRO]


def elenco() -> list:
    return list(st.session_state.get("watchlist_tickers", []))


def aggiungi(tickers: Iterable[str]) -> list:
    """Aggiunge i titoli che mancano e ritorna quelli nuovi."""
    s = st.session_state
    nuovi = [t for t in dict.fromkeys(map(pulisci_ticker, tickers)) if t and t not in s["watchlist_tickers"]]
    if nuovi:
        s["seguiti_da_aggiungere"] = s["seguiti_da_aggiungere"] + nuovi
        s["seguiti_da_togliere"] = [t for t in s["seguiti_da_togliere"] if t not in nuovi]
        _imposta({**s["seguiti_date"], **{t: date.today().isoformat() for t in nuovi}})
        riprova()
    return nuovi


def togli(tickers: Iterable[str]) -> None:
    s, via = st.session_state, set(tickers)
    s["seguiti_da_togliere"] = s["seguiti_da_togliere"] + sorted(via)
    s["seguiti_da_aggiungere"] = [t for t in s["seguiti_da_aggiungere"] if t not in via]
    _imposta({t: d for t, d in s["seguiti_date"].items() if t not in via})
    riprova()


def riprova() -> None:
    if st.session_state["seguiti_stato"] != "indirizzo":
        _sincronizza()
