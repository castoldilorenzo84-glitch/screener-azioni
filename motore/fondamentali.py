"""
fondamentali.py — Dati di bilancio di oggi per l'app: utile, debito, ROE, margine, dividendo.

Usa le serie storiche dei bilanci di Yahoo, che rispondono anche quando la pagina
riassuntiva (.info di yfinance) rifiuta le richieste. Qui non ci sono prezzi: P/E,
capitalizzazione e rendimento da dividendo li calcola l'app con il prezzo del momento.
"""

import html
import math
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Iterable, Optional, Tuple

import pandas as pd
import requests

CAMPI = ["nome", "eps", "azioni_M", "dividendo", "roe", "de_ratio", "gross_margin", "valuta", "al"]
UTILE = "NetIncomeFromContinuingOperationNetMinorityInterest"     # senza le attività cedute, come il P/E di Yahoo
VOCI = [UTILE, "NetIncomeCommonStockholders", "OperatingRevenue", "GrossProfit", "StockholdersEquity",
        "TotalDebt", "OrdinarySharesNumber"]
# Yahoo conta le azioni nella classe A: una A vale 1500 B.
AZIONI_PER_CLASSE = {"BRK-B": 1500}
MAX_ETA = 450                        # giorni: un bilancio più vecchio non si usa


class ErroreFondamentali(Exception):
    """Nessun bilancio utilizzabile per questo ticker."""


class Yahoo:
    BILANCI = "https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/"
    PREZZI = "https://query1.finance.yahoo.com/v8/finance/chart/"
    TENTATIVI = 3

    def __init__(self, pausa: float = 1.5):
        self.pausa = pausa
        self.sessione = requests.Session()
        self.sessione.headers["User-Agent"] = "Mozilla/5.0"
        self._cambi: Dict[str, float] = {}

    def _leggi(self, url: str, parametri: dict) -> dict:
        errore = "nessuna risposta"
        for tentativo in range(self.TENTATIVI):
            if tentativo:
                time.sleep(self.pausa * 2 ** tentativo)
            try:
                r = self.sessione.get(url, params=parametri, timeout=20)
            except requests.RequestException as e:
                errore = type(e).__name__
                continue
            if r.status_code == 200:
                return r.json()
            errore = f"HTTP {r.status_code}"
            if r.status_code not in (429, 500, 502, 503, 504):
                break
        raise ErroreFondamentali(errore)

    def _grafico(self, ticker: str) -> dict:
        r = self._leggi(self.PREZZI + ticker, {"range": "1y", "interval": "1mo", "events": "div,splits"})
        risultati = (r.get("chart") or {}).get("result") or []
        if not risultati:
            raise ErroreFondamentali("ticker sconosciuto")
        return risultati[0]

    def cambio(self, da: str, a: str) -> float:
        """Quante unità di `a` vale una unità di `da`."""
        if da == a:
            return 1.0
        coppia = f"{da}{a}=X"
        if coppia not in self._cambi:
            valore = self._grafico(coppia)["meta"].get("regularMarketPrice")
            if not valore:
                raise ErroreFondamentali(f"manca il cambio {coppia}")
            self._cambi[coppia] = float(valore)
        return self._cambi[coppia]

    def scarica(self, ticker: str) -> dict:
        adesso = int(time.time())
        tipi = [p + v for v in VOCI for p in ("annual", "quarterly", "trailing")]
        serie = self._leggi(self.BILANCI + ticker, {
            "symbol": ticker, "type": ",".join(tipi), "period1": adesso - 900 * 86400, "period2": adesso})
        dati = calcola(leggi_serie(serie), self._grafico(ticker), self.cambio, pd.Timestamp(adesso, unit="s"))
        classe = AZIONI_PER_CLASSE.get(ticker)
        if classe and dati["azioni_M"]:
            dati["azioni_M"] *= classe
            dati["eps"] = dati["eps"] and dati["eps"] / classe
        return dati


def leggi_serie(risposta: dict) -> Dict[str, Tuple[pd.Timestamp, str, float]]:
    """Ultimo valore di ogni voce: data del bilancio, valuta, importo."""
    ultimi = {}
    for x in (risposta.get("timeseries") or {}).get("result") or []:
        tipo = x["meta"]["type"][0]
        valori = [v for v in x.get(tipo) or [] if v and v.get("reportedValue")]
        if valori:
            v = max(valori, key=lambda v: v["asOfDate"])
            ultimi[tipo] = (pd.Timestamp(v["asOfDate"]), v.get("currencyCode"), float(v["reportedValue"]["raw"]))
    return ultimi


