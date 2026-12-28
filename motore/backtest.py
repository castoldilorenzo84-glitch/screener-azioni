"""
backtest.py — Quanto hanno funzionato i segnali in passato.

Regole:
- il segnale scatta alla chiusura del giorno t, si entra all'apertura di t+1 e si
  esce alla chiusura dopo 21, 42 o 63 sedute (circa 1, 2 e 3 mesi);
- il risultato si confronta con la media di tutti i titoli della stessa area nello
  stesso periodo, perché in un mercato che sale quasi ogni segnale sembra buono;
- i costi di compravendita si sottraggono sempre;
- il primo 70% della storia serve a scegliere, l'ultimo 30% a controllare.
"""

import math
from typing import Dict, List

import numpy as np
import pandas as pd

from motore.segnali import SEGNALI, STORIA_MINIMA, aggiungi_momentum, calcola

ORIZZONTI = {"1m": 21, "2m": 42, "3m": 63}
COSTO = 0.003            # andata e ritorno: commissioni, differenza denaro-lettera, cambio
QUOTA_SVILUPPO = 0.70
FALSI_AMMESSI = 0.10     # quota di falsi positivi tollerata fra i segnali scelti
MIN_EVENTI, MIN_MESI = 100, 24
# Controvalore medio giornaliero minimo, in milioni di dollari; cambi indicativi.
MIN_CONTROVALORE = 5.0
CAMBIO = {"USA": 1.0, "L": 0.013, "SW": 1.2}


def cambio(ticker: str) -> float:
    if "." not in ticker:
        return CAMBIO["USA"]
    return CAMBIO.get(ticker.rsplit(".", 1)[1], 1.1)


def base_titolo(ticker: str, df: pd.DataFrame, info: pd.DataFrame) -> pd.DataFrame:
    """Rendimenti futuri di un titolo e giorni in cui era negoziabile; `info` ha per indice il ticker."""
    t = pd.DataFrame(index=df.index)
    ingresso = df["open"].shift(-1)
    for nome, h in ORIZZONTI.items():
        t[f"r_{nome}"] = df["close"].shift(-h) / ingresso - 1
    controvalore = (df["close"] * df["volume"]).rolling(60).median() * cambio(ticker) / 1e6
    t["valido"] = (np.arange(len(df)) >= STORIA_MINIMA) & (controvalore >= MIN_CONTROVALORE).to_numpy()
    # Prima dell'ingresso nell'indice il titolo non si sarebbe potuto scegliere da questa lista.
    dal = pd.to_datetime(info.at[ticker, "dal"])
    if pd.notna(dal):
        t["valido"] &= t.index >= dal
    t["ticker"], t["area"] = ticker, info.at[ticker, "area"]
    return t


def aggiungi_extra(tabella: pd.DataFrame) -> pd.DataFrame:
    """Aggiunge x_<orizzonte>: quanto il titolo fa più della media della sua area."""
    for nome in ORIZZONTI:
        validi = tabella[f"r_{nome}"].where(tabella["valido"])
        media = validi.groupby([tabella["area"], tabella["data"]]).transform("mean")
        tabella[f"x_{nome}"] = validi - media
    return tabella


def tabella_eventi(prezzi: Dict[str, pd.DataFrame], universo: pd.DataFrame) -> pd.DataFrame:
    """Una riga per titolo e seduta: segnali, rendimenti futuri e se il titolo era negoziabile."""
    info = universo.set_index("ticker")
    pezzi: List[pd.DataFrame] = []
    for ticker, df in prezzi.items():
        if len(df) > STORIA_MINIMA:
            t = pd.concat([calcola(df), base_titolo(ticker, df, info)], axis=1)
            pezzi.append(t.rename_axis("data").reset_index())
    if not pezzi:
        raise ValueError("Nessun titolo ha abbastanza storia")
    tabella = aggiungi_momentum(pd.concat(pezzi, ignore_index=True))
    for s in SEGNALI:
        tabella[s] &= tabella["valido"]
    return aggiungi_extra(tabella)


def _t_newey_west(mensili: np.ndarray, ritardi: int) -> float:
    """Statistica t corretta perché i periodi di detenzione di mesi vicini si sovrappongono."""
    n = len(mensili)
    e = mensili - mensili.mean()
    var = e @ e / n
    for k in range(1, min(ritardi, n - 1) + 1):
        var += 2 * (1 - k / (ritardi + 1)) * (e[k:] @ e[:-k]) / n
    return float(mensili.mean() / math.sqrt(var / n)) if var > 0 else 0.0


