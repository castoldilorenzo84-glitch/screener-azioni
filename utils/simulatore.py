"""
simulatore.py — Il conto finto: le operazioni, i conti in euro e dove sono salvati.
Con Google Sheets le operazioni stanno nel file Screener_PaperTrading o, se non c'è, nel foglio "Operazioni" del file
principale. Senza Google, o se il collegamento non funziona, stanno nella memoria del browser.
Anche il capitale è una riga (stato "Capitale"), così il salvataggio è uno solo; vale l'ultima.
"""

import json
from datetime import datetime

import pandas as pd
import streamlit as st

from utils.config import valuta
from utils.storage import GoogleNonRisponde, apri_o_spiega, leggi_righe

FOGLIO = "Screener_PaperTrading"
# Le colonne nuove vanno solo in fondo: i fogli già creati hanno le prime dodici.
COLONNE = ["id", "data_apertura", "ticker", "nome", "direzione", "quantita", "prezzo_entrata", "prezzo_uscita",
           "data_uscita", "stato", "note", "score_entrata", "cambio_entrata", "cambio_uscita", "commissioni"]
NUMERI = ["quantita", "prezzo_entrata", "prezzo_uscita", "score_entrata", "cambio_entrata", "cambio_uscita", "commissioni"]
CAPITALE, COMMISSIONE = 1000.0, 1.0
DA_CAPO = "da capo"


# ── Conti ────────────────────────────────────────────────
def nuovo_id() -> str:
    return datetime.now().strftime("%Y%m%d%H%M%S%f")


def _data(x):
    """Google può aver trasformato la data in un numero: i giorni dal 30/12/1899."""
    if isinstance(x, (int, float)):
        return pd.Timestamp("1899-12-30") + pd.Timedelta(days=x) if pd.notna(x) else pd.NaT
    return pd.to_datetime(x, errors="coerce")


def tabella(righe: list) -> pd.DataFrame:
    df = pd.DataFrame(righe, columns=COLONNE)
    df["id"] = df["id"].map(_testo_id)
    for c in ("data_apertura", "data_uscita"):
        df[c] = pd.to_datetime(df[c].map(_data))
    for c in NUMERI:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def _testo_id(x) -> str:
    return str(int(x)) if isinstance(x, float) and x.is_integer() else str(x)


def apri_conto(df: pd.DataFrame):
    """Capitale, commissione per ordine e operazioni del conto in corso."""
    regole = df[df["stato"] == "Capitale"]
    inizi = regole.index[regole["note"] == DA_CAPO]
    operazioni = df[df["stato"].isin(["Aperta", "Chiusa"])]
    if len(inizi):
        operazioni = operazioni[operazioni.index > inizi[-1]]
    if regole.empty:
        return CAPITALE, COMMISSIONE, operazioni
    return float(regole["quantita"].iloc[-1]), float(regole["commissioni"].iloc[-1]), operazioni


def risultato(op, prezzo, cambi: dict) -> dict:
    """
    Costo, valore e guadagno in euro di un'operazione, tolte le commissioni.
    Gli acquisti vecchi non hanno il cambio salvato: per loro vale quello di oggi.
    """
    oggi = cambi.get(valuta(op["ticker"]))
    entrata = op["cambio_entrata"] if pd.notna(op["cambio_entrata"]) else oggi
    uscita = op["cambio_uscita"] if pd.notna(op["cambio_uscita"]) else oggi
    spese = op["commissioni"] if pd.notna(op["commissioni"]) else 0.0
    costo = op["quantita"] * op["prezzo_entrata"] * entrata if entrata else None
    valore = op["quantita"] * prezzo * uscita if uscita and prezzo and pd.notna(prezzo) else None
    if costo and valore is not None:
        guadagno = valore - costo - spese
        return {"costo": costo + spese, "valore": valore, "euro": guadagno, "pct": guadagno / costo}
    solo_prezzo = prezzo / op["prezzo_entrata"] - 1 if prezzo and op["prezzo_entrata"] else None
    return {"costo": costo + spese if costo else None, "valore": valore, "euro": None, "pct": solo_prezzo}


def dividi_vendita(op, quantita, prezzo, cambio, commissione, giorno, note=""):
    """
    La vendita di tutto o di una parte: ritorna le modifiche alla riga e l'eventuale riga nuova.
    Vendendo una parte, la riga resta aperta con le azioni rimaste e la parte venduta diventa una riga chiusa.
    """
    pagate = float(op["commissioni"]) if pd.notna(op["commissioni"]) else 0.0
    chiusura = {"prezzo_uscita": round(prezzo, 4), "data_uscita": f"{giorno} 00:00:00", "stato": "Chiusa",
                "cambio_uscita": cambio, "note": " | ".join(str(n) for n in (op["note"], note) if n)}
    resto = round(op["quantita"] - quantita, 6)
    if resto <= 0:
        return {**chiusura, "commissioni": round(pagate + commissione, 4)}, None
    parte = pagate * quantita / op["quantita"]
    venduta = {c: op[c] for c in COLONNE} | chiusura | {
        "id": nuovo_id(), "quantita": quantita, "commissioni": round(parte + commissione, 4),
        "data_apertura": f"{op['data_apertura']:%Y-%m-%d} 00:00:00" if pd.notna(op["data_apertura"]) else ""}
    return {"quantita": resto, "commissioni": round(pagate - parte, 4)}, venduta


def _semplice(x):
    """Un valore che Google e il JSON accettano: niente NaN e niente tipi di numpy."""
    if x is None or (not isinstance(x, str) and pd.isna(x)):
        return ""
    return x.item() if hasattr(x, "item") else x


