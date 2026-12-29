"""
comuni.py — Pezzi usati da più pagine: il titolo scelto, i prezzi e i formati italiani.
"""

import json
import math
from pathlib import Path

import streamlit as st

from motore.prezzi import ErroreFonte, Yahoo
from utils import seguiti
from utils.config import pulisci_ticker, valuta

DATI = Path(__file__).resolve().parent.parent / "dati"
PROFILI = {"spinta": "🚀 Spinta", "valore": "💎 Valore nascosto"}


@st.cache_data(show_spinner=False)
def _leggi(nome, modificato):
    return json.loads((DATI / nome).read_text(encoding="utf-8"))


def leggi(nome):
    f = DATI / nome
    return _leggi(nome, f.stat().st_mtime_ns) if f.exists() else None


@st.cache_resource(show_spinner=False)
def _per_ticker(modificato) -> dict:
    return {t["ticker"]: t for t in leggi("classifica.json")["titoli"]}


def in_classifica() -> dict:
    """I titoli della classifica, per ticker (da non modificare: è la stessa copia per tutti)."""
    f = DATI / "classifica.json"
    return _per_ticker(f.stat().st_mtime_ns) if f.exists() else {}


def nome(ticker: str) -> str:
    return in_classifica().get(ticker, {}).get("nome") or ticker


# ── Formati ──────────────────────────────────────────────
def _vuoto(x) -> bool:
    return x is None or (isinstance(x, float) and not math.isfinite(x))


def numero(x, decimali=2, segno=False) -> str:
    if _vuoto(x):
        return "—"
    return f"{x:{'+' if segno else ''},.{decimali}f}".translate(str.maketrans(",.", ".,"))


def soldi(x, ticker="", segno=False, decimali=2) -> str:
    """Un importo nella valuta del titolo; Londra quota in pence."""
    return "—" if _vuoto(x) else f"{numero(x, decimali, segno)} {valuta(ticker).strip()}"


def euro(x, segno=False) -> str:
    return "—" if _vuoto(x) else f"{numero(x, 2, segno)} €"


def pct(x, segno=False, decimali=0) -> str:
    return "—" if _vuoto(x) else f"{numero(x * 100, decimali, segno)}%"


# ── Prezzi ───────────────────────────────────────────────
@st.cache_data(ttl=3600, show_spinner="Leggo il prezzo...")
def _prezzi(ticker):
    return Yahoo(pausa=0.5).scarica(ticker, 1)


def prezzi(ticker):
    """Un anno di prezzi, o None se Yahoo non risponde (l'errore non resta in memoria)."""
    try:
        return _prezzi(ticker)
    except ErroreFonte:
        return None


# ── Il titolo scelto ─────────────────────────────────────
def scegli_titolo(etichetta, scelto=None, chiave=None):
    """Cerca per nome o sigla fra i titoli noti; accetta anche una sigla che l'app non conosce."""
    noti = in_classifica()
    opzioni = sorted({*noti, *seguiti.elenco(), *([scelto] if scelto else [])}, key=lambda t: nome(t).lower())
    risposta = st.selectbox(
        etichetta, opzioni, index=opzioni.index(scelto) if scelto else None, key=chiave,
        format_func=lambda t: f"{nome(t)} ({t})" if nome(t) != t else t,
        placeholder="Scrivi il nome o la sigla", accept_new_options=True)
    return pulisci_ticker(risposta) if risposta else None


def apri(ticker, profilo=None):
    """Apre la scheda di un titolo."""
    st.session_state["titolo"], st.session_state["sezione"] = ticker, "In breve"
    if profilo:
        st.session_state["profilo"] = profilo
    st.switch_page("pagine/titolo.py")


def scelta(etichetta, opzioni, chiave, formato=str, nascosta=True):
    """Una riga di scelte che si ricorda cambiando pagina (le chiavi dei widget invece si perdono)."""
    opzioni = list(opzioni)
    attuale = st.session_state.get(chiave)
    risposta = st.segmented_control(
        etichetta, opzioni, default=attuale if attuale in opzioni else opzioni[0], format_func=formato,
        key=f"_{chiave}", label_visibility="collapsed" if nascosta else "visible")
    # Toccando di nuovo la voce attiva Streamlit la spegne: resta valida quella di prima.
    risposta = risposta or (attuale if attuale in opzioni else opzioni[0])
    st.session_state[chiave] = risposta
    return risposta


def fatto(testo, icona="✅"):
    """Conferma che resta visibile anche dopo il ricaricamento della pagina."""
    st.toast(testo, icon=icona)


def segui(tickers):
    """Aggiunge ai Seguiti e lo dice."""
    nuovi = seguiti.aggiungi(tickers)
    if not nuovi:
        fatto("Li segui già.", "ℹ️")
    elif st.session_state["seguiti_stato"] == "errore":
        fatto("Aggiunti, ma Google non risponde: non sono ancora salvati.", "⚠️")
    else:
        fatto(f"Aggiunto ai Seguiti: {nome(nuovi[0])}" if len(nuovi) == 1 else f"Aggiunti ai Seguiti: {len(nuovi)}")
