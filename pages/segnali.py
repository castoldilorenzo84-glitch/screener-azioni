"""
segnali.py — Segnali tecnici delle ultime sedute, con quanto hanno funzionato in passato.
Legge i file scritti dal motore in dati/; non scarica nulla.
"""

import json
from pathlib import Path

import pandas as pd
import streamlit as st

DATI = Path(__file__).resolve().parent.parent / "dati"
ORIZZONTI = {"1m": "1 mese", "2m": "2 mesi", "3m": "3 mesi"}


def leggi(nome):
    f = DATI / nome
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


st.title("📡 Segnali tecnici")
prova, sera = leggi("backtest.json"), leggi("segnali.json")
if prova is None:
    st.info("Il backtest non è ancora stato eseguito.")
    st.stop()

orizzonte = st.radio("Orizzonte", list(ORIZZONTI), format_func=ORIZZONTI.get, horizontal=True)
storia = {(r["segnale"], r["area"]): r for r in prova["risultati"] if r["orizzonte"] == orizzonte}

st.subheader("Ultime sedute")
if sera is None:
    st.info("Lo scarico serale non è ancora stato eseguito.")
else:
    st.caption(f"Aggiornato: {sera['aggiornato']} (UTC)")
    tutti = st.toggle("Mostra anche i segnali che il backtest non ha confermato")
    righe = []
    for s in sera["segnali"]:
        r = storia[(s["segnale"], s["area"])]
        if tutti or r["giudizio"] == "tiene":
            righe.append({
                "Data": s["data"], "Titolo": s["nome"] or s["ticker"], "Ticker": s["ticker"],
                "Segnale": ("▲ " if s["direzione"] > 0 else "▼ ") + s["descrizione"],
                "Saliva dopo": r["controllo"].get("prob_sale"),
                "Media del mercato": prova["prob_sale_media"][s["area"]][orizzonte],
                "Backtest": r["giudizio"],
            })
    if righe:
        st.dataframe(
            pd.DataFrame(righe).style.format(
                {"Saliva dopo": "{:.0%}", "Media del mercato": "{:.0%}"}, na_rep="n.d."),
            hide_index=True, width="stretch")
    else:
        st.write("Nessun segnale confermato dal backtest nelle ultime cinque sedute.")

st.subheader("Quanto hanno funzionato")
st.caption(
    f"Storia dal {prova['dal']} al {prova['al']}, controllo dal {prova['controllo_dal']}. "
    f"Vantaggio medio sul mercato, tolto lo {prova['costo']:.1%} di costi. "
    "Il passato non garantisce il futuro.")
tab = pd.DataFrame([{
    "Segnale": r["nome"], "Area": r["area"], "Backtest": r["giudizio"],
    "Vantaggio (scelta)": r["sviluppo"].get("vantaggio"),
    "Vantaggio (controllo)": r["controllo"].get("vantaggio"),
    "Casi": r["sviluppo"]["eventi"] + r["controllo"]["eventi"],
} for r in storia.values()])
ordine = {"tiene": 0, "debole": 1, "scartato": 2, "pochi dati": 3}
tab = tab.sort_values("Backtest", key=lambda c: c.map(ordine), kind="stable")
st.dataframe(
    tab.style.format({"Vantaggio (scelta)": "{:+.1%}", "Vantaggio (controllo)": "{:+.1%}"}, na_rep="n.d."),
    hide_index=True, width="stretch")
