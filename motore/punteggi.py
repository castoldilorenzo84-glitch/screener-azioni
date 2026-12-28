"""
punteggi.py — I due punteggi della classifica, da 0 a 100.

- "spinta": titoli già in forza, vicini ai massimi e con volumi in aumento;
- "valore": titoli scesi molto dai massimi, ora fermi, con poca oscillazione e
  volumi in acquisto. Usa solo i prezzi: i bilanci non ne fanno ancora parte.

Ogni ingrediente diventa la posizione del titolo fra quelli della sua area nello
stesso giorno; il punteggio è la media semplice. I pesi non sono ottimizzati sul
passato, così la prova storica resta una prova.
"""

from typing import Dict, Iterable, Optional

import numpy as np
import pandas as pd

from motore.backtest import (
    COSTO, MIN_EVENTI, ORIZZONTI, QUOTA_SVILUPPO, aggiungi_extra, base_titolo, giudica, misura,
)
from motore.bilanci import INGREDIENTI_BILANCIO, ingredienti
from motore.segnali import STORIA_MINIMA

# ingrediente: +1 se è meglio alto, -1 se è meglio basso
PUNTEGGI: Dict[str, Dict[str, int]] = {
    "spinta": {"mom_12m": +1, "mom_6m": +1, "vicino_massimo": +1, "volumi": +1, "flusso": +1},
    "valore": {"da_massimo_2a": -1, "movimento_6m": -1, "oscillazione": -1, "compressione": -1, "flusso": +1},
}
NOMI = {
    "spinta": "Spinta", "valore": "Valore nascosto",
    "bilanci": "Solo bilanci", "valore_bilanci": "Valore nascosto con i bilanci",
}
MIN_VOCI_BILANCIO = 3                # con meno ingredienti il titolo non ha un punteggio di bilancio
INGREDIENTI = sorted({i for p in PUNTEGGI.values() for i in p})
SCELTI = 20                          # quanti titoli mostra la classifica per area
GRANDE_MOVIMENTO = 0.20
FASCE = 5
STOP = 0.15                          # uscita se il titolo scende del 15% dal massimo dopo l'acquisto


def caratteristiche(df: pd.DataFrame) -> pd.DataFrame:
    """Ingredienti dei punteggi di un titolo, con i soli dati disponibili alla chiusura."""
    h, l, c, v = (df[x] for x in ["high", "low", "close", "volume"])
    f = pd.DataFrame(index=df.index)
    f["mom_12m"] = c.shift(21) / c.shift(252) - 1
    f["mom_6m"] = c.shift(21) / c.shift(126) - 1
    f["vicino_massimo"] = c / c.rolling(252).max()
    f["volumi"] = v.rolling(20).mean() / v.rolling(120).mean().replace(0, np.nan)
    pressione = (((c - l) - (h - c)) / (h - l).replace(0, np.nan)).fillna(0) * v
    f["flusso"] = pressione.rolling(60).sum() / v.rolling(60).sum().replace(0, np.nan)
    f["da_massimo_2a"] = c / c.rolling(504, min_periods=252).max()
    f["movimento_6m"] = (c / c.shift(126) - 1).abs()
    rendimenti = c.pct_change()
    f["oscillazione"] = rendimenti.rolling(120).std()
    f["compressione"] = rendimenti.rolling(20).std() / f["oscillazione"].replace(0, np.nan)
    f["sotto_media200"] = c < c.rolling(200).mean()
    return f


def assegna(tabella: pd.DataFrame) -> pd.DataFrame:
    """Aggiunge i punteggi, confrontando i titoli negoziabili della stessa area e data."""
    gruppi = [tabella["area"], tabella["data"]]
    completi = tabella["valido"] & tabella[INGREDIENTI].notna().all(axis=1)
    ranghi = {i: tabella[i].where(completi).groupby(gruppi).rank(pct=True) for i in INGREDIENTI}
    for nome, ingredienti in PUNTEGGI.items():
        media = sum(ranghi[i] if verso > 0 else 1 - ranghi[i] for i, verso in ingredienti.items())
        # Posizione finale: 100 = il migliore dell'area.
        tabella[nome] = media.groupby(gruppi).rank(pct=True) * 100
        tabella[f"posto_{nome}"] = media.groupby(gruppi).rank(ascending=False, method="first")
    return tabella


