"""
ML Insights — Ciclo di Mercato e Pesi Dinamici
"""

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from utils.ciclo_mercato import rileva_regime_mercato, get_mercati_disponibili
from utils.ml_weights import get_pesi_dinamici, confronta_pesi
from utils.cache_locale import stato_cache, svuota_cache, cache_disponibile


st.title("Clima di mercato")
st.caption("Dice se il mercato sale, è fermo o è sotto pressione, con regole fisse su andamento, paura e tassi.")

NOMI = {"Bull": "In salita", "Laterale": "Fermo", "Bear": "In discesa", "Stress": "Sotto pressione"}

PAROLE = {"Benchmark": "Mercato", " vs MA200": " e media a 200 giorni", " vs MA50": " e media a 50 giorni",
          "MA200": "la media a 200 giorni", "MA50": "la media a 50 giorni", "Trend 3M": "Ultimi 3 mesi",
          "VIX": "Paura (VIX)", "Treasury 10Y": "Tassi USA a 10 anni", "pressione su equity": "pesa sulle azioni"}


def in_italiano(testo):
    for inglese, italiano in PAROLE.items():
        testo = testo.replace(inglese, italiano)
    return testo


# ── Selettore mercato ─────────────────────────────────────────
col_m, col_b = st.columns([3, 1])
with col_m:
    mercato_sel = st.selectbox(
        "Mercato",
        options=get_mercati_disponibili(),
        index=get_mercati_disponibili().index(st.session_state.get("clima_mercato", get_mercati_disponibili()[0])),
    )
    st.session_state["clima_mercato"] = mercato_sel
with col_b:
    st.write("")
    if st.button("Aggiorna", width="stretch"):
        rileva_regime_mercato.clear()
        st.rerun()

# ── Rilevamento regime ────────────────────────────────────────
with st.spinner(f"Analisi {mercato_sel}..."):
    regime = rileva_regime_mercato(mercato_sel)

if "Info" in regime.segnali:
    st.error("Yahoo non risponde: non posso dire com'è il mercato. Premi Aggiorna fra qualche minuto.")
    st.stop()

# ── Card regime ───────────────────────────────────────────────
st.markdown(f"""
<div style="background:{regime.colore}22; border-left:6px solid {regime.colore};
            border-radius:8px; padding:16px 20px; margin-bottom:16px;">
    <div style="font-size:2rem; font-weight:700; color:{regime.colore};">
        {regime.emoji} {NOMI.get(regime.nome, regime.nome)}
    </div>
    <div style="font-size:1rem;  margin-top:4px;">
        {regime.descrizione}
    </div>
    <div style="font-size:0.85rem; opacity:.7; margin-top:4px;">
        {mercato_sel}
    </div>
</div>
""", unsafe_allow_html=True)

# ── Segnali individuali ───────────────────────────────────────
st.subheader("Da cosa si capisce")
if regime.segnali:
    cols = st.columns(2)
    for i, (nome, desc) in enumerate(regime.segnali.items()):
        with cols[i % 2]:
            st.markdown(in_italiano(f"**{nome}:** {desc}"))
else:
    st.info("Nessun segnale disponibile.")

# ── Nota sui mercati europei ──────────────────────────────────
if "USA" not in mercato_sel:
    st.caption("Per l'Europa uso fondi quotati a New York che seguono quei mercati, e i tassi americani: "
               "è un'indicazione, non una misura precisa.")

# ── Pesi dinamici ─────────────────────────────────────────────
st.subheader("Pesi del punteggio nel Confronto")
st.caption("Nel Confronto dei Seguiti ogni voce ha un peso. Qui puoi adattarli al clima di oggi: quando il mercato "
           "sale conta di più la spinta, quando è sotto pressione contano di più calma e dividendi.")

pesi = get_pesi_dinamici(regime)
confronto = confronta_pesi(pesi)

if st.toggle("Usa questi pesi nel Confronto", value="pesi_dinamici" in st.session_state):
    if st.session_state.get("pesi_dinamici") != pesi:
        st.session_state["pesi_dinamici"], st.session_state["watchlist_data"] = pesi, None