def calcola(voci: dict, grafico: dict, cambio, oggi: pd.Timestamp) -> dict:
    """I rapporti di bilancio. `eps` e `dividendo` sono nella valuta in cui è quotato il titolo."""
    def ultimo(nome, periodi):
        trovati = [voci[p + nome] for p in periodi if p + nome in voci]
        trovati = [v for v in trovati if (oggi - v[0]).days <= MAX_ETA]
        return max(trovati, key=lambda v: v[0]) if trovati else None

    flusso = lambda nome: ultimo(nome, ("trailing", "annual"))
    saldo = lambda nome: ultimo(nome, ("quarterly", "annual"))
    utile = flusso(UTILE) or flusso("NetIncomeCommonStockholders")
    ricavi, lordo = flusso("OperatingRevenue"), flusso("GrossProfit")
    capitale, debito, azioni = saldo("StockholdersEquity"), saldo("TotalDebt"), saldo("OrdinarySharesNumber")
    # Alcune aziende nei trimestri intermedi pubblicano solo una parte del debito.
    annuale = ultimo("TotalDebt", ("annual",))
    if debito and annuale and debito[1] == annuale[1] and debito[2] < annuale[2] / 4:
        debito = annuale
    if not utile and not capitale:
        raise ErroreFondamentali("nessun bilancio recente")

    valuta = grafico["meta"].get("currency") or ""
    # Londra quota in pence: i bilanci e la capitalizzazione restano in sterline.
    principale, unita = ("GBP", 100) if valuta == "GBp" else (valuta, 1)
    eventi = grafico.get("events") or {}
    dati = dict.fromkeys(CAMPI)
    dati.update(nome=html.unescape(grafico["meta"].get("longName") or grafico["meta"].get("shortName") or "") or None,
                valuta=valuta, al=str(max(v[0] for v in (utile, capitale) if v).date()))
    if azioni and azioni[2] > 0:
        numero = azioni[2]
        for s in (eventi.get("splits") or {}).values():
            if pd.Timestamp(s["date"], unit="s") > azioni[0] and s.get("numerator") and s.get("denominator"):
                numero *= s["numerator"] / s["denominator"]
        dati["azioni_M"] = numero / 1e6
        if utile:
            dati["eps"] = utile[2] * cambio(utile[1], principale) * unita / numero
    dati["dividendo"] = float(sum(d["amount"] for d in (eventi.get("dividends") or {}).values()))
    if capitale and capitale[2] > 0:
        if utile and utile[1] == capitale[1]:
            dati["roe"] = utile[2] / capitale[2]
        if debito and debito[1] == capitale[1]:
            dati["de_ratio"] = debito[2] / capitale[2]
    if lordo and ricavi and ricavi[2] > 0 and lordo[0] == ricavi[0]:
        dati["gross_margin"] = lordo[2] / ricavi[2]
    return {c: float(f"{v:.6g}") if isinstance(v, float) and math.isfinite(v) else (None if isinstance(v, float) else v)
            for c, v in dati.items()}


def scarica_tutti(fonte: Yahoo, tickers: Iterable[str], paralleli: int = 6) -> Tuple[Dict[str, dict], Dict[str, str]]:
    """Ritorna i dati e, a parte, gli errori per ticker."""
    def uno(t: str):
        try:
            return t, fonte.scarica(t), None
        except ErroreFondamentali as e:
            return t, None, str(e)

    dati, errori = {}, {}
    with ThreadPoolExecutor(paralleli) as pool:
        for t, d, errore in pool.map(uno, dict.fromkeys(tickers)):
            if errore is None:
                dati[t] = d
            else:
                errori[t] = errore
    return dati, errori


def con_prezzo(dati: Optional[dict], prezzo: Optional[float]) -> dict:
    """Aggiunge ciò che dipende dal prezzo di oggi. P/E vuoto se l'azienda è in perdita."""
    dati = dati or dict.fromkeys(CAMPI)
    prezzo = float(prezzo) if prezzo is not None and prezzo == prezzo and prezzo > 0 else None
    eps, azioni, dividendo = dati["eps"], dati["azioni_M"], dati["dividendo"]
    unita = 100 if dati["valuta"] == "GBp" else 1
    return {
        "pe": prezzo / eps if prezzo and eps and eps > 0 else None,
        "mktcap_M": prezzo * azioni / unita if prezzo and azioni else None,
        "div_yield": dividendo / prezzo if prezzo and dividendo is not None else None,
        "roe": dati["roe"], "de_ratio": dati["de_ratio"], "gross_margin": dati["gross_margin"],
    }