def assegna_bilanci(tabella: pd.DataFrame) -> pd.DataFrame:
    """Aggiunge "bilanci" (media dei ranghi di bilancio) e "valore_bilanci" (metà prezzi, metà bilanci)."""
    gruppi = [tabella["area"], tabella["data"]]
    voci = tabella[list(INGREDIENTI_BILANCIO)].where(tabella["valore"].notna())
    ranghi = voci.groupby(gruppi).rank(pct=True)
    for i, verso in INGREDIENTI_BILANCIO.items():
        if verso < 0:
            ranghi[i] = 1 - ranghi[i]
    media = ranghi.mean(axis=1).where(ranghi.notna().sum(axis=1) >= MIN_VOCI_BILANCIO)
    tabella["bilanci"] = media.groupby(gruppi).rank(pct=True) * 100
    tabella["valore_bilanci"] = (tabella["valore"] + tabella["bilanci"]).groupby(gruppi).rank(pct=True) * 100
    # Confronto alla pari: anche "valore" si classifica solo fra i titoli che hanno i bilanci.
    for nome in ["valore", "bilanci", "valore_bilanci"]:
        punti = tabella[nome].where(tabella["bilanci"].notna())
        tabella[f"posto_{nome}"] = punti.groupby(gruppi).rank(ascending=False, method="first")
    return tabella


def tabella_mensile(
    prezzi: Dict[str, pd.DataFrame], universo: pd.DataFrame, bilanci: Optional[Dict[str, pd.DataFrame]] = None
) -> pd.DataFrame:
    """Una riga per titolo e mese (prima seduta dell'area), con ingredienti e rendimenti futuri."""
    info = universo.set_index("ticker")
    pezzi = []
    for ticker, df in prezzi.items():
        if len(df) > STORIA_MINIMA:
            t = pd.concat([caratteristiche(df), base_titolo(ticker, df, info)], axis=1)
            t["uscita_3m"] = con_stop(df, ORIZZONTI["3m"])
            if bilanci and ticker in bilanci:
                finanziario = info.at[ticker, "settore"] == "Financials"
                t = t.join(ingredienti(df, bilanci[ticker], finanziario))
            pezzi.append(t.rename_axis("data").reset_index())
    tutto = pd.concat(pezzi, ignore_index=True)
    # Prima seduta "vera" del mese: almeno metà dei titoli dell'area ha un prezzo.
    conteggi = tutto.groupby(["area", "data"]).size().rename("n").reset_index()
    conteggi = conteggi[conteggi["n"] >= conteggi.groupby("area")["n"].transform("max") / 2]
    mese = conteggi["data"].dt.to_period("M")
    prime = conteggi.loc[conteggi.groupby(["area", mese])["data"].idxmin(), ["area", "data"]]
    return assegna(aggiungi_extra(tutto.merge(prime, on=["area", "data"])))


def con_stop(df: pd.DataFrame, h: int) -> np.ndarray:
    """
    Rendimento a h sedute con l'uscita anticipata: si vende all'apertura successiva alla
    prima chiusura sotto il massimo raggiunto dall'acquisto meno STOP.
    """
    o, c = df["open"].to_numpy(), df["close"].to_numpy()
    n = len(c)
    esito = np.full(n, np.nan)
    inizio = np.arange(n - h) if n > h else np.array([], dtype=int)
    if not len(inizio):
        return esito
    ingresso = o[inizio + 1]
    massimo, uscita = ingresso.copy(), np.full(len(inizio), np.nan)
    for k in range(1, h):
        chiusura = c[inizio + k]
        massimo = np.maximum(massimo, chiusura)
        scatta = np.isnan(uscita) & (chiusura < massimo * (1 - STOP))
        uscita[scatta] = o[inizio + k + 1][scatta]
    uscita = np.where(np.isnan(uscita), c[inizio + h], uscita)
    esito[inizio] = uscita / ingresso - 1
    return esito


def _frequenze(gruppo: pd.DataFrame) -> dict:
    """Con quale frequenza, in passato, i titoli di questo gruppo si sono mossi così."""
    esito = {"casi": int(len(gruppo))}
    for o in ORIZZONTI:
        r = gruppo[f"r_{o}"].dropna()
        esito[f"sale_{o}"] = float((r > 0).mean())
    r = gruppo["r_3m"].dropna()
    esito["balzo_3m"] = float((r >= GRANDE_MOVIMENTO).mean())
    esito["crollo_3m"] = float((r <= -GRANDE_MOVIMENTO).mean())
    return esito


def fascia(punteggio: pd.Series) -> pd.Series:
    """Da 1 (peggiori) a FASCE (migliori)."""
    return np.ceil(punteggio / 100 * FASCE).clip(1, FASCE)


def _errore(prove: pd.DataFrame, previste: pd.Series, soglia: float) -> float:
    """Errore quadratico delle probabilità (Brier): più basso è meglio."""
    return float((((prove["r_3m"] >= soglia).astype(float) - previste) ** 2).mean())