def leggi_copia(testo: str) -> list:
    """Le righe di una copia scaricata. Solleva ValueError se il file non è una copia del simulatore."""
    righe = json.loads(testo)
    if not isinstance(righe, list) or not righe:
        raise ValueError("vuota")
    for r in righe:
        if not isinstance(r, dict) or not r.get("id") or r.get("stato") not in ("Aperta", "Chiusa", "Capitale"):
            raise ValueError("riga sconosciuta")
    righe = [{c: _semplice(r.get(c)) for c in COLONNE} for r in righe]
    df = tabella(righe)
    operazioni = df[df["stato"] != "Capitale"]
    if not (operazioni[["quantita", "prezzo_entrata"]] > 0).all(axis=None) or (operazioni["ticker"] == "").any():
        raise ValueError("numeri mancanti")
    if df[df["stato"] == "Capitale"][["quantita", "commissioni"]].isna().any(axis=None):
        raise ValueError("capitale mancante")
    return righe


# ── Google Sheets ────────────────────────────────────────
def _foglio():
    return apri_o_spiega(FOGLIO, "Operazioni", COLONNE)


@st.cache_data(ttl=300, show_spinner=False)
def leggi_google() -> list:
    """Le righe salvate. Un errore di Google non è un conto vuoto: solleva GoogleNonRisponde."""
    ws = _foglio()
    try:
        return leggi_righe(ws)
    except Exception as e:
        raise GoogleNonRisponde from e


def scrivi_google(modifiche: dict, nuove: list) -> bool:
    """Applica modifiche (per id) e righe nuove in un colpo solo: o passa tutto o niente."""
    try:
        ws = _foglio()
        valori = ws.get_all_values(value_render_option="UNFORMATTED_VALUE")
        posto = {_testo_id(r[0]): n for n, r in enumerate(valori, start=1) if r and n > 1}
        ultima = chr(ord("A") + len(COLONNE) - 1)
        richieste = [{"range": f"A1:{ultima}1", "values": [COLONNE]}]
        for i, campi in modifiche.items():
            if valori[posto[i] - 1][COLONNE.index("stato")] != "Aperta":
                return False   # venduta nel frattempo da un altro dispositivo
            richieste += [{"range": f"{chr(ord('A') + COLONNE.index(c))}{posto[i]}", "values": [[_semplice(v)]]}
                          for c, v in campi.items()]
        prima = max(len(valori), 1) + 1
        if nuove:
            richieste.append({"range": f"A{prima}:{ultima}{prima + len(nuove) - 1}",
                              "values": [[_semplice(r.get(c)) for c in COLONNE] for r in nuove]})
        if ws.col_count < len(COLONNE) or ws.row_count < prima + len(nuove):
            ws.resize(rows=max(ws.row_count, prima + len(nuove) + 500), cols=max(ws.col_count, len(COLONNE)))
        # RAW perché Google non trasformi le date e i codici in numeri.
        ws.batch_update(richieste, value_input_option="RAW")
        return True
    except Exception:
        return False
    finally:
        leggi_google.clear()


# ── Memoria del browser ──────────────────────────────────
# Il browser scrive solo se trova la versione da cui è partita la modifica: due schede aperte non si cancellano a vicenda.
JS = """
export default function ({ data, parentElement, setStateValue }) {
  const CHIAVE = "screener_simulatore";
  let ora;
  try {
    ora = localStorage.getItem(CHIAVE) || "";
    if (data.testo !== null && ora !== data.testo && data.prima.includes(ora)) {
      localStorage.setItem(CHIAVE, data.testo);
      ora = data.testo;
    }
  } catch (e) {
    ora = "errore";
  }
  if (parentElement.__letto !== ora) {
    parentElement.__letto = ora;
    setStateValue("letto", ora);
  }
}
"""


def _browser(dati: dict):
    """Monta il pezzo invisibile che legge e scrive nel browser; None finché non ha risposto."""
    componente = st.components.v2.component("memoria_simulatore", js=JS)
    return componente(key="memoria_simulatore", data=dati, on_letto_change=lambda: None).letto


def leggi_browser():
    """
    (righe, avviso). Righe None: il browser non ha ancora risposto.
    Va chiamata a ogni giro della pagina, perché è anche il momento in cui il browser salva.
    """
    s = st.session_state
    testo, prima = s.get("sim_testo"), s.get("sim_prima", [])
    letto = _browser({"testo": testo, "prima": prima})
    if letto is None:
        return (json.loads(testo or "[]") if testo is not None else None), None
    if letto == "errore":
        return json.loads(testo or "[]"), "Questo browser non permette di salvare: chiudendo la pagina perdi le operazioni."
    if letto == testo:
        s["sim_prima"] = []
    elif testo is None or letto not in prima:
        s["sim_testo"], s["sim_prima"] = letto, []
        if prima:
            return json.loads(letto or "[]"), "Il conto è cambiato in un'altra finestra: l'ultima operazione non è stata salvata, ripetila."
    return json.loads(s["sim_testo"] or "[]"), None


def scrivi_browser(modifiche: dict, nuove: list) -> bool:
    s = st.session_state
    righe = [r | {c: _semplice(v) for c, v in modifiche.get(r["id"], {}).items()} for r in json.loads(s.get("sim_testo") or "[]")]
    righe += [{c: _semplice(r.get(c)) for c in COLONNE} for r in nuove]
    s["sim_prima"] = [*s.get("sim_prima", []), s.get("sim_testo") or ""]
    s["sim_testo"] = json.dumps(righe, ensure_ascii=False)
    return True


def svuota_browser() -> None:
    """Dopo aver portato le operazioni su Google: due conti separati confonderebbero."""
    s = st.session_state
    s["sim_prima"] = [*s.get("sim_prima", []), s.get("sim_testo") or ""]
    s["sim_testo"] = "[]"
