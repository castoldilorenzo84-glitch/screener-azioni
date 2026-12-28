"""
registro.py — Prova dal vivo della classifica, con acquisti finti.

Per ogni area e profilo c'è un portafoglio virtuale di 20 posti:
- ogni sera entra al massimo un titolo, il primo in classifica non ancora presente;
- si compra all'apertura dopo la scelta e si vende dopo 63 sedute, oppure
  all'apertura dopo una chiusura sotto il massimo del 15%: le regole della prova storica;
- ogni posizione si confronta con la media dei titoli della sua area negli stessi giorni.

Il file conserva date e rendimenti, non i prezzi. Una posizione aperta si ricalcola
ogni sera dalla data della scelta, quindi ripetere il lavoro non cambia nulla.
"""

from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from motore.backtest import COSTO, ORIZZONTI
from motore.punteggi import PUNTEGGI, STOP

POSTI = 20
SEDUTE = ORIZZONTI["3m"]
ATTESA_DOPO_STOP = 30                # giorni prima di poter ricomprare un titolo venduto per lo stop
GIORNI_FERMO = 10                    # senza prezzi da più giorni: la posizione si chiude all'ultimo noto
FINITE = {"chiusa"}


def stato(df: pd.DataFrame, scelto: str) -> dict:
    """Come sta oggi una posizione scelta alla chiusura del giorno `scelto`."""
    o, c, n = df["open"].to_numpy(), df["close"].to_numpy(), len(df)
    i = df.index.searchsorted(pd.Timestamp(scelto), side="right") - 1
    if i + 1 >= n:
        return {"fase": "in attesa"}
    giorno = lambda k: str(df.index[k].date())
    ingresso = o[i + 1]
    esito = {"ingresso": giorno(i + 1)}

    def chiudi(fase, k, prezzo, motivo=None):
        return {**esito, "fase": fase, "al": giorno(k), "motivo": motivo,
                "rendimento": round(float(prezzo / ingresso - 1), 4)}

    massimo = ingresso
    for k in range(i + 1, min(i + SEDUTE, n)):
        massimo = max(massimo, c[k])
        if c[k] < massimo * (1 - STOP):
            if k + 1 < n:
                return chiudi("chiusa", k + 1, o[k + 1], "stop")
            return chiudi("in uscita", k, c[k], "stop")
    if i + SEDUTE < n:
        return chiudi("chiusa", i + SEDUTE, c[i + SEDUTE], "tempo")
    return chiudi("aperta", n - 1, c[-1])


class Mercato:
    """Rendimento medio dei titoli di un'area fra due date."""

    def __init__(self, prezzi: Dict[str, pd.DataFrame], tickers: List[str]):
        self.aperture = pd.DataFrame({t: prezzi[t]["open"] for t in tickers}).sort_index().bfill()
        self.chiusure = pd.DataFrame({t: prezzi[t]["close"] for t in tickers}).sort_index().ffill()

    def rendimento(self, dal: str, al: str, in_apertura: bool) -> float:
        fine = self.aperture if in_apertura else self.chiusure
        r = fine.loc[:al].iloc[-1] / self.aperture.loc[dal:].iloc[0] - 1
        return round(float(r.mean()), 4)


def _aggiorna_posizione(p: dict, prezzi: Dict[str, pd.DataFrame], mercato: Mercato, oggi: str) -> None:
    df = prezzi.get(p["ticker"])
    if df is not None:
        p.update(stato(df, p["scelto"]))
    visto = str(df.index[-1].date()) if df is not None else p.get("al", p["scelto"])
    if p["fase"] not in FINITE and (pd.Timestamp(oggi) - pd.Timestamp(visto)).days > GIORNI_FERMO:
        p.update(fase="chiusa", motivo="senza prezzi")
    if "rendimento" in p and (df is not None or "mercato" not in p):
        in_apertura = p["fase"] == "chiusa" and p["motivo"] == "stop"
        p["mercato"] = mercato.rendimento(p["ingresso"], p["al"], in_apertura)


def _nuova(classifica: List[dict], profilo: str, posizioni: List[dict], oggi: str) -> Optional[dict]:
    """Il primo dei 20 in classifica che non è già in portafoglio, se c'è posto."""
    attive = {p["ticker"] for p in posizioni if p["fase"] not in FINITE}
    if len(attive) >= POSTI:
        return None
    limite = str((pd.Timestamp(oggi) - pd.Timedelta(days=ATTESA_DOPO_STOP)).date())
    esclusi = attive | {p["ticker"] for p in posizioni if p.get("motivo") == "stop" and p["al"] > limite}
    for t in sorted(classifica, key=lambda t: t[f"posto_{profilo}"])[:POSTI]:
        if t["ticker"] not in esclusi:
            return t
    return None


def aggiorna(precedente: Optional[dict], prezzi: Dict[str, pd.DataFrame], classifica: List[dict]) -> dict:
    """Registro di stasera a partire da quello di ieri. `novita` contiene solo ciò che è cambiato."""
    precedente = precedente or {"posizioni": [], "sedute": {}}
    posizioni = [dict(p) for p in precedente["posizioni"]]
    sedute, novita = dict(precedente["sedute"]), []
    for area in sorted({t["area"] for t in classifica}):
        titoli = [t for t in classifica if t["area"] == area]
        oggi = max(t["seduta"] for t in titoli)
        mercato = Mercato(prezzi, [t["ticker"] for t in titoli])
        for p in posizioni:
            if p["area"] != area or p["fase"] in FINITE:
                continue
            prima = p["fase"]
            _aggiorna_posizione(p, prezzi, mercato, oggi)
            if p["fase"] in ("in uscita", "chiusa") and prima != "in uscita":
                novita.append({"tipo": "esce", **p})
        # Una sola scelta per seduta, anche se il lavoro parte due volte.
        if oggi <= sedute.get(area, ""):
            continue
        sedute[area] = oggi
        for profilo in PUNTEGGI:
            sue = [p for p in posizioni if (p["area"], p["profilo"]) == (area, profilo)]
            t = _nuova(titoli, profilo, sue, oggi)
            if t:
                p = {"ticker": t["ticker"], "nome": t["nome"], "area": area, "profilo": profilo,
                     "scelto": t["seduta"], "fase": "in attesa"}
                posizioni.append(p)
                novita.append({"tipo": "entra", **p})
    return {"sedute": sedute, "novita": novita, "riepilogo": riepilogo(posizioni), "posizioni": posizioni}


def riepilogo(posizioni: List[dict]) -> List[dict]:
    """Per ogni portafoglio: posizioni aperte, chiuse e vantaggio medio sul mercato, tolti i costi."""
    righe = []
    for area, profilo in sorted({(p["area"], p["profilo"]) for p in posizioni}):
        sue = [p for p in posizioni if (p["area"], p["profilo"]) == (area, profilo) and "rendimento" in p]
        chiuse = [p for p in sue if p["fase"] in FINITE]

        def medie(gruppo):
            if not gruppo:
                return None
            extra = [p["rendimento"] - p["mercato"] - COSTO for p in gruppo]
            return {"rendimento": round(float(np.mean([p["rendimento"] - COSTO for p in gruppo])), 4),
                    "vantaggio": round(float(np.mean(extra)), 4),
                    "battono": round(float(np.mean([x > 0 for x in extra])), 4)}

        righe.append({"area": area, "profilo": profilo, "aperte": len(sue) - len(chiuse),
                      "chiuse": len(chiuse), "tutte": medie(sue), "solo_chiuse": medie(chiuse)})
    return righe
