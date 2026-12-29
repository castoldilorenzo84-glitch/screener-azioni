"""
prova.py — La prova dal vivo della classifica, con acquisti finti.
Legge dati/registro.json, scritto ogni sera dal motore; non scarica nulla.
"""

import json
from pathlib import Path

import pandas as pd
import streamlit as st

FILE = Path(__file__).resolve().parent.parent / "dati" / "registro.json"
PROFILI = {"spinta": "🚀 Spinta", "valore": "💎 Valore nascosto"}
MOTIVI = {"stop": "-15% dal massimo", "tempo": "3 mesi", "senza prezzi": "senza prezzi"}
MINIMO_CHIUSE = 30

st.title("Prova automatica")
if not FILE.exists():
    st.info("La prova parte con il prossimo aggiornamento serale.")
    st.stop()
registro = json.loads(FILE.read_text(encoding="utf-8"))

st.caption("L'app compra per finta i primi in classifica, per vedere se funziona su mesi nuovi. Non sono i tuoi acquisti. Ogni sera entra al massimo "
           "un titolo per portafoglio. Esce dopo 3 mesi, o prima se scende del 15% dal massimo.")
profilo = st.radio("Profilo", list(PROFILI), format_func=PROFILI.get, horizontal=True)
area = st.radio("Mercato", ["USA", "Europa"], horizontal=True)

conto = next((r for r in registro["riepilogo"] if (r["area"], r["profilo"]) == (area, profilo)), None)
if conto and conto["tutte"]:
    a, b = st.columns(2)
    a.metric("Rendimento medio", f"{conto['tutte']['rendimento']:+.1%}")
    b.metric("Contro il mercato", f"{conto['tutte']['vantaggio']:+.1%}",
             help="Differenza media rispetto ai titoli della stessa area negli stessi giorni, tolti i costi")
    if conto["chiuse"] < MINIMO_CHIUSE:
        st.info(f"Posizioni chiuse: {conto['chiuse']}. Prima di {MINIMO_CHIUSE} il risultato dice poco.")

posizioni = pd.DataFrame(registro["posizioni"]).reindex(
    columns=["ticker", "nome", "area", "profilo", "scelto", "fase", "ingresso", "al", "motivo", "rendimento", "mercato"])
posizioni = posizioni[(posizioni["area"] == area) & (posizioni["profilo"] == profilo)]


def mostra(righe, ultima, valori):
    st.dataframe(pd.DataFrame({
        "Titolo": righe["nome"].where(righe["nome"] != "", righe["ticker"]),
        "Rendimento": righe["rendimento"].astype(float) * 100,
        "Mercato": righe["mercato"].astype(float) * 100,
        ultima: valori,
        "Sigla": righe["ticker"],
    }), hide_index=True, width="stretch", column_config={
        "Titolo": st.column_config.TextColumn(width="small"),
        "Rendimento": st.column_config.NumberColumn(format="%+.1f%%", width="small", help="Prima dei costi"),
        "Mercato": st.column_config.NumberColumn(format="%+.1f%%", width="small"),
        ultima: st.column_config.TextColumn(width="small"),
    })


aperte = posizioni[posizioni["fase"] != "chiusa"].sort_values("scelto", ascending=False)
st.subheader(f"In portafoglio ({len(aperte)} su 20)")
if aperte.empty:
    st.info("Nessun titolo in portafoglio.")
else:
    dal = pd.to_datetime(aperte["ingresso"]).dt.strftime("dal %d/%m")
    mostra(aperte, "Stato", aperte["fase"].where(aperte["fase"] != "aperta", dal))

chiuse = posizioni[posizioni["fase"] == "chiusa"].sort_values("al", ascending=False)
if not chiuse.empty:
    st.subheader(f"Usciti ({len(chiuse)})")
    mostra(chiuse, "Motivo", chiuse["motivo"].map(MOTIVI))
