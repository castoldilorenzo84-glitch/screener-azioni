"""
scheda.py — Un titolo in breve: perché è in classifica, i rischi e dove uscire.
I punteggi vengono dai file del motore; il prezzo si legge da Yahoo quando si apre la scheda.
"""

import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from motore.prezzi import ErroreFonte, Yahoo
from motore.punteggi import FASCE, PUNTEGGI, STOP, fascia
from utils.config import valuta

DATI = Path(__file__).resolve().parent.parent / "dati"
PROFILI = {"spinta": "🚀 Spinta", "valore": "💎 Valore nascosto"}
A_FAVORE, CONTRO = 0.65, 0.35


def leggi(nome):
    f = DATI / nome
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def pct(x, segno=False, decimali=0):
    return f"{x:{'+' if segno else ''}.{decimali}%}".replace(".", ",")


def descrivi(voce, x):
    """Un ingrediente del punteggio in parole semplici."""
    return {
        "mom_12m": f"Da un anno fa a un mese fa: {pct(x, True)}",
        "mom_6m": f"Da sei mesi fa a un mese fa: {pct(x, True)}",
        "vicino_massimo": "È al massimo dell'ultimo anno" if x > 0.995
                          else f"È il {pct(1 - x)} sotto il massimo dell'ultimo anno",
        "volumi": f"Scambi dell'ultimo mese: {pct(x - 1, True)} rispetto alla media di sei mesi",
        "flusso": "Negli ultimi tre mesi ha chiuso le giornate più vicino ai "
                  + ("massimi che ai minimi" if x > 0 else "minimi che ai massimi"),
        "da_massimo_2a": "È al massimo degli ultimi due anni" if x > 0.995
                         else f"È il {pct(1 - x)} sotto il massimo degli ultimi due anni",
        "movimento_6m": f"In sei mesi il prezzo si è spostato del {pct(x)}",
        "oscillazione": f"Oscilla di solito del {pct(x, decimali=1)} al giorno",
        "compressione": f"Nell'ultimo mese oscilla il {pct(abs(x - 1))} in {'meno' if x < 1 else 'più'} del suo solito",
    }[voce]


@st.cache_data(ttl=3600, show_spinner="Leggo il prezzo...")
def prezzi(ticker):
    return Yahoo(pausa=0.5).scarica(ticker, 1)


st.title("🔎 Scheda titolo")
classifica, schede, prova = leggi("classifica.json"), leggi("schede.json"), leggi("punteggi.json")
if not classifica or not schede or not prova:
    st.info("Le schede arrivano con il prossimo aggiornamento serale.")
    st.stop()

titoli = {t["ticker"]: t for t in classifica["titoli"] if t["ticker"] in schede["titoli"]}
elenco = sorted(titoli, key=lambda t: (titoli[t]["nome"] or t).lower())
# Il titolo scelto in classifica resta selezionato anche se poi si cambia pagina.
scelto = st.session_state.get("scheda_ticker")
ticker = st.selectbox(
    "Titolo", elenco, index=elenco.index(scelto) if scelto in titoli else None,
    format_func=lambda t: f"{titoli[t]['nome']} ({t})" if titoli[t]["nome"] else t,
    placeholder="Scrivi il nome o il ticker")
if ticker is None:
    st.info("Scegli un titolo qui sopra, o toccane uno nella pagina Classifica.")
    st.stop()
st.session_state["scheda_ticker"] = ticker

t, scheda = titoli[ticker], schede["titoli"][ticker]
area = t["area"]
quanti = sum(x["area"] == area for x in titoli.values())
profilo_scelto = st.session_state.get("scheda_profilo") or min(PUNTEGGI, key=lambda p: t[f"posto_{p}"])
profilo = st.radio("Profilo", list(PROFILI), index=list(PROFILI).index(profilo_scelto),
                   format_func=PROFILI.get, horizontal=True)
st.session_state["scheda_profilo"] = profilo
st.markdown(f"**{t['nome'] or ticker}** è al posto **{t[f'posto_{profilo}']} su {quanti}** in {area}.")

# ── Perché è lì ──────────────────────────────────────────
favore, contro = [], []
valori = dict(zip(schede["ingredienti"], scheda["ingredienti"]))
for voce, verso in PUNTEGGI[profilo].items():
    valore, rango = valori[voce]
    bonta = rango if verso > 0 else 1 - rango
    riga = f"- {descrivi(voce, valore)}. *Meglio del {pct(min(bonta, 0.99))} dei titoli.*"
    if bonta >= A_FAVORE:
        favore.append((bonta, riga))
    elif bonta <= CONTRO:
        contro.append((bonta, riga))