def misura(eventi: pd.DataFrame, orizzonte: str, direzione: int) -> dict:
    """Statistiche di un gruppo di eventi. `vantaggio` è al netto dei costi, nella direzione del segnale."""
    e = eventi.dropna(subset=[f"x_{orizzonte}"])
    if e.empty:
        return {"eventi": 0, "mesi": 0}
    extra = direzione * e[f"x_{orizzonte}"] - COSTO
    # Ogni mese pesa uguale: cento segnali nello stesso crollo sono quasi una sola osservazione.
    mensili = extra.groupby(e["data"].dt.to_period("M")).mean().sort_index().to_numpy()
    ritardi = math.ceil(ORIZZONTI[orizzonte] / 21)
    return {
        "eventi": int(len(e)),
        "mesi": int(len(mensili)),
        "vantaggio": float(mensili.mean()),
        "t": _t_newey_west(mensili, ritardi),
        "prob_sale": float((e[f"r_{orizzonte}"] > 0).mean()),
        "prob_batte": float((e[f"x_{orizzonte}"] > 0).mean()),
    }


def _p_una_coda(t: float) -> float:
    return 0.5 * math.erfc(t / math.sqrt(2))


def giudica(righe: List[dict], min_eventi: int = MIN_EVENTI) -> None:
    """Scrive in ogni riga il giudizio, confrontando i periodi di sviluppo e di controllo."""
    def sufficiente(r):
        return r["sviluppo"]["eventi"] >= min_eventi and r["sviluppo"]["mesi"] >= MIN_MESI

    # Provando tante combinazioni qualcuna riesce per caso: soglia di Benjamini-Hochberg.
    prove = sorted((r for r in righe if sufficiente(r)), key=lambda r: _p_una_coda(r["sviluppo"]["t"]))
    promossi = 0
    for i, r in enumerate(prove, 1):
        if _p_una_coda(r["sviluppo"]["t"]) <= FALSI_AMMESSI * i / len(prove):
            promossi = i
    scelti = {id(r) for r in prove[:promossi]}
    for r in righe:
        c = r["controllo"]
        if not sufficiente(r) or c["eventi"] < 30:
            r["giudizio"] = "pochi dati"
        elif id(r) in scelti and c["vantaggio"] > 0 and c["t"] > 1:
            r["giudizio"] = "tiene"
        elif r["sviluppo"]["vantaggio"] > 0 and c["vantaggio"] > 0:
            r["giudizio"] = "debole"
        else:
            r["giudizio"] = "scartato"


def valuta(tabella: pd.DataFrame) -> dict:
    """Misura ogni segnale per area e orizzonte e assegna un giudizio."""
    date = np.sort(tabella.loc[tabella["valido"], "data"].unique())
    taglio = pd.Timestamp(date[int(len(date) * QUOTA_SVILUPPO)])
    righe, base = [], {}
    for area, blocco in tabella.groupby("area"):
        validi = blocco[blocco["valido"]]
        base[area] = {o: float((validi[f"r_{o}"].dropna() > 0).mean()) for o in ORIZZONTI}
        for o, h in ORIZZONTI.items():
            # Gli eventi a ridosso del taglio finirebbero nel periodo di controllo.
            fine_sviluppo = pd.Timestamp(date[max(0, np.searchsorted(date, taglio) - h - 1)])
            for s, dati in SEGNALI.items():
                eventi = blocco[blocco[s]]
                righe.append({
                    "segnale": s, "nome": dati.nome, "famiglia": dati.famiglia,
                    "direzione": dati.direzione, "area": area, "orizzonte": o,
                    "sviluppo": misura(eventi[eventi["data"] <= fine_sviluppo], o, dati.direzione),
                    "controllo": misura(eventi[eventi["data"] >= taglio], o, dati.direzione),
                })

    giudica(righe)
    return {
        "dal": str(pd.Timestamp(date[0]).date()), "al": str(pd.Timestamp(date[-1]).date()),
        "controllo_dal": str(taglio.date()), "costo": COSTO,
        "titoli": int(tabella.loc[tabella["valido"], "ticker"].nunique()),
        "prob_sale_media": base, "risultati": righe,
    }