def valuta(tabella: pd.DataFrame, nomi: Iterable[str] = tuple(PUNTEGGI)) -> dict:
    """Prova storica dei punteggi: primi SCELTI titoli contro la media dell'area, e probabilità."""
    validi = tabella[tabella[list(nomi)].notna().all(axis=1)]
    date = np.sort(validi["data"].unique())
    taglio = pd.Timestamp(date[int(len(date) * QUOTA_SVILUPPO)])
    righe, probabilita, medie, verifica, uscite = [], {}, {}, [], []
    for area, blocco in validi.groupby("area"):
        medie[area] = _frequenze(blocco)
        # Mesi in meno a cavallo del taglio, perché i tre mesi dopo non entrino nel controllo.
        prima = blocco[blocco["data"] < taglio - pd.DateOffset(months=3)]
        dopo = blocco[(blocco["data"] >= taglio) & blocco["r_3m"].notna()]
        for p in nomi:
            scelti = blocco[blocco[f"posto_{p}"] <= SCELTI]
            for o in ORIZZONTI:
                righe.append({
                    "punteggio": p, "nome": NOMI[p], "area": area, "orizzonte": o,
                    "sviluppo": misura(scelti[scelti["data"].isin(prima["data"])], o, 1),
                    "controllo": misura(scelti[scelti["data"] >= taglio], o, 1),
                })
            probabilita[f"{area}|{p}"] = {
                str(int(k)): _frequenze(g) for k, g in blocco.groupby(fascia(blocco[p]))}
            for evento, soglia in {"sale": 1e-12, "balzo": GRANDE_MOVIMENTO}.items():
                storico = prima.dropna(subset=["r_3m"])
                accade = storico["r_3m"] >= soglia
                per_fascia = accade.groupby(fascia(storico[p])).mean()
                verifica.append({
                    "area": area, "punteggio": p, "evento": evento,
                    "errore": _errore(dopo, fascia(dopo[p]).map(per_fascia), soglia),
                    "errore_media": _errore(dopo, pd.Series(accade.mean(), index=dopo.index), soglia),
                })
            completi = scelti.dropna(subset=["r_3m", "uscita_3m"])
            uscite.append({"area": area, "punteggio": p, **{
                chiave: {
                    "medio": float(completi[col].mean()),
                    "peggiori_5": float(completi[col].quantile(0.05)),
                    "perde_20": float((completi[col] <= -0.20).mean()),
                } for chiave, col in {"tieni": "r_3m", "stop": "uscita_3m"}.items()}})
    giudica(righe, MIN_EVENTI)
    return {
        "dal": str(pd.Timestamp(date[0]).date()), "al": str(pd.Timestamp(date[-1]).date()),
        "controllo_dal": str(taglio.date()), "costo": COSTO, "scelti": SCELTI,
        "risultati": righe, "probabilita": probabilita, "medie": medie,
        "verifica_probabilita": verifica, "uscite": uscite,
    }


def classifica(prezzi: Dict[str, pd.DataFrame], universo: pd.DataFrame) -> list:
    """Punteggi di oggi: una riga per titolo, con l'ultima chiusura disponibile di ciascuno."""
    info = universo.set_index("ticker")
    righe = []
    for ticker, df in prezzi.items():
        if len(df) > STORIA_MINIMA:
            r = pd.concat([caratteristiche(df), base_titolo(ticker, df, info)], axis=1).iloc[-1].copy()
            massimo_3m = df["close"].iloc[-ORIZZONTI["3m"]:].max()
            r["seduta"], r["dal_massimo_3m"] = df.index[-1], df["close"].iloc[-1] / massimo_3m - 1
            righe.append(r)
    oggi = pd.DataFrame(righe).reset_index(drop=True)
    oggi["valido"] = oggi["valido"].astype(bool)
    oggi[INGREDIENTI] = oggi[INGREDIENTI].astype(float)
    # Le borse hanno festivi diversi: si confrontano le ultime chiusure, ma non quelle ferme da giorni.
    ultima = oggi.groupby("area")["seduta"].transform("max")
    oggi = oggi[ultima - oggi["seduta"] <= pd.Timedelta(days=7)].copy()
    oggi["data"] = oggi.groupby("area")["seduta"].transform("max")
    oggi = assegna(oggi)
    oggi = oggi[oggi["spinta"].notna()].sort_values(["area", "ticker"])
    nomi = info["nome"].fillna("")
    return [{
        "ticker": r["ticker"], "nome": nomi[r["ticker"]], "area": r["area"],
        "seduta": str(r["seduta"].date()),
        **{p: round(float(r[p]), 1) for p in PUNTEGGI},
        **{f"posto_{p}": int(r[f"posto_{p}"]) for p in PUNTEGGI},
        "sotto_media200": bool(r["sotto_media200"]),
        "dal_massimo_3m": round(float(r["dal_massimo_3m"]), 4),
    } for _, r in oggi.iterrows()]
