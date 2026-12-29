"""
Screener Azioni USA & Europa — Medio Periodo
Applicazione Streamlit per ricerca di opportunità di investimento.
"""

import sys
from pathlib import Path

import streamlit as st

st.set_page_config(
    page_title="Screener Azioni",
    page_icon="📊",
    layout="centered",
    initial_sidebar_state="collapsed",
    menu_items={
        "Get Help": None,
        "Report a bug": None,
        "About": "Screener Azioni USA & Europa — Titoli da studiare, 1-3 mesi",
    },
)


# ── Codice aggiornato dopo una pubblicazione ─────────────
@st.cache_resource
def _codice_caricato() -> dict:
    return {}


def _ricarica_se_cambiato() -> None:
    """
    Dopo una pubblicazione Streamlit rilegge le pagine ma può tenere in memoria i vecchi moduli
    di utils/, motore/ e viste/, e gli import falliscono. Se i file sono cambiati, li fa rileggere.
    """
    radice = Path(__file__).resolve().parent
    file = sorted(f for c in ("utils", "motore", "viste") for f in (radice / c).glob("*.py"))
    impronta = [(f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in file]
    caricato = _codice_caricato()
    if caricato.get("impronta") != impronta:
        for nome in list(sys.modules):
            if nome.split(".")[0] in ("utils", "motore", "viste"):
                sys.modules.pop(nome, None)
        caricato["impronta"] = impronta


_ricarica_se_cambiato()

from utils import seguiti  # noqa: E402  (dopo la rilettura dei moduli)

# ── Stile ────────────────────────────────────────────────
# La barra copre il testo che scorre sotto, quindi serve lo sfondo pieno del tema in uso.
sfondo = "#171614" if st.context.theme.type == "dark" else "#ffffff"
st.markdown("<style>.st-key-barra { background: %s; }</style>" % sfondo, unsafe_allow_html=True)
st.markdown("""
<style>
[data-testid="stMainBlockContainer"] { padding-top: 3.5rem; padding-bottom: 4rem; }
[data-testid="stHeading"] h1 { font-size: 1.7rem; padding: .2rem 0 .4rem; }
[data-testid="stHeading"] h2 { font-size: 1.35rem; }
[data-testid="stHeading"] h3 { font-size: 1.15rem; padding: .4rem 0; }
[data-testid="stMetricValue"] { font-size: 1.35rem; }
footer { visibility: hidden; }

/* Barra delle pagine: sempre in vista, cinque voci uguali */
[data-testid="stLayoutWrapper"]:has(> .st-key-barra) { position: sticky; top: 3.7rem; z-index: 100; }
.st-key-barra { border-bottom: 1px solid rgba(128,128,128,.3); padding: .3rem 0; }
.st-key-barra [data-testid="stHorizontalBlock"], .st-key-barra { flex-wrap: nowrap; gap: .15rem; }
.st-key-barra [data-testid="stElementContainer"], .st-key-barra [data-testid="stPageLink"] { flex: 1 1 0; min-width: 0; width: 100%; }
.st-key-barra a { flex-direction: column; justify-content: center; gap: 0; padding: .3rem 0; min-height: 48px; }
.st-key-barra a p { font-size: .72rem; white-space: nowrap; }

/* Elenchi di titoli: righe larghe, facili da toccare */
[class*="st-key-righe"] { gap: .4rem; }
[class*="st-key-righe"] button { justify-content: flex-start; min-height: 48px; text-align: left; }
[class*="st-key-righe"] button > div { justify-content: flex-start; width: 100%; }

/* Sul telefono i numeri stanno a coppie invece che uno sotto l'altro */
@media (max-width: 640px) {
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [data-testid="stMetric"]) > [data-testid="stColumn"] {
        min-width: calc(50% - .5rem); flex: 1 1 calc(50% - .5rem); }
}
</style>
""", unsafe_allow_html=True)

# ── Stato della sessione ────────────────────────────────
st.session_state.setdefault("universe_data", None)
st.session_state.setdefault("preferiti_df", None)

# ── Pagine ───────────────────────────────────────────────
PRINCIPALI = [
    st.Page("pagine/trova.py", title="Trova", icon=":material/search:", default=True),
    st.Page("pagine/titolo.py", title="Titolo", icon=":material/show_chart:"),
    st.Page("pagine/seguiti.py", title="Seguiti", icon=":material/star:"),
    st.Page("pagine/portafoglio.py", title="Simulatore", icon=":material/account_balance_wallet:"),
    st.Page("pagine/altro.py", title="Altro", icon=":material/menu:"),
]
SECONDARIE = [
    st.Page("pagine/indice.py", title="Cerca per indice"),
    st.Page("pagine/sottovalutati.py", title="Titoli sottovalutati"),
    st.Page("pagine/prova.py", title="Prova automatica"),
    st.Page("pagine/segnali.py", title="Segnali tecnici"),
    st.Page("pagine/clima.py", title="Clima di mercato"),
    st.Page("pagine/notifiche.py", title="Messaggi Telegram"),
]


def _rimanda(nuova: str):
    """Pagina vuota per un vecchio indirizzo salvato sul telefono: porta a quella nuova."""
    def vai():
        st.switch_page(nuova)
    return vai


VECCHI = {"classifica": "trova", "scheda": "titolo", "price_targets": "titolo", "storico": "titolo",
          "dividendi": "titolo", "watchlist": "seguiti", "dashboard": "seguiti", "preferiti": "seguiti",
          "paper_trading": "portafoglio", "diamond_hunter": "sottovalutati", "registro": "prova", "ml_insights": "clima"}
rimandi = [st.Page(_rimanda(f"pagine/{nuova}.py"), title=nuova, url_path=vecchia) for vecchia, nuova in VECCHI.items()]

pg = st.navigation(PRINCIPALI + SECONDARIE + rimandi, position="hidden")
seguiti.carica()

with st.container(horizontal=True, key="barra"):
    for pagina in PRINCIPALI:
        st.page_link(pagina)
pg.run()
