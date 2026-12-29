"""altro.py — Le funzioni che servono ogni tanto, una riga di spiegazione per ognuna."""

import streamlit as st

st.title("Altro")

VOCI = {
    "Cercare": [
        ("pagine/indice.py", "🌍", "Cerca per indice", "Scarica un indice intero, per esempio FTSE MIB, e filtra i titoli."),
        ("pagine/sottovalutati.py", "💎", "Titoli sottovalutati", "Aziende ferme in borsa con un prezzo basso rispetto agli utili."),
    ],
    "Controllare": [
        ("pagine/prova.py", "📒", "Prova automatica", "L'app compra per finta i primi in classifica: qui vedi se funziona."),
        ("pagine/segnali.py", "📡", "Segnali tecnici", "I segnali sui grafici e quanto hanno funzionato in passato."),
        ("pagine/clima.py", "🌦️", "Clima di mercato", "Se il mercato è in salita, fermo o sotto pressione."),
    ],
    "Impostare": [
        ("pagine/notifiche.py", "🔔", "Messaggi Telegram", "Prova, riepilogo e avvisi sul telefono."),
    ],
}
for gruppo, voci in VOCI.items():
    st.subheader(gruppo)
    for file, icona, titolo, spiegazione in voci:
        with st.container(border=True):
            st.page_link(file, label=f"**{titolo}**", icon=icona, width="stretch")
            st.caption(spiegazione)