st.subheader("Perché è a questo posto")
if favore:
    st.markdown("**A favore**\n" + "\n".join(r for _, r in sorted(favore, reverse=True)))
if contro:
    st.markdown("**Contro**\n" + "\n".join(r for _, r in sorted(contro)))
if not favore and not contro:
    st.markdown("Su ogni voce è vicino alla media dei titoli della sua area.")

# ── Rischi ───────────────────────────────────────────────
st.subheader("Rischi")
rischi = dict(zip(schede["rischi"], scheda["rischi"]))
oscillazione, rango = valori["oscillazione"]
frequenze = prova["probabilita"][f"{area}|{profilo}"][str(int(fascia(pd.Series([t[profilo]])).iloc[0]))]
righe = [
    f"- Nell'ultimo anno è arrivato a perdere il **{pct(-rischi['calo_1a'])}** da un massimo.",
    f"- Il giorno peggiore dell'ultimo anno: **{pct(rischi['giorno_peggiore'], decimali=1)}**.",
    f"- Oscilla più del **{pct(rango)}** dei titoli in {area}.",
    f"- In passato i titoli con un punteggio simile hanno perso almeno il 20% in 3 mesi "
    f"nel **{pct(frequenze['crollo_3m'])}** dei casi (media {pct(prova['medie'][area]['crollo_3m'])}).",
]
if t["sotto_media200"]:
    righe.append("- È sotto la sua media a 200 giorni: la tendenza lunga è debole.")
moneta = valuta(ticker).strip()
if moneta != "€":
    righe.append(f"- È quotato in {({'$': 'dollari', 'p': 'pence inglesi', 'CHF': 'franchi svizzeri'})[moneta]}: "
                 "conta anche il cambio con l'euro.")
st.markdown("\n".join(righe))
st.warning("La scheda non guarda bilanci e notizie. Prima di decidere controlla la data dei prossimi conti: "
           "quel giorno il prezzo può saltare.")
st.link_button("Conti e notizie su Yahoo Finance", f"https://finance.yahoo.com/quote/{ticker}", width="stretch")

# ── Uscita ───────────────────────────────────────────────
st.subheader(f"Uscita a -{STOP:.0%}")


def prezzo(x):
    testo = f"{x:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    return f"{testo} {moneta}"


try:
    storia = prezzi(ticker)
except ErroreFonte:
    st.info("Yahoo ora non risponde: riprova fra qualche minuto per vedere prezzo e livello di uscita.")
    st.stop()
chiusure, ultimo = storia["close"], storia["close"].iloc[-1]

if st.toggle("L'ho già comprato"):
    giorno = st.date_input("Quando", value=date.today(), format="DD/MM/YYYY", max_value=date.today(),
                           min_value=date.today() - timedelta(days=360))
    pagato = st.number_input(f"Prezzo pagato ({moneta})", min_value=0.01, value=float(round(ultimo, 2)))
    massimo = max([pagato, *chiusure[chiusure.index >= pd.Timestamp(giorno)]])
else:
    massimo = ultimo
uscita = massimo * (1 - STOP)

a, b = st.columns(2)
a.metric(f"Chiusura del {storia.index[-1]:%d/%m}", prezzo(ultimo))
b.metric("Esci sotto", prezzo(uscita))
if ultimo < uscita:
    st.error("L'ultima chiusura è già sotto il livello di uscita.")
st.caption(
    f"È il {STOP:.0%} sotto la chiusura più alta dopo l'acquisto: se il titolo sale, il livello sale con lui; se scende, "
    "resta fermo. Il prezzo può aprire molto più in basso, quindi la perdita può superare il 15%.")

grafico = go.Figure(go.Scatter(x=chiusure.index, y=chiusure, line={"width": 2}, name="Prezzo"))
grafico.add_hline(y=uscita, line_dash="dash", line_color="#d62728", annotation_text="Uscita",
                  annotation_position="bottom left")
grafico.update_layout(height=260, margin={"l": 0, "r": 0, "t": 10, "b": 0}, showlegend=False, dragmode=False)
st.plotly_chart(grafico, width="stretch", config={"displayModeBar": False, "scrollZoom": False})

if next(r for r in prova["risultati"] if (r["punteggio"], r["area"], r["orizzonte"]) == (profilo, area, "3m")
        )["giudizio"] != "tiene":
    st.caption("Nella prova storica questa classifica non ha battuto il mercato: "
               "la scheda serve a studiare il titolo, non è un segnale di acquisto.")
