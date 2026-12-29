"""
classifica.py — I titoli ordinati per punteggio, con le frequenze storiche.
Legge i file scritti ogni sera dal motore in dati/; non scarica nulla.
"""

import json
import math
from pathlib import Path

import pandas as pd
import streamlit as st

DATI = Path(__file__).resolve().parent.parent / "dati"
PROFILI = {"spinta": "🚀 Spinta", "valore": "💎 Valore nascosto"}
SPIEGAZIONE = {
    "spinta": "Titoli già in forza: salgono da mesi, sono vicini ai massimi e i volumi aumentano.",
    "valore": "Titoli scesi dai massimi e ora fermi, con poca oscillazione e volumi in acquisto. "
              "Per ora usa solo i prezzi, non i bilanci.",
}
ORIZZONTI = {"1m": "1 mese", "2m": "2 mesi", "3m": "3 mesi"}
FASCE, STOP = 5, 0.15


def leggi(nome):
    f = DATI / nome
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def pct(x):
    return f"{x:.0%}"


st.title("🥇 Classifica")
oggi, prova = leggi("classifica.json"), leggi("punteggi.json")
if oggi is None or prova is None:
    st.info("La classifica non è ancora stata calcolata.")
    st.stop()

profilo = st.radio("Profilo", list(PROFILI), format_func=PROFILI.get, horizontal=True)
area = st.radio("Mercato", ["USA", "Europa"], horizontal=True)
orizzonte = st.radio("Orizzonte", list(ORIZZONTI), index=2, format_func=ORIZZONTI.get, horizontal=True)
st.caption(SPIEGAZIONE[profilo])

esito = next(r for r in prova["risultati"]
             if (r["punteggio"], r["area"], r["orizzonte"]) == (profilo, area, orizzonte))
if esito["giudizio"] == "tiene":
    st.success("Nella prova storica i primi in classifica hanno battuto il mercato, anche nel periodo di controllo.")
else:
    st.warning("**Nella prova storica questa classifica non ha battuto il mercato.** "
               "Usala per trovare titoli da studiare, non come segnale di acquisto.")

titoli = pd.DataFrame(oggi["titoli"])
titoli = titoli[titoli["area"] == area]
frequenze, media = prova["probabilita"][f"{area}|{profilo}"], prova["medie"][area]


def storico(punteggio, voce):
    fascia = min(FASCE, max(1, math.ceil(punteggio / 100 * FASCE)))
    return frequenze[str(fascia)][voce]


def tabella(righe):
    return pd.DataFrame({
        "Titolo": righe["nome"].where(righe["nome"] != "", righe["ticker"]),
        "Ticker": righe["ticker"],
        "Punti": righe[profilo].round(),
        "Saliva": [storico(p, f"sale_{orizzonte}") * 100 for p in righe[profilo]],
        "Uscita": [" · ".join(m for m, vero in [
            ("sotto media 200", r["sotto_media200"]),
            (f"-{STOP:.0%} dal massimo", r["dal_massimo_3m"] <= -STOP),
        ] if vero) or "—" for _, r in righe.iterrows()],
    })


def mostra(righe, chiave):
    scelta = st.dataframe(tabella(righe), key=chiave, on_select="rerun", selection_mode="single-row",
                          hide_index=True, width="stretch", column_config={
        "Titolo": st.column_config.TextColumn(width="small"),
        "Ticker": st.column_config.TextColumn(width="small"),
        "Punti": st.column_config.NumberColumn(format="%d", width="small", help="100 = primo della sua area"),
        "Saliva": st.column_config.NumberColumn(
            format="%.0f%%", width="small",
            help=f"Quante volte i titoli con un punteggio simile sono saliti in {ORIZZONTI[orizzonte]}"),
        "Uscita": st.column_config.TextColumn(help="Condizioni che, se possiedi il titolo, suggeriscono di rivederlo"),
    })
    if scelta.selection.rows:
        st.session_state["scheda_ticker"] = righe["ticker"].iloc[scelta.selection.rows[0]]
        st.session_state["scheda_profilo"] = profilo
        st.switch_page("pages/scheda.py")


st.subheader(f"Primi {prova['scelti']}")
st.caption("Tocca la casella a sinistra di un titolo per aprire la sua scheda.")
mostra(titoli.sort_values(f"posto_{profilo}").head(prova["scelti"]), "primi")
st.caption(
    f"Prezzi fino al {titoli['seduta'].max()}. «Saliva» è una frequenza passata, non una previsione: "
    f"un titolo qualsiasi di quest'area saliva il {pct(media[f'sale_{orizzonte}'])} delle volte.")

st.subheader("Cerca un titolo")
cerca = st.text_input("Nome o ticker", placeholder="Es. ENI.MI o Apple").strip()
if cerca:
    trovati = titoli[titoli["ticker"].str.contains(cerca, case=False, regex=False)
                     | titoli["nome"].str.contains(cerca, case=False, regex=False)]
    if trovati.empty:
        st.info(f"Nessun titolo trovato in {area}.")
    else:
        mostra(trovati.sort_values(f"posto_{profilo}"), "trovati")

with st.expander("Come è andata in passato"):
    c = esito["controllo"]
    st.markdown(
        f"Comprando i primi {prova['scelti']} ogni mese e tenendoli {ORIZZONTI[orizzonte]}, "
        "la differenza media rispetto al mercato, tolti i costi, è stata:\n"
        f"- **{esito['sviluppo']['vantaggio']:+.1%}** fino al periodo di controllo\n"
        f"- **{c['vantaggio']:+.1%}** nel periodo di controllo, dal {prova['controllo_dal']}")
    alta = frequenze[str(FASCE)]
    st.markdown(
        "In 3 mesi, fra i titoli con i punteggi più alti:\n"
        f"- il {pct(alta['balzo_3m'])} è salito di almeno il 20% (media dell'area {pct(media['balzo_3m'])})\n"
        f"- il {pct(alta['crollo_3m'])} è sceso di almeno il 20% (media dell'area {pct(media['crollo_3m'])})")
    u = next(x for x in prova["uscite"] if (x["area"], x["punteggio"]) == (area, profilo))
    st.markdown(
        f"Vendendo quando il titolo scende del {STOP:.0%} dal massimo dopo l'acquisto:\n"
        f"- le perdite oltre il 20% passano dal {u['tieni']['perde_20']:.1%} al {u['stop']['perde_20']:.1%} dei casi\n"
        f"- il rendimento medio a 3 mesi passa da {u['tieni']['medio']:+.1%} a {u['stop']['medio']:+.1%}")
    st.caption("Mancano le aziende fallite o uscite dagli indici, quindi il passato appare un po' migliore del vero.")
