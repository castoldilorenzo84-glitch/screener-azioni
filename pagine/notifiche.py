"""
Notifiche — Configurazione e invio manuale notifiche Telegram
"""

import streamlit as st
import pandas as pd
from utils.config import AIUTO_TIER, nome_tier
from utils.notifiche import (
    telegram_configured, test_connection,
    invia_digest_top5, invia_alert_score,
    controlla_alert_preferiti, send_message,
)
from utils.storage import GoogleNonRisponde, gdrive_available, load_preferiti


st.title("Messaggi Telegram")
st.caption("Ogni sera l'app ti scrive da sola quando la prova automatica compra o vende. Da qui mandi il resto a mano.")

# ── Stato configurazione ──────────────────────────────────────
configured = telegram_configured()

if not configured:
    st.error("""
    **Telegram non ancora configurato.**
    Segui i 3 passi nella sezione qui sotto per attivarlo.
    """)
else:
    st.success("Telegram è collegato.")

# ── Guida configurazione ──────────────────────────────────────
with st.expander("📋 Come configurare Telegram (3 passi, 5 minuti)", expanded=not configured):
    st.markdown("""
    ### Passo 1 — Crea il Bot
    1. Apri Telegram e cerca **@BotFather**
    2. Scrivi `/newbot`
    3. Dai un nome al bot (es. `ScreenerAzioniBot`)
    4. BotFather ti risponde con un **token** tipo: `7123456789:AAFxxxxxxxx`
    5. Copia quel token

    ### Passo 2 — Ottieni il tuo Chat ID
    1. Cerca il tuo bot appena creato su Telegram e scrivi `/start`
    2. Apri questo link nel browser (sostituisci TON_TOKEN con il tuo):
       `https://api.telegram.org/botTON_TOKEN/getUpdates`
    3. Cerca nella risposta il campo `"id"` dentro `"chat"` — quel numero è il tuo **Chat ID**

    ### Passo 3 — Aggiungi al secrets.toml
    Aggiungi queste due righe al tuo file `.streamlit/secrets.toml`:
    ```
    TELEGRAM_BOT_TOKEN = "7123456789:AAFxxxxxxxx"
    TELEGRAM_CHAT_ID   = "123456789"
    ```
    Poi aggiorna anche i Secrets su **Streamlit Community Cloud**
    (Settings → Secrets → aggiungi le stesse righe → Save).
    """)

if not configured:
    st.stop()

# ── Test connessione ──────────────────────────────────────────
st.subheader("Prova")

col1, col2 = st.columns([2, 3])
with col1:
    if st.button("Manda un messaggio di prova", width="stretch"):
        with st.spinner("Invio in corso..."):
            ok, msg = test_connection()
        if ok:
            st.success(f"✅ {msg}")
        else:
            st.error(f"❌ {msg}")
with col2:
    st.caption("Serve a controllare che i messaggi arrivino.")

# ── Digest manuale Top 5 ──────────────────────────────────────
st.subheader("Riepilogo dei primi 5")

df_watch: pd.DataFrame = st.session_state.get("watchlist_data")

if df_watch is None or df_watch.empty:
    st.warning("Prima fai il Confronto nei Seguiti: il riepilogo manda i suoi primi 5.")
else:
    col1, col2 = st.columns([2, 3])
    with col1:
        indice_label = st.text_input(
            "Titolo del messaggio (facoltativo)",
            placeholder="es. S&P 500, FTSE MIB...",
            key="digest_indice",
        )
        if st.button("Manda il riepilogo", type="primary", width="stretch"):
            with st.spinner("Invio..."):
                ok = invia_digest_top5(df_watch, indice=indice_label)
            if ok:
                st.success("Inviato. Controlla Telegram.")
            else:
                st.error("Non inviato: Telegram non ha accettato il messaggio.")
    with col2:
        top5 = df_watch.reset_index().sort_values("rank").head(5)
        st.caption("Anteprima")
        if "ticker" in top5.columns and "score" in top5.columns:
            st.dataframe(
                top5[["ticker", "nome", "score", "tier"]].assign(tier=top5["tier"].map(nome_tier)).reset_index(drop=True),
                hide_index=True, width="stretch",
                column_config={
                    "ticker": "Sigla", "nome": "Titolo",
                    "score": st.column_config.NumberColumn("Punteggio grezzo", format="%.3f"),
                    "tier": st.column_config.TextColumn("Qualità dati", help=AIUTO_TIER),
                }
            )

# ── Alert Preferiti ───────────────────────────────────────────
st.subheader("Avvisi sui cambi di punteggio")

if not gdrive_available():
    st.warning("Serve Google Sheets, che non è ancora collegato.")
else:
    col1, col2 = st.columns([2, 3])
    with col1:
        soglia = st.slider(
            "Avvisami se il punteggio cambia più di",
            min_value=0.05, max_value=0.50,
            value=0.10, step=0.05,
            key="soglia_alert",
            help="Confronto fra gli ultimi due salvataggi di ogni titolo",
        )
        if st.button("Controlla e manda gli avvisi", width="stretch"):
            with st.spinner("Controllo..."):
                try:
                    df_pref = load_preferiti()
                except GoogleNonRisponde:
                    st.error("Google Sheets non risponde. Riprova fra qualche minuto.")
                    st.stop()
                alert_list = controlla_alert_preferiti(df_pref, soglia_score=soglia)

            if not alert_list:
                st.info("Nessun cambio oltre la soglia.")
            else:
                inviati = 0
                for alert in alert_list:
                    ok = invia_alert_score(
                        ticker=alert["ticker"],
                        nome=alert["nome"],
                        score_old=alert["score_old"],
                        score_new=alert["score_new"],
                        tier_old=alert["tier_old"],
                        tier_new=alert["tier_new"],
                    )
                    if ok:
                        inviati += 1
                st.success(f"Avvisi inviati: {inviati} su {len(alert_list)}.")

    with col2:
        st.caption("Confronto gli ultimi due salvataggi di ogni titolo della Storia. "
                   "Usalo dopo aver salvato i dati nuovi, per esempio una volta a settimana.")

# ── Messaggio personalizzato ──────────────────────────────────

with st.expander("Manda un messaggio scritto da te"):
    testo_custom = st.text_area(
        "Testo del messaggio",
        placeholder="Scrivi qui il tuo messaggio...",
        key="custom_msg",
        height=100,
    )
    if st.button("Manda", key="btn_custom"):
        if not testo_custom.strip():
            st.warning("Il messaggio è vuoto.")
        else:
            ok = send_message(testo_custom)
            if ok:
                st.success("Inviato.")
            else:
                st.error("Non inviato.")

