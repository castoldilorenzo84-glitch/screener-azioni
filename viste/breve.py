"""
breve.py — Un titolo in breve: perché è in classifica, i rischi e dove uscire.
I punteggi vengono dai file del motore; il prezzo da Yahoo.
"""

from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from motore.punteggi import PUNTEGGI, STOP, fascia
from utils.config import valuta
from viste.comuni import PROFILI, chiedi_prezzo, in_classifica, leggi, pct, prezzi, scelta, soldi

A_FAVORE, CONTRO = 0.65, 0.35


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


def mostra(ticker):
    schede, prova = leggi("schede.json"), leggi("punteggi.json")
    if schede and prova and ticker in in_classifica() and ticker in schede["titoli"]:
        motivi_e_rischi(ticker, schede, prova)
    else:
        st.info("Questo titolo non è nella classifica serale, quindi mancano punteggio, motivi e rischi. "
                "Uscita, valore, grafico e dividendi funzionano lo stesso.")
    st.link_button("Conti e notizie su Yahoo Finance", f"https://finance.yahoo.com/quote/{ticker}", width="stretch")
    uscita(ticker)


def motivi_e_rischi(ticker, schede, prova):
    titoli = in_classifica()
    t, scheda = titoli[ticker], schede["titoli"][ticker]
    area = t["area"]
    quanti = sum(x["area"] == area for x in titoli.values())
    st.session_state.setdefault("profilo", min(PUNTEGGI, key=lambda p: t[f"posto_{p}"]))
    profilo = scelta("Classifica", PROFILI, "profilo", PROFILI.get)
    st.markdown(f"È al posto **{t[f'posto_{profilo}']} su {quanti}** in {area}, fra i titoli «{PROFILI[profilo][2:]}».")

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
        f"- Oscilla più del **{pct(rango)}** dei titoli in {area}." if rango >= 0.5
        else f"- È fra i più tranquilli: oscilla meno del **{pct(1 - rango)}** dei titoli in {area}.",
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

    if next(r for r in prova["risultati"] if (r["punteggio"], r["area"], r["orizzonte"]) == (profilo, area, "3m")
            )["giudizio"] != "tiene":
        st.caption("Nella prova storica questa classifica non ha battuto il mercato: "
                   "la scheda serve a studiare il titolo, non è un segnale di acquisto.")


def uscita(ticker):
    """Il livello sotto cui vendere: STOP sotto la chiusura più alta dopo l'acquisto."""
    storia = prezzi(ticker)
    if storia is None:
        return
    st.subheader(f"Dove uscire: -{STOP:.0%} dal massimo")
    chiusure, ultimo = storia["close"], storia["close"].iloc[-1]
    if st.toggle("L'ho già comprato", key=f"comprato_{ticker}"):
        giorno = st.date_input("Quando", value=date.today(), format="DD/MM/YYYY", max_value=date.today(),
                               min_value=date.today() - timedelta(days=360), key=f"quando_{ticker}")
        pagato = chiedi_prezzo(f"Prezzo pagato ({valuta(ticker).strip()})", f"pagato_{ticker}", ultimo)
        if pagato is None:
            st.caption("Scrivi il prezzo pagato per vedere il tuo livello di uscita.")
            return
        massimo = max([pagato, *chiusure[chiusure.index >= pd.Timestamp(giorno)]])
    else:
        massimo = ultimo
    livello = massimo * (1 - STOP)
    st.metric("Vendi se chiude sotto", soldi(livello, ticker))
    if ultimo < livello:
        st.error("L'ultima chiusura è già sotto il livello di uscita.")
    st.caption("Se il titolo sale, il livello sale con lui; se scende, resta fermo. Il prezzo può aprire molto più "
               f"in basso, quindi la perdita può superare il {STOP:.0%}.")

    grafico = go.Figure(go.Scatter(x=chiusure.index, y=chiusure, line={"width": 2}, name="Prezzo"))
    grafico.add_hline(y=livello, line_dash="dash", line_color="#d62728", annotation_text="Uscita",
                      annotation_position="bottom left")
    grafico.update_layout(height=260, margin={"l": 0, "r": 0, "t": 10, "b": 0}, showlegend=False, dragmode=False,
                          xaxis={"tickformat": "%m/%y"})
    st.plotly_chart(grafico, width="stretch", config={"displayModeBar": False, "scrollZoom": False})
