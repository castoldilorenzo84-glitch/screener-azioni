"""
prezzi.py — Scarico dei prezzi giornalieri.

Ogni fonte è una classe con il metodo `scarica(ticker, anni)`, che ritorna un
DataFrame con indice data e colonne open, high, low, close, volume (prezzi
rettificati per dividendi e frazionamenti). Per aggiungere valute, cripto o un
altro fornitore basta scrivere un'altra classe con lo stesso metodo.
"""

import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Iterable, List, Protocol, Tuple

import numpy as np
import pandas as pd
import requests

COLONNE = ["open", "high", "low", "close", "volume"]
PER_BILANCI = ["chiusura", "frazionamento"]      # facoltative: servono solo a bilanci.py


class Fonte(Protocol):
    def scarica(self, ticker: str, anni: int) -> pd.DataFrame: ...


class ErroreFonte(Exception):
    """La fonte non ha dato prezzi utilizzabili per questo ticker."""


class Yahoo:
    """Prezzi giornalieri da Yahoo Finance: gratis e senza chiave, ma non ufficiale."""

    URL = "https://query1.finance.yahoo.com/v8/finance/chart/"
    TENTATIVI = 4

    def __init__(self, pausa: float = 2.0):
        self.pausa = pausa
        self.sessione = requests.Session()
        self.sessione.headers["User-Agent"] = "Mozilla/5.0"

    def scarica(self, ticker: str, anni: int) -> pd.DataFrame:
        parametri = {"range": f"{anni}y", "interval": "1d", "events": "div,splits"}
        errore = "nessuna risposta"
        for tentativo in range(self.TENTATIVI):
            if tentativo:
                time.sleep(self.pausa * 2 ** tentativo)
            try:
                r = self.sessione.get(self.URL + ticker, params=parametri, timeout=30)
            except requests.RequestException as e:
                errore = type(e).__name__
                continue
            if r.status_code == 200:
                return leggi_yahoo(r.json(), time.time())
            errore = f"HTTP {r.status_code}"
            if r.status_code not in (429, 500, 502, 503, 504):
                break
        raise ErroreFonte(errore)


def leggi_yahoo(risposta: dict, adesso: float) -> pd.DataFrame:
    """Trasforma la risposta di Yahoo in prezzi rettificati, senza la seduta in corso."""
    risultati = (risposta.get("chart") or {}).get("result") or []
    if not risultati or not risultati[0].get("timestamp"):
        raise ErroreFonte("nessun prezzo")
    dati = risultati[0]
    meta = dati["meta"]
    quote = dati["indicators"]["quote"][0]
    rettificati = dati["indicators"].get("adjclose", [{}])[0].get("adjclose") or quote["close"]

    momenti = pd.to_datetime(np.array(dati["timestamp"]) + meta.get("gmtoffset", 0), unit="s")
    df = pd.DataFrame({c: quote[c] for c in COLONNE}, index=momenti.normalize(), dtype=float)
    fattore = pd.Series(rettificati, index=df.index, dtype=float) / df["close"]
    # Ai bilanci serve la chiusura non rettificata per i dividendi.
    df["chiusura"] = df["close"]
    df["frazionamento"] = 1.0
    for s in (dati.get("events", {}).get("splits") or {}).values():
        giorno = pd.Timestamp(s["date"] + meta.get("gmtoffset", 0), unit="s").normalize()
        if giorno in df.index and s["denominator"] and s["numerator"]:
            df.loc[giorno, "frazionamento"] = s["numerator"] / s["denominator"]
    for c in ["open", "high", "low", "close"]:
        df[c] = df[c] * fattore

    # A mercato aperto l'ultima riga è una seduta incompleta; nei festivi a volte Yahoo
    # aggiunge una riga che non è una seduta. Entrambe darebbero segnali falsi.
    chiusura = meta.get("currentTradingPeriod", {}).get("regular", {}).get("end")
    if chiusura:
        ultima = pd.Timestamp(chiusura + meta.get("gmtoffset", 0), unit="s").normalize()
        df = df[df.index < ultima] if adesso < chiusura else df[df.index <= ultima]
    return pulisci(df)


def pulisci(df: pd.DataFrame) -> pd.DataFrame:
    """Toglie righe vuote, doppioni e i picchi di un solo giorno dovuti a errori della fonte."""
    df = df.dropna(subset=["open", "high", "low", "close"])
    df = df[(df[["open", "high", "low", "close"]] > 0).all(axis=1)]
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df["volume"] = df["volume"].fillna(0)
    prima = df["close"] / df["close"].shift(1)
    dopo = df["close"].shift(-1) / df["close"]
    picco = ((prima > 2.5) & (dopo < 0.45)) | ((prima < 0.4) & (dopo > 2.2))
    df = df[~picco].copy()
    if df.empty:
        raise ErroreFonte("nessun prezzo valido")
    # Alcune fonti danno massimi e minimi che non contengono apertura e chiusura.
    df["high"] = df[["open", "high", "close"]].max(axis=1)
    df["low"] = df[["open", "low", "close"]].min(axis=1)
    return df[COLONNE + [c for c in PER_BILANCI if c in df]]


def scarica_tutti(
    fonte: Fonte, tickers: Iterable[str], anni: int, paralleli: int = 4
) -> Tuple[Dict[str, pd.DataFrame], Dict[str, str]]:
    """Scarica tutti i ticker. Ritorna i prezzi e, a parte, gli errori per ticker."""
    lista: List[str] = list(tickers)

    def uno(t: str):
        try:
            return t, fonte.scarica(t, anni), None
        except ErroreFonte as e:
            return t, None, str(e)

    prezzi, errori = {}, {}
    with ThreadPoolExecutor(paralleli) as pool:
        for t, df, errore in pool.map(uno, lista):
            if errore is None:
                prezzi[t] = df
            else:
                errori[t] = errore
    return prezzi, errori


def salva(prezzi: Dict[str, pd.DataFrame], percorso: str) -> None:
    pd.concat(prezzi, names=["ticker", "data"]).to_parquet(percorso)


def carica(percorso: str) -> Dict[str, pd.DataFrame]:
    tutto = pd.read_parquet(percorso)
    return {t: g.droplevel("ticker") for t, g in tutto.groupby(level="ticker", sort=False)}
