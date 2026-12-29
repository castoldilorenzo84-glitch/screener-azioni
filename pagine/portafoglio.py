"""
portafoglio.py — Gli acquisti finti o del conto demo, con guadagno e livello di uscita.
Le operazioni stanno su Google Sheets, nel file Screener_PaperTrading.
"""

from datetime import date, datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from motore.punteggi import STOP
from utils.config import valuta
from utils.data import cambi_in_euro
from utils.storage import GoogleNonRisponde, apri_foglio, gdrive_available, leggi_righe
from viste.comuni import apri, chiedi_prezzo, con_sigla, euro, fatto, guida_google, nome, numero, pct, prezzi, scegli_titolo, soldi

# ══════════════════════════════════════════════
# STORAGE SU GOOGLE SHEETS
# ══════════════════════════════════════════════

PT_SHEET  = "Screener_PaperTrading"
PT_COLS   = ["id", "data_apertura", "ticker", "nome", "direzione",
             "quantita", "prezzo_entrata", "prezzo_uscita",
             "data_uscita", "stato", "note", "score_entrata"]


def _get_pt_sheet():
    return apri_foglio(PT_SHEET, "Operazioni", PT_COLS)


def _data(x):
    """Google può aver trasformato la data in un numero: i giorni dal 30/12/1899."""
    if isinstance(x, (int, float)):
        return pd.Timestamp("1899-12-30") + pd.Timedelta(days=x) if pd.notna(x) else pd.NaT
    return pd.to_datetime(x, errors="coerce")


