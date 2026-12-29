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


def con_sigla(ticker: str) -> str:
    """
    Nome e sigla, per i menu di scelta. Streamlit riconosce la scelta dal testo mostrato: con il solo
    nome, GOOG e GOOGL (entrambi "Alphabet Inc.") si scambierebbero fra loro.
    """
    n = nome(ticker)
    return f"{n} ({ticker})" if n != ticker else ticker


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
def _prezzi(ticker, anni=1):
    return Yahoo(pausa=0.5).scarica(ticker, anni)


def prezzi(ticker, anni=1):
    """I prezzi delle sedute chiuse, o None se Yahoo non risponde (l'errore non resta in memoria)."""
    try:
        return _prezzi(ticker, anni)
    except ErroreFonte:
        return None


@st.cache_data(ttl=120, show_spinner="Leggo il prezzo...")
def _adesso(ticker):
    return Yahoo(pausa=0.5).adesso(ticker)


def adesso(ticker):
    """(ultimo prezzo, quando, borsa aperta), o None se Yahoo non risponde."""
    try:
        return _adesso(ticker)
    except ErroreFonte:
        return None


# ── Il titolo scelto ─────────────────────────────────────
def scegli_titolo(etichetta, scelto=None, chiave=None):
    """Cerca per nome o sigla fra i titoli noti; accetta anche una sigla che l'app non conosce."""
    noti = in_classifica()
    opzioni = sorted({*noti, *seguiti.elenco(), *([scelto] if scelto else [])}, key=lambda t: nome(t).lower())
    risposta = st.selectbox(
        etichetta, opzioni, index=opzioni.index(scelto) if scelto else None, key=chiave,
        format_func=con_sigla,
        placeholder="Scrivi il nome o la sigla", accept_new_options=True)
    if not risposta or risposta in opzioni:
        return risposta or None
    # Scritto a mano: "eni" vuol dire Eni S.p.A., se nessun titolo ha quella sigla.
    ticker = pulisci_ticker(risposta)
    per_nome = [t for t in opzioni if nome(t).lower().split()[0].strip(".,") == risposta.strip(" .").lower()]
    return ticker if ticker in opzioni or len(per_nome) != 1 else per_nome[0]


def chiedi_prezzo(etichetta, chiave, ultimo=None, se_vuoto=None):
    """
    Un prezzo scritto a mano, con la virgola o con il punto. Parte vuoto: in un campo già pieno,
    sul telefono, le cifre si aggiungono in coda e ne esce un prezzo sbagliato.
    """
    testo = st.text_input(etichetta, key=chiave, placeholder=f"Ultima chiusura: {numero(ultimo)}" if ultimo else "Es. 90,50")
    pulito = testo.strip(" $€p").replace(" ", "")
    if not pulito:
        return se_vuoto
    if "," in pulito:
        pulito = pulito.replace(".", "").replace(",", ".")
    try:
        prezzo = float(pulito)
    except ValueError:
        prezzo = 0
    if not 0 < prezzo < float("inf"):
        st.error("Scrivi solo il prezzo, per esempio 90,50.")
        return None
    return prezzo


def guida_google():
    st.link_button("Come collegare Google Sheets (gratis)",
                   "https://github.com/castoldilorenzo84-glitch/screener-azioni#4-google-sheets-per-i-preferiti")


def apri(ticker, profilo=None):
    """Apre la scheda di un titolo."""
    st.session_state["titolo"], st.session_state["sezione"] = ticker, "In breve"
    t = in_classifica().get(ticker)
    if profilo or t:   # senza indicazioni, il profilo in cui il titolo è messo meglio
        st.session_state["profilo"] = profilo or min(PROFILI, key=lambda p: t[f"posto_{p}"])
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