elif st.session_state.pop("pesi_dinamici", None):
    st.session_state["watchlist_data"] = None   # calcolato con i pesi vecchi
st.session_state["regime_attuale"] = regime

df_conf = pd.DataFrame(confronto)
fig = go.Figure()
fig.add_trace(go.Bar(
    x=df_conf["Fattore"],
    y=[float(v.rstrip("%")) for v in df_conf["Default"]],
    name="Di base", marker_color="#AAAAAA", opacity=0.7,
))
fig.add_trace(go.Bar(
    x=df_conf["Fattore"],
    y=[float(v.rstrip("%")) for v in df_conf["Dinamico"]],
    name="Adattati", marker_color=regime.colore,
))
fig.update_layout(
    barmode="group", height=320,
    margin=dict(l=10, r=10, t=30, b=80),
    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="#f9f9f9",
    legend=dict(orientation="h", y=1.15),
    xaxis=dict(tickangle=-40),
    yaxis=dict(title="%", tickformat=".0f"),
)
st.plotly_chart(fig, width="stretch")

st.dataframe(
    df_conf[["Fattore", "Default", "Dinamico", "Variazione"]].set_axis(["Voce", "Di base", "Adattato", "Differenza"], axis=1),
    width="stretch", hide_index=True,
)


# ── Grafico benchmark storico ─────────────────────────────────
st.subheader("Il mercato negli ultimi 2 anni")

import yfinance as yf
from utils.ciclo_mercato import CONFIG_MERCATI

cfg = CONFIG_MERCATI.get(mercato_sel, CONFIG_MERCATI["🇺🇸 USA (S&P 500)"])
bench_ticker = cfg["benchmark"]

with st.spinner(f"Caricamento {bench_ticker}..."):
    try:
        spy = yf.download(bench_ticker, period="2y", interval="1d",
                          auto_adjust=True, progress=False)
        if not spy.empty:
            close = spy["Close"]
            if isinstance(close, pd.DataFrame):   # yfinance: una colonna per ticker
                close = close.iloc[:, 0]
            close = close.dropna()
            ma50  = close.rolling(50).mean()
            ma200 = close.rolling(200).mean()

            fig2 = go.Figure()
            fig2.add_trace(go.Scatter(
                x=close.index, y=close,
                name=bench_ticker, line=dict(color="#1a5276", width=2),
            ))
            fig2.add_trace(go.Scatter(
                x=ma50.index, y=ma50, name="Media 50 giorni",
                line=dict(color="#f39c12", width=1.5, dash="dot"),
            ))
            fig2.add_trace(go.Scatter(
                x=ma200.index, y=ma200, name="Media 200 giorni",
                line=dict(color="#8e44ad", width=2, dash="dash"),
            ))
            fig2.update_xaxes(tickformat="%m/%y")
            fig2.update_layout(
                height=320,
                margin=dict(l=10, r=10, t=40, b=10),
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="#f9f9f9",
                legend=dict(orientation="h"),
            )
            st.plotly_chart(fig2, width="stretch")
    except Exception:
        st.info("Yahoo non risponde: grafico non disponibile.")

# ── Cache locale ──────────────────────────────────────────────

with st.expander("Memoria dei bilanci"):
    if not cache_disponibile():
        st.warning("Serve Google Sheets, che non è ancora collegato.")
    else:
        stato = stato_cache()
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Titoli in memoria", stato.get("totale", 0))
        c2.metric("Dati freschi (<8h)", stato.get("freschi", 0))
        c3.metric("Scaduti", stato.get("scaduti", 0))
        c4.metric("Ultimo aggiornamento", stato.get("ultimo_aggiornamento", "—"))
        st.caption("I bilanci scaricati si tengono su Google Sheets per 8 ore.")
        if st.button("Svuota la memoria"):
            ok = svuota_cache()
            if ok:
                st.success("Memoria svuotata.")
            else:
                st.error("Google non risponde: riprova.")