@st.cache_data(ttl=300, show_spinner=False)
def _load_operazioni() -> pd.DataFrame:
    """Le operazioni salvate. Un errore di Google non è un portafoglio vuoto: solleva GoogleNonRisponde."""
    ws = _get_pt_sheet()
    if ws is None:
        raise GoogleNonRisponde
    try:
        df = pd.DataFrame(leggi_righe(ws), columns=PT_COLS)
        for col in ["data_apertura", "data_uscita"]:
            df[col] = df[col].map(_data)
        for col in ["quantita", "prezzo_entrata", "prezzo_uscita", "score_entrata"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        return df
    except Exception as e:
        raise GoogleNonRisponde from e


def _salva_operazione(op: dict) -> bool:
    ws = _get_pt_sheet()
    if ws is None:
        return False
    try:
        ws.append_row([op.get(c, "") for c in PT_COLS])
        _load_operazioni.clear()
        return True
    except Exception:
        return False


def _aggiorna_uscita(op_id: str, prezzo_uscita: float, giorno: date, note: str = "") -> bool:
    ws = _get_pt_sheet()
    if ws is None:
        return False
    try:
        cell = ws.find(str(op_id))
        if not cell:
            return False
        valori = {"prezzo_uscita": prezzo_uscita, "data_uscita": f"{giorno} 00:00:00", "stato": "Chiusa"}
        if note:
            valori["note"] = note
        # In un colpo solo, e RAW perché Google non trasformi la data in un numero.
        ws.batch_update([{"range": f"{chr(ord('A') + PT_COLS.index(c))}{cell.row}", "values": [[v]]}
                         for c, v in valori.items()], value_input_option="RAW")
        _load_operazioni.clear()
        return True
    except Exception:
        return False


def calc_pnl(row: pd.Series, prezzo_attuale: float = None) -> dict:
    """Calcola P&L di una posizione."""
    p_in  = row["prezzo_entrata"]
    qty   = row["quantita"]
    stato = str(row["stato"])

    if stato == "Chiusa":
        p_out = row["prezzo_uscita"]
    elif prezzo_attuale:
        p_out = prezzo_attuale
    else:
        return {"pnl": None, "pnl_pct": None, "valore_attuale": None}

    if not p_in or not qty or not p_out:
        return {"pnl": None, "pnl_pct": None, "valore_attuale": None}

    pnl     = (p_out - p_in) * qty
    pnl_pct = (p_out / p_in - 1)
    valore  = p_out * qty

    return {"pnl": pnl, "pnl_pct": pnl_pct, "valore_attuale": valore,
            "costo": p_in * qty}


# ══════════════════════════════════════════════
# PAGINA
# ══════════════════════════════════════════════

st.title("I miei acquisti")

if not gdrive_available():
    st.info("**Per usare questa pagina serve Google Sheets**, dove l'app salva gli acquisti. Non è ancora collegato.")
    guida_google()
    st.stop()
try:
    df_op = _load_operazioni()
except GoogleNonRisponde:
    st.error("Google Sheets non risponde. I tuoi acquisti non sono persi: riprova fra qualche minuto.")
    if st.button("Riprova"):
        st.rerun()
    st.stop()


# ── Registra un acquisto ─────────────────────────────────
def registra():
    # Il numero nella chiave cambia dopo ogni salvataggio: i campi tornano vuoti e non si inserisce due volte.
    giro = st.session_state.setdefault("acquisto_giro", 0)
    ticker = scegli_titolo("Titolo", st.session_state.get("acquisto"))
    if not ticker:
        return
    st.session_state["acquisto"] = ticker
    k = f"{ticker}_{giro}"
    storia = prezzi(ticker)
    ultimo = float(storia["close"].iloc[-1]) if storia is not None else None
    a, b = st.columns(2)
    quantita = a.number_input("Quante azioni", min_value=0.0001, value=None, step=1.0, format="%g", key=f"pt_qty_{k}")
    with b:
        prezzo = chiedi_prezzo(f"Prezzo pagato ({valuta(ticker).strip()})", f"pt_price_{k}", ultimo)
    giorno = st.date_input("Quando", value=date.today(), max_value=date.today(), format="DD/MM/YYYY", key=f"pt_data_{k}")
    note = st.text_input("Perché lo compri (facoltativo)", key=f"pt_note_{k}")

    wl_data = st.session_state.get("watchlist_data")
    punteggio = float(wl_data.loc[ticker, "score"] or 0) if wl_data is not None and ticker in wl_data.index else None
    if punteggio is not None:
        st.caption(f"Con l'acquisto salvo anche il punteggio di oggi nel Confronto: {punteggio:.3f}.")
    if quantita and prezzo:
        st.markdown(f"Spesa: **{soldi(prezzo * quantita, ticker)}** · vendi se chiude sotto "
                    f"**{soldi(prezzo * (1 - STOP), ticker)}**")
    if st.button("Salva acquisto", type="primary", width="stretch", disabled=not (quantita and prezzo)):
        ok = _salva_operazione({
            "id": datetime.now().strftime("%Y%m%d%H%M%S"), "data_apertura": f"{giorno} 00:00:00",
            "ticker": ticker, "nome": nome(ticker), "direzione": "Long", "quantita": quantita,
            "prezzo_entrata": round(prezzo, 4), "stato": "Aperta", "note": note,
            "score_entrata": round(punteggio, 4) if punteggio is not None else "",
        })
        if ok:
            st.session_state["acquisto"], st.session_state["acquisto_giro"] = None, giro + 1
            fatto(f"Acquisto salvato: {nome(ticker)}")
            st.rerun()
        st.error("Google non risponde e l'acquisto non è stato salvato. Premi di nuovo fra poco.")


with st.expander("➕ Registra un acquisto", expanded=bool(st.session_state.get("acquisto")) or df_op.empty):
    registra()

# ── Conti ────────────────────────────────────────────────
aperte, chiuse = df_op[df_op["stato"] == "Aperta"], df_op[df_op["stato"] == "Chiusa"]
chiusure = {t: storia["close"] for t in aperte["ticker"].unique() if t and (storia := prezzi(t, 2)) is not None}
ultimi = {t: float(c.iloc[-1]) for t, c in chiusure.items()}
cambi = cambi_in_euro() if not df_op.empty else {}


def righe(operazioni, chiusa):
    elenco = []
    for _, op in operazioni.iterrows():
        t = op["ticker"]
        r = calc_pnl(op, None if chiusa else ultimi.get(t))
        cambio = cambi.get(valuta(t))
        riga = {
            "Titolo": op["nome"] or t, "Guadagno %": r["pnl_pct"] * 100 if r["pnl_pct"] is not None else None,
            "Guadagno €": r["pnl"] * cambio if r["pnl"] is not None and cambio else None,
            "Sigla": t, "Azioni": op["quantita"], "Pagato": op["prezzo_entrata"], "Comprato il": op["data_apertura"],
            "Guadagno in valuta": r["pnl"], "Punteggio": op["score_entrata"], "Note": op["note"], "id": op["id"],
        }
        if chiusa:
            riga |= {"Venduto a": op["prezzo_uscita"], "Venduto il": op["data_uscita"],
                     "Giorni": (op["data_uscita"] - op["data_apertura"]).days}
        else:
            dopo = chiusure[t][chiusure[t].index >= op["data_apertura"]] if t in ultimi else []
            riga |= {"Prezzo ora": ultimi.get(t), "Esci sotto": max([op["prezzo_entrata"], *dopo]) * (1 - STOP)}
        elenco.append(riga)
    return pd.DataFrame(elenco)


def tabella(df, colonne):
    percento = {c: lambda x: pct(x / 100, True, 1) for c in ("Guadagno %",)}
    importi = {c: lambda x: numero(x, 2, True) for c in ("Guadagno €", "Guadagno in valuta")}
    prezzi_ = {c: numero for c in ("Esci sotto", "Pagato", "Prezzo ora", "Venduto a")}
    altri = {"Azioni": "{:g}".format, "Punteggio": lambda x: numero(x, 3), "Giorni": lambda x: numero(x, 0),
             **{c: lambda x: f"{x:%d/%m/%Y}" if pd.notna(x) else "—" for c in ("Comprato il", "Venduto il")}}
    formati = {c: f for c, f in {**percento, **importi, **prezzi_, **altri}.items() if c in colonne}
    vista = df[colonne].astype({c: float for c in (*percento, *importi, *prezzi_, "Punteggio") if c in colonne})
    st.dataframe(vista.style.format(formati), width="stretch", hide_index=True, column_config={
        c: st.column_config.Column(width="small") for c in ("Titolo", "Guadagno %", "Guadagno €", "Esci sotto", "Giorni")})


df_ap, df_ch = righe(aperte, False), righe(chiuse.sort_values("data_uscita"), True)

if not df_op.empty:
    guadagni = pd.concat([d["Guadagno €"] for d in (df_ap, df_ch) if not d.empty]).astype(float)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Guadagno totale", euro(guadagni.sum(), segno=True))
    m2.metric("Sui titoli che hai", euro(df_ap["Guadagno €"].astype(float).sum(), segno=True) if len(df_ap) else "—")
    m3.metric("Titoli che hai", len(aperte))
    m4.metric("Vendite in utile", f"{int((df_ch['Guadagno %'] >= 0).sum())} su {len(df_ch)}" if len(df_ch) else "—")
    if guadagni.isna().any():
        st.warning(f"{int(guadagni.isna().sum())} operazioni non sono nel totale: manca il prezzo o il cambio.")

# ── Titoli in portafoglio ────────────────────────────────
st.subheader("Titoli che hai")
if df_ap.empty:
    st.info("Nessun acquisto aperto. Registrane uno qui sopra, oppure parti dalla pagina di un titolo.")
else:
    da_vendere = df_ap[df_ap["Prezzo ora"].astype(float) < df_ap["Esci sotto"]]
    if len(da_vendere):
        st.error("Sotto il livello di uscita: **" + ", ".join(da_vendere["Titolo"]) + "**.")
    tabella(df_ap, ["Titolo", "Guadagno %", "Esci sotto", "Guadagno €"])
    st.caption(f"«Esci sotto» è il {STOP:.0%} sotto il massimo dopo l'acquisto, nella valuta del titolo. "
               "Euro al cambio di oggi. Le commissioni non sono contate.")

    voci = {r["id"]: r for _, r in df_ap.iterrows()}

    def descrivi(i):
        r = voci[i]
        dal = f" il {r['Comprato il']:%d/%m/%Y}" if pd.notna(r["Comprato il"]) else ""
        return f"{r['Titolo']}, {r['Azioni']:g} azioni a {soldi(r['Pagato'], r['Sigla'])}{dal}"

    # Due acquisti uguali devono avere testi diversi, altrimenti Streamlit li scambia fra loro.
    testi = {}
    for i in voci:
        testo, n = descrivi(i), sum(t.split(" · n. ")[0] == descrivi(i) for t in testi.values())
        testi[i] = f"{testo} · n. {n + 1}" if n else testo

    with st.expander("Registra una vendita"):
        r = voci[st.selectbox("Quale acquisto", list(voci), format_func=testi.get, key="sel_close")]
        p_out = chiedi_prezzo(f"Prezzo di vendita ({valuta(r['Sigla']).strip()})", f"p_out_{r['id']}", r["Prezzo ora"])
        comprato = r["Comprato il"].date() if pd.notna(r["Comprato il"]) else None
        giorno = st.date_input("Quando", value=date.today(), max_value=date.today(), format="DD/MM/YYYY",
                               min_value=comprato, key=f"d_out_{r['id']}")
        note_ch = st.text_input("Note (facoltative)", key=f"note_close_{r['id']}")
        if st.button("Salva vendita", type="primary", width="stretch", disabled=not p_out):
            # La nota di vendita si aggiunge al motivo dell'acquisto, senza cancellarlo.
            if _aggiorna_uscita(r["id"], p_out, giorno, " | ".join(str(n) for n in (r["Note"], note_ch) if n)):
                fatto(f"Vendita salvata: {r['Titolo']}")
                st.rerun()
            st.error("Google non risponde e la vendita non è stata salvata. Premi di nuovo fra poco.")
    with st.expander("Tutti i dati degli acquisti"):
        tabella(df_ap, ["Titolo", "Sigla", "Azioni", "Pagato", "Prezzo ora", "Guadagno in valuta", "Guadagno €",
                        "Comprato il", "Punteggio", "Note"])
        scelto = st.selectbox("Apri la pagina di", df_ap["Sigla"].unique(), format_func=con_sigla, index=None,
                              placeholder="Scegli un titolo")
        if scelto:
            apri(scelto)

# ── Venduti ──────────────────────────────────────────────
if not df_ch.empty:
    st.subheader("Titoli venduti")
    tabella(df_ch, ["Titolo", "Guadagno %", "Giorni", "Guadagno €"])
    with st.expander("Tutti i dati delle vendite"):
        tabella(df_ch, ["Titolo", "Sigla", "Azioni", "Pagato", "Venduto a", "Guadagno in valuta", "Guadagno €",
                        "Comprato il", "Venduto il", "Giorni", "Punteggio", "Note"])
    in_euro = df_ch.dropna(subset=["Guadagno €"])
    if len(in_euro) >= 2:
        with st.expander("Il guadagno nel tempo"):
            etichette = in_euro["Sigla"] + " " + in_euro["Venduto il"].dt.strftime("%d/%m/%y")
            fig = go.Figure()
            fig.add_trace(go.Bar(x=etichette, y=in_euro["Guadagno €"], name="Singola vendita",
                                 marker_color=["#2d7a2d" if v >= 0 else "#c0392b" for v in in_euro["Guadagno €"]]))
            fig.add_trace(go.Scatter(x=etichette, y=in_euro["Guadagno €"].cumsum(), name="Totale",
                                     mode="lines+markers", line=dict(color="#1a5276", width=2.5)))
            fig.add_hline(y=0, line_dash="dash", line_color="#999")
            fig.update_layout(height=320, margin=dict(l=10, r=10, t=20, b=80), legend=dict(orientation="h"),
                              yaxis=dict(title="€"), xaxis=dict(tickangle=-30), dragmode=False)
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
