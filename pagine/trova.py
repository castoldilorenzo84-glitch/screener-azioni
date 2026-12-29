"""
trova.py — Pagina iniziale: cerca un titolo o scegli fra i primi della classifica.
Legge i file scritti ogni sera dal motore in dati/; non scarica nulla.
"""

import math

import pandas as pd
import streamlit as st

from motore.punteggi import FASCE, STOP
from viste.comuni import PROFILI, apri, leggi, pct, scegli_titolo, scelta

SPIEGAZIONE = {
    "spinta": "Titoli già in forza: salgono da mesi, sono vicini ai massimi e gli scambi aumentano.",
    "valore": "Titoli scesi dai massimi e ora fermi, con scambi in acquisto. Guarda solo i prezzi, non i bilanci.",
}
ORIZZONTI = {"3m": "3 mesi", "2m": "2 mesi", "1m": "1 mese"}

st.title("Trova un titolo")
if cercato := scegli_titolo("Cerca per nome o sigla", chiave="cerca_titolo"):
    apri(cercato)

oggi, prova = leggi("classifica.json"), leggi("punteggi.json")
if oggi is None or prova is None:
    st.info("La classifica non è ancora stata calcolata.")
    st.stop()

st.subheader("I primi in classifica")
profilo = scelta("Tipo di titolo", PROFILI, "profilo", PROFILI.get)
area = scelta("Mercato", ["USA", "Europa"], "area")
st.caption(SPIEGAZIONE[profilo])

esiti = {r["orizzonte"]: r for r in prova["risultati"] if (r["punteggio"], r["area"]) == (profilo, area)}
if esiti["3m"]["giudizio"] == "tiene":
    st.success("Nella prova sul passato i primi in classifica hanno battuto il mercato.")
else:
    st.warning("**Sul passato questa classifica non ha battuto il mercato.** "
               "Usala per scegliere cosa studiare, non per comprare.")

titoli = pd.DataFrame(oggi["titoli"])
titoli = titoli[titoli["area"] == area].sort_values(f"posto_{profilo}")
titoli["nome"] = titoli["nome"].where(titoli["nome"] != "", titoli["ticker"])


def avviso(r):
    return " · ".join(testo for testo, vero in [
        ("sotto la media a 200 giorni", r["sotto_media200"]),
        (f"-{STOP:.0%} dal massimo", r["dal_massimo_3m"] <= -STOP)] if vero)


quanti = prova["scelti"] if st.session_state.get("tutti_i_primi") else 10
with st.container(key="righe_classifica"):
    for posto, (_, r) in enumerate(titoli.head(quanti).iterrows(), 1):
        testo = f"{posto}. **{r['nome']}** · {r[profilo]:.0f} punti" + (" · ⚠️" if avviso(r) else "")
        if st.button(testo, key=f"apri_{r['ticker']}", width="stretch"):
            apri(r["ticker"], profilo)
st.toggle(f"Mostra i primi {prova['scelti']}", key="tutti_i_primi")
st.caption(f"Tocca un titolo per aprirlo. 100 punti = primo della sua area. ⚠️ = è sceso molto o la tendenza lunga "
           f"è debole. Prezzi fino al {pd.Timestamp(titoli['seduta'].max()):%d/%m/%Y}.")

frequenze, media = prova["probabilita"][f"{area}|{profilo}"], prova["medie"][area]


def storico(punteggio, voce):
    return frequenze[str(min(FASCE, max(1, math.ceil(punteggio / 100 * FASCE))))][voce]


with st.expander("Tabella completa e quanto salivano in passato"):
    orizzonte = scelta("Dopo quanto tempo", ORIZZONTI, "orizzonte", ORIZZONTI.get, nascosta=False)
    st.dataframe(pd.DataFrame({
        "Titolo": titoli["nome"],
        "Punti": titoli[profilo].round(),
        "Saliva": [storico(p, f"sale_{orizzonte}") * 100 for p in titoli[profilo]],
        "Attenzione": [avviso(r) or "—" for _, r in titoli.iterrows()],
        "Sigla": titoli["ticker"],
    }), hide_index=True, width="stretch", column_config={
        "Titolo": st.column_config.TextColumn(width="small"),
        "Punti": st.column_config.NumberColumn(format="%d", width="small"),
        "Saliva": st.column_config.NumberColumn(format="%.0f%%", width="small"),
    })
    st.caption(f"«Saliva» è quante volte i titoli con un punteggio simile sono saliti in {ORIZZONTI[orizzonte]}. "
               f"Un titolo qualsiasi di quest'area saliva il {pct(media[f'sale_{orizzonte}'])} delle volte.")

    st.markdown("**Come è andata in passato**")
    e = esiti[orizzonte]
    alta = frequenze[str(FASCE)]
    u = next(x for x in prova["uscite"] if (x["area"], x["punteggio"]) == (area, profilo))
    st.markdown(
        f"Comprando i primi {prova['scelti']} ogni mese e tenendoli {ORIZZONTI[orizzonte]}, la differenza media "
        "rispetto al mercato, tolti i costi, è stata:\n"
        f"- **{pct(e['sviluppo']['vantaggio'], True, 1)}** fino al periodo di controllo\n"
        f"- **{pct(e['controllo']['vantaggio'], True, 1)}** nel periodo di controllo, dal {prova['controllo_dal']}\n\n"
        "In 3 mesi, fra i titoli con i punteggi più alti:\n"
        f"- il {pct(alta['balzo_3m'])} è salito di almeno il 20% (media dell'area {pct(media['balzo_3m'])})\n"
        f"- il {pct(alta['crollo_3m'])} è sceso di almeno il 20% (media dell'area {pct(media['crollo_3m'])})\n\n"
        f"Vendendo quando il titolo scende del {STOP:.0%} dal massimo dopo l'acquisto:\n"
        f"- le perdite oltre il 20% passano dal {pct(u['tieni']['perde_20'], decimali=1)} "
        f"al {pct(u['stop']['perde_20'], decimali=1)} dei casi\n"
        f"- il rendimento medio a 3 mesi passa da {pct(u['tieni']['medio'], True, 1)} a {pct(u['stop']['medio'], True, 1)}")
    st.caption("Mancano le aziende fallite o uscite dagli indici, quindi il passato appare un po' migliore del vero.")

st.subheader("Altri modi di cercare")
st.page_link("pagine/indice.py", label="Cerca per indice", icon="🌍")
st.page_link("pagine/sottovalutati.py", label="Titoli sottovalutati", icon="💎")
