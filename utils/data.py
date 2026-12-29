"""
data.py — Fetching dati da yfinance (Universe) e FMP (Watchlist)
Usa st.cache_data per evitare chiamate ripetute e rispettare i limiti API.
"""

import yfinance as yf
import pandas as pd
import numpy as np
import requests
import streamlit as st
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Optional, Dict, List, Tuple
import json
import time
from pathlib import Path
from io import StringIO

from motore import fondamentali
from utils.config import TICKER_MAP, settore_standard
from utils.segreti import leggi_segreto

FMP_BASE = "https://financialmodelingprep.com/stable"
MAX_DIVIDENDI = 40       # distribuzioni mostrate: dieci anni se trimestrali
FMP_PAUSA = 3600          # secondi di pausa quando la chiave è rifiutata o il limite è finito
_fmp_fermo_fino = 0.0
PAUSE_RIPROVA = (2,)    # secondi di attesa prima di richiedere i titoli rimasti vuoti
MAX_RIPROVE = 15          # oltre, il rifiuto è generale e insistere non serve

# ══════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════

def get_fmp_key() -> str:
    chiave = leggi_segreto("FMP_API_KEY")
    return "" if chiave == "la_tua_api_key_fmp_qui" else chiave


def fmp_get(endpoint: str, params: dict = None) -> Optional[dict]:
    """Chiamata GET a FMP con gestione errori."""
    global _fmp_fermo_fino
    key = get_fmp_key()
    if not key or time.time() < _fmp_fermo_fino:
        return None
    p = {**(params or {}), "apikey": key}
    try:
        r = requests.get(f"{FMP_BASE}/{endpoint}", params=p, timeout=15)
        if r.status_code == 200:
            return r.json()
        if r.status_code in (401, 403, 429):
            _fmp_fermo_fino = time.time() + FMP_PAUSA
        return None
    except Exception:
        return None


def _primo(risposta) -> dict:
    """FMP risponde con una lista: ne prende il primo elemento, o un dizionario vuoto."""
    if isinstance(risposta, list) and risposta and isinstance(risposta[0], dict):
        return risposta[0]
    return {}


# ══════════════════════════════════════════════
# LISTE TICKER INDICI
# ══════════════════════════════════════════════

@st.cache_data(ttl=86400, show_spinner=False)
def get_sp500_tickers() -> pd.DataFrame:
    """Scarica S&P 500 da Wikipedia con fallback hardcoded robusto."""
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    try:
        resp = requests.get(
            "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
            headers=headers, timeout=20
        )
        tables = pd.read_html(StringIO(resp.text))
        for table in tables:
            sym_col = None
            for c in table.columns:
                if str(c).lower() in ["symbol", "ticker", "ticker symbol"]:
                    sym_col = c
                    break
            if sym_col is None:
                continue
            name_col = next((c for c in table.columns if any(k in str(c).lower() for k in ["security","name","company"])), None)
            sec_col  = next((c for c in table.columns if "sector" in str(c).lower()), None)
            tickers = table[sym_col].astype(str).str.replace(".", "-", regex=False).str.strip()
            mask = tickers.str.match(r'^[A-Z\-]{1,6}$')
            if mask.sum() < 100:
                continue
            result = pd.DataFrame()
            result["ticker"]  = tickers[mask].values
            result["nome"]    = table.loc[mask, name_col].astype(str).str.strip().values if name_col else tickers[mask].values
            result["settore"] = table.loc[mask, sec_col].astype(str).str.strip().values if sec_col else "N/A"
            if len(result) >= 100:
                return result.reset_index(drop=True)
    except Exception:
        pass
    # Fallback hardcoded top 100 S&P 500
    data = [
        ("AAPL","Apple Inc.","Technology"),("MSFT","Microsoft","Technology"),
        ("NVDA","NVIDIA","Technology"),("AMZN","Amazon","Consumer Discretionary"),
        ("GOOGL","Alphabet A","Technology"),("META","Meta Platforms","Technology"),
        ("TSLA","Tesla","Consumer Discretionary"),("BRK-B","Berkshire Hathaway","Financials"),
        ("LLY","Eli Lilly","Healthcare"),("JPM","JPMorgan Chase","Financials"),
        ("V","Visa","Financials"),("UNH","UnitedHealth","Healthcare"),
        ("XOM","Exxon Mobil","Energy"),("MA","Mastercard","Financials"),
        ("AVGO","Broadcom","Technology"),("PG","Procter & Gamble","Consumer Staples"),
        ("JNJ","Johnson & Johnson","Healthcare"),("HD","Home Depot","Consumer Discretionary"),
        ("MRK","Merck","Healthcare"),("COST","Costco","Consumer Staples"),
        ("ABBV","AbbVie","Healthcare"),("CVX","Chevron","Energy"),
        ("CRM","Salesforce","Technology"),("BAC","Bank of America","Financials"),
        ("KO","Coca-Cola","Consumer Staples"),("NFLX","Netflix","Communication"),
        ("PEP","PepsiCo","Consumer Staples"),("TMO","Thermo Fisher","Healthcare"),
        ("ORCL","Oracle","Technology"),("ACN","Accenture","Technology"),
        ("WMT","Walmart","Consumer Staples"),("MCD","McDonald's","Consumer Discretionary"),
        ("CSCO","Cisco","Technology"),("ABT","Abbott Labs","Healthcare"),
        ("DHR","Danaher","Healthcare"),("NKE","Nike","Consumer Discretionary"),
        ("TXN","Texas Instruments","Technology"),("ADBE","Adobe","Technology"),
        ("LIN","Linde","Materials"),("NEE","NextEra Energy","Utilities"),
        ("PM","Philip Morris","Consumer Staples"),("RTX","RTX Corp","Industrials"),
        ("QCOM","Qualcomm","Technology"),("BMY","Bristol-Myers","Healthcare"),
        ("IBM","IBM","Technology"),("HON","Honeywell","Industrials"),
        ("AMGN","Amgen","Healthcare"),("LOW","Lowe's","Consumer Discretionary"),
        ("UNP","Union Pacific","Industrials"),("CAT","Caterpillar","Industrials"),
        ("SPGI","S&P Global","Financials"),("GE","GE Aerospace","Industrials"),
        ("INTU","Intuit","Technology"),("AXP","American Express","Financials"),
        ("AMAT","Applied Materials","Technology"),("GS","Goldman Sachs","Financials"),
        ("SYK","Stryker","Healthcare"),("MS","Morgan Stanley","Financials"),
        ("ISRG","Intuitive Surgical","Healthcare"),("BLK","BlackRock","Financials"),
        ("T","AT&T","Communication"),("MDT","Medtronic","Healthcare"),
        ("BKNG","Booking Holdings","Consumer Discretionary"),("ADP","ADP","Technology"),
        ("MU","Micron Technology","Technology"),("VRTX","Vertex Pharma","Healthcare"),
        ("ETN","Eaton","Industrials"),("GILD","Gilead Sciences","Healthcare"),
        ("LRCX","Lam Research","Technology"),("ADI","Analog Devices","Technology"),
        ("MMC","Marsh McLennan","Financials"),("PLD","Prologis","Real Estate"),
        ("REGN","Regeneron","Healthcare"),("CI","Cigna","Healthcare"),
        ("TJX","TJX Companies","Consumer Discretionary"),("SHW","Sherwin-Williams","Materials"),
        ("KLAC","KLA Corp","Technology"),("BSX","Boston Scientific","Healthcare"),
        ("PGR","Progressive","Financials"),("SO","Southern Company","Utilities"),
        ("CB","Chubb","Financials"),("SNPS","Synopsys","Technology"),
        ("CDNS","Cadence Design","Technology"),("DUK","Duke Energy","Utilities"),
        ("ITW","Illinois Tool Works","Industrials"),("WM","Waste Management","Industrials"),
        ("CME","CME Group","Financials"),("EOG","EOG Resources","Energy"),
        ("MCO","Moody's","Financials"),("ZTS","Zoetis","Healthcare"),
        ("CVS","CVS Health","Healthcare"),("USB","US Bancorp","Financials"),
        ("TGT","Target","Consumer Discretionary"),("EMR","Emerson Electric","Industrials"),
        ("NOC","Northrop Grumman","Industrials"),("AON","Aon","Financials"),
        ("FDX","FedEx","Industrials"),("PNC","PNC Financial","Financials"),
        ("MMM","3M","Industrials"),("FCX","Freeport-McMoRan","Materials"),
    ]
    return pd.DataFrame(data, columns=["ticker", "nome", "settore"])


@st.cache_data(ttl=86400, show_spinner=False)
def get_nasdaq100_tickers() -> pd.DataFrame:
    """Scarica Nasdaq 100 da Wikipedia con fallback hardcoded robusto."""
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    try:
        resp = requests.get(
            "https://en.wikipedia.org/wiki/List_of_NASDAQ-100_companies",
            headers=headers, timeout=20
        )
        tables = pd.read_html(StringIO(resp.text))
        for table in tables:
            sym_col = next((c for c in table.columns if str(c).lower() in ["ticker","symbol","ticker symbol"]), None)
            if sym_col is None:
                continue
            name_col = next((c for c in table.columns if any(k in str(c).lower() for k in ["company","name"])), None)
            sec_col  = next((c for c in table.columns if "sector" in str(c).lower() or "industry" in str(c).lower()), None)
            tickers = table[sym_col].astype(str).str.strip()
            mask = tickers.str.match(r'^[A-Z\-]{1,6}$')
            if mask.sum() < 80:
                continue
            result = pd.DataFrame()
            result["ticker"]  = tickers[mask].values
            result["nome"]    = table.loc[mask, name_col].astype(str).str.strip().values if name_col else tickers[mask].values
            result["settore"] = table.loc[mask, sec_col].astype(str).str.strip().values if sec_col else "Technology"
            if len(result) >= 80:
                return result.reset_index(drop=True)
    except Exception:
        pass
    # Fallback hardcoded Nasdaq 100
    data = [
        ("AAPL","Apple","Technology"),("MSFT","Microsoft","Technology"),
        ("NVDA","NVIDIA","Technology"),("AMZN","Amazon","Consumer Disc."),
        ("META","Meta","Technology"),("GOOGL","Alphabet A","Technology"),
        ("GOOG","Alphabet C","Technology"),("TSLA","Tesla","Consumer Disc."),
        ("AVGO","Broadcom","Technology"),("COST","Costco","Consumer Staples"),
        ("NFLX","Netflix","Communication"),("ASML","ASML Holding","Technology"),
        ("AZN","AstraZeneca","Healthcare"),("TMUS","T-Mobile","Communication"),
        ("AMD","AMD","Technology"),("INTU","Intuit","Technology"),
        ("QCOM","Qualcomm","Technology"),("AMAT","Applied Materials","Technology"),
        ("ISRG","Intuitive Surgical","Healthcare"),("TXN","Texas Instruments","Technology"),
        ("BKNG","Booking Holdings","Consumer Disc."),("AMGN","Amgen","Healthcare"),
        ("MU","Micron","Technology"),("LRCX","Lam Research","Technology"),
        ("KLAC","KLA Corp","Technology"),("ADI","Analog Devices","Technology"),
        ("PANW","Palo Alto Networks","Technology"),("SNPS","Synopsys","Technology"),
        ("CDNS","Cadence Design","Technology"),("REGN","Regeneron","Healthcare"),
        ("MELI","MercadoLibre","Consumer Disc."),("CRWD","CrowdStrike","Technology"),
        ("FTNT","Fortinet","Technology"),("MNST","Monster Beverage","Consumer Staples"),
        ("CTAS","Cintas","Industrials"),("ADSK","Autodesk","Technology"),
        ("MRVL","Marvell Tech","Technology"),("CSX","CSX Corp","Industrials"),
        ("PAYX","Paychex","Technology"),("ORLY","O'Reilly Auto","Consumer Disc."),
        ("PCAR","PACCAR","Industrials"),("ROST","Ross Stores","Consumer Disc."),
        ("CPRT","Copart","Industrials"),("AEP","AEP","Utilities"),
        ("IDXX","IDEXX Labs","Healthcare"),("ODFL","Old Dominion","Industrials"),
        ("FAST","Fastenal","Industrials"),("KDP","Keurig Dr Pepper","Consumer Staples"),
        ("EA","Electronic Arts","Communication"),("VRSK","Verisk Analytics","Industrials"),
        ("EXC","Exelon","Utilities"),("DXCM","DexCom","Healthcare"),
        ("GEHC","GE HealthCare","Healthcare"),("XEL","Xcel Energy","Utilities"),
        ("KHC","Kraft Heinz","Consumer Staples"),("CTSH","Cognizant","Technology"),
        ("LULU","Lululemon","Consumer Disc."),("ON","ON Semiconductor","Technology"),
        ("BIIB","Biogen","Healthcare"),("SBUX","Starbucks","Consumer Disc."),
        ("ILMN","Illumina","Healthcare"),("FANG","Diamondback Energy","Energy"),
        ("CDW","CDW Corp","Technology"),("ANSS","ANSYS","Technology"),
        ("MDLZ","Mondelez","Consumer Staples"),("WBD","Warner Bros","Communication"),
        ("ZS","Zscaler","Technology"),("TEAM","Atlassian","Technology"),
        ("DDOG","Datadog","Technology"),("NXPI","NXP Semi","Technology"),
        ("WDAY","Workday","Technology"),("CHTR","Charter Comm","Communication"),
        ("VRSN","VeriSign","Technology"),("ENPH","Enphase Energy","Technology"),
        ("OKTA","Okta","Technology"),("CEG","Constellation Energy","Utilities"),
        ("HON","Honeywell","Industrials"),("PYPL","PayPal","Technology"),
        ("INTC","Intel","Technology"),("PDD","PDD Holdings","Consumer Disc."),
        ("ABNB","Airbnb","Consumer Disc."),("DASH","DoorDash","Consumer Disc."),
        ("ZM","Zoom","Technology"),("PLTR","Palantir","Technology"),
        ("ARM","Arm Holdings","Technology"),("APP","Applovin","Technology"),
        ("MSTR","MicroStrategy","Technology"),("SMCI","Super Micro","Technology"),
        ("MRNA","Moderna","Healthcare"),("DLTR","Dollar Tree","Consumer Disc."),
        ("SIRI","Sirius XM","Communication"),("ALGN","Align Technology","Healthcare"),
        ("MDB","MongoDB","Technology"),("TTWO","Take-Two","Communication"),
        ("GFS","GlobalFoundries","Technology"),("RIVN","Rivian","Consumer Disc."),
        ("LCID","Lucid Group","Consumer Disc."),("WBA","Walgreens","Consumer Staples"),
    ]
    return pd.DataFrame(data, columns=["ticker", "nome", "settore"])


def get_tickers_for_index(indice: str) -> pd.DataFrame:
    """Ritorna DataFrame con ticker/nome/settore per l'indice selezionato."""
    if indice == "S&P 500":
        df = get_sp500_tickers()
        if len(df) > 0:
            return df
    if indice == "Nasdaq 100":
        df = get_nasdaq100_tickers()
        if len(df) > 0:
            return df
    # Fallback: ticker hardcoded
    tickers = TICKER_MAP.get(indice, [])
    return pd.DataFrame({
        "ticker":  tickers,
        "nome":    tickers,
        "settore": ["N/A"] * len(tickers),
    })


# ══════════════════════════════════════════════
# UNIVERSE: PREZZI BATCH (yfinance)
# ══════════════════════════════════════════════

@st.cache_data(ttl=3600, show_spinner=False)
def fetch_prices_batch(tickers: tuple, period: str = "1y") -> pd.DataFrame:
    """
    Scarica prezzi di chiusura giornalieri per una lista di ticker.
    Ritorna DataFrame con date sull'indice e ticker sulle colonne.
    tickers deve essere tuple (hashable per caching).
    """
    if not tickers:
        return pd.DataFrame()
    try:
        # yfinance batch download
        raw = yf.download(
            list(tickers),
            period=period,
            interval="1d",
            auto_adjust=True,
            progress=False,
            threads=True,
        )
        if raw.empty:
            return pd.DataFrame()
        # Se un solo ticker, yfinance non fa MultiIndex
        if len(tickers) == 1:
            if "Close" in raw.columns:
                return raw[["Close"]].rename(columns={"Close": tickers[0]})
            return pd.DataFrame()
        # Multi-ticker: prendi solo colonna Close
        if isinstance(raw.columns, pd.MultiIndex):
            close = raw["Close"]
        else:
            close = raw
        return close
    except Exception:
        return pd.DataFrame()


def compute_price_metrics(prices: pd.DataFrame) -> pd.DataFrame:
    """
    Calcola ret_6m, ret_12m, vol_ann da DataFrame prezzi.
    Ritorna DataFrame con ticker come indice.
    """
    results = []
    today = prices.index[-1] if len(prices) > 0 else None

    for col in prices.columns:
        series = prices[col].dropna()
        if len(series) < 30:
            continue
        latest = series.iloc[-1]
        # Momentum
        idx_6m  = max(0, len(series) - 126)
        idx_12m = max(0, len(series) - 252)
        ret_6m  = (latest / series.iloc[idx_6m]  - 1) if series.iloc[idx_6m]  > 0 else np.nan
        ret_12m = (latest / series.iloc[idx_12m] - 1) if series.iloc[idx_12m] > 0 else np.nan
        # Volatilità annualizzata
        log_ret = np.log(series / series.shift(1)).dropna()
        vol_ann = log_ret.std() * np.sqrt(252) if len(log_ret) >= 20 else np.nan
        results.append({
            "ticker":  col,
            "prezzo":  round(latest, 2),
            "ret_6m":  ret_6m,
            "ret_12m": ret_12m,
            "vol_ann": vol_ann,
        })
    return pd.DataFrame(results).set_index("ticker") if results else pd.DataFrame()


# ══════════════════════════════════════════════
# UNIVERSE: FONDAMENTALI (yfinance .info parallelo)
# ══════════════════════════════════════════════

def _fetch_single_info(ticker: str) -> dict:
    """
    Fondamentali di un ticker: FMP se c'è la chiave (piano gratuito: solo titoli USA),
    poi Yahoo per tutto ciò che manca. Un dato assente resta None. `risposto` è falso
    se nessuna fonte ha dato qualcosa: Yahoo rifiuta senza errore, con una risposta vuota.
    """
    dati = {"ticker": ticker, "nome": ticker, "settore": "N/A",
            "mktcap_M": None, "pe": None, "roe": None,
            "de_ratio": None, "gross_margin": None, "div_yield": None}

    def completa(**valori):
        for campo, valore in valori.items():
            if valore is not None and dati[campo] in (None, "N/A", ticker):
                dati[campo] = valore

    if get_fmp_key() and "." not in ticker:
        profilo = _primo(fmp_get("profile", {"symbol": ticker}))
        indici  = _primo(fmp_get("ratios-ttm", {"symbol": ticker}))
        chiave  = _primo(fmp_get("key-metrics-ttm", {"symbol": ticker}))
        mcap = profilo.get("marketCap")
        completa(
            nome=profilo.get("companyName"), settore=profilo.get("sector") or None,
            mktcap_M=mcap / 1e6 if mcap else None,
            pe=indici.get("priceToEarningsRatioTTM"),
            roe=chiave.get("returnOnEquityTTM"),
            de_ratio=indici.get("debtToEquityRatioTTM"),
            gross_margin=indici.get("grossProfitMarginTTM"),
            div_yield=indici.get("dividendYieldTTM"),
        )

    if any(dati[c] is None for c in ("mktcap_M", "pe", "roe", "de_ratio", "gross_margin")):
        try:
            info = yf.Ticker(ticker).info or {}
        except Exception:
            info = {}
        mcap, de, rendimento = (info.get(c) for c in ("marketCap", "debtToEquity", "dividendYield"))
        completa(
            nome=info.get("longName") or info.get("shortName"), settore=info.get("sector") or None,
            mktcap_M=mcap / 1e6 if mcap else None,
            pe=info.get("trailingPE") or info.get("forwardPE"),
            roe=info.get("returnOnEquity"),
            # Yahoo dà questi due valori già in percentuale.
            de_ratio=de / 100 if de is not None else None,
            div_yield=rendimento / 100 if rendimento is not None else None,
            gross_margin=info.get("grossMargins"),
        )

    dati["risposto"] = any(v is not None for c, v in dati.items() if c not in ("ticker", "nome", "settore"))
    dati["settore"] = settore_standard(dati["settore"])
    return dati


class NessunaRisposta(Exception):
    """Yahoo non ha dato nulla per questo ticker; porta con sé la riga vuota."""


@st.cache_data(ttl=14400, show_spinner=False)
def _info_in_memoria(ticker: str) -> dict:
    """Solo le risposte buone restano in memoria: un errore non viene ricordato e si riprova."""
    dati = _fetch_single_info(ticker)
    if not dati["risposto"]:
        raise NessunaRisposta(dati)
    return dati


def fetch_fundamentals_batch(tickers: tuple, max_workers: int = 25) -> pd.DataFrame:
    """
    Fondamentali (P/E, ROE, D/E, mktcap, gross_margin) in parallelo.
    Yahoo a volte rifiuta una richiesta e accetta la successiva: se i titoli rimasti
    vuoti sono pochi, li richiede dopo una pausa. `risposto` dice se è arrivato qualcosa.
    """
    righe = {}

    def uno(t):
        try:
            return t, _info_in_memoria(t)
        except NessunaRisposta as e:
            return t, e.args[0]
        except Exception:
            return t, None

    da_fare = list(dict.fromkeys(tickers))
    for pausa in (0, *PAUSE_RIPROVA):
        time.sleep(pausa)
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            righe.update((t, d) for t, d in executor.map(uno, da_fare) if d)
        da_fare = [t for t in da_fare if not righe.get(t, {}).get("risposto")]
        if not da_fare or len(da_fare) > MAX_RIPROVE:
            break
    df = pd.DataFrame(list(righe.values()))
    return df if df.empty else df.set_index("ticker")


@st.cache_data(ttl=900, show_spinner=False)
def _archivio(nome: str) -> dict:
    """Un file scritto ogni sera dal motore, vuoto se non c'è ancora."""
    f = Path(__file__).resolve().parent.parent / "dati" / nome
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


@st.cache_data(ttl=14400, show_spinner=False)
def _bilancio_dal_vivo(ticker: str) -> dict:
    return fondamentali.Yahoo(pausa=0.5).scarica(ticker)


def fondamentali_archivio(prezzi: Dict[str, float]) -> pd.DataFrame:
    """
    Fondamentali dai bilanci raccolti ogni sera, uniti al prezzo di oggi. I titoli che
    mancano si chiedono allo stesso archivio di Yahoo, che regge molte più richieste di .info.
    """
    pronti = _archivio("fondamentali.json").get("titoli", {})
    settori = _archivio("settori.json")

    def uno(t):
        try:
            return t, pronti.get(t) or _bilancio_dal_vivo(t)
        except Exception:
            return t, None

    with ThreadPoolExecutor(max_workers=6) as executor:
        trovati = dict(executor.map(uno, prezzi))
    righe = [{"ticker": t, "nome": (d or {}).get("nome") or t, "settore": settori.get(t, "N/A"),
              **fondamentali.con_prezzo(d, prezzi[t]), "risposto": d is not None} for t, d in trovati.items()]
    return pd.DataFrame(righe).set_index("ticker") if righe else pd.DataFrame()


def senza_fondamentali(df: pd.DataFrame) -> int:
    """Quanti titoli sono rimasti senza P/E, ROE e margine: il loro punteggio usa solo i prezzi."""
    campi = [c for c in ["pe", "roe", "gross_margin"] if c in df.columns]
    return int(df[campi].isna().all(axis=1).sum())


def problemi(df: pd.DataFrame) -> List[str]:
    """Quali titoli sono senza dati e perché, in frasi da mostrare."""
    def elenco(maschera):
        return ", ".join(df.index[maschera])

    campi = [c for c in ["pe", "roe", "gross_margin"] if c in df.columns]
    vuoti = df[campi].isna().all(axis=1)
    senza_prezzo = df["prezzo"].isna()
    muto = ~df["risposto"].astype(bool)
    frasi = []
    if (senza_prezzo & muto).any():
        frasi.append(f"**{elenco(senza_prezzo & muto)}**: nessun dato su Yahoo. Controlla come è scritto il ticker; "
                     "se è giusto, riprova fra qualche minuto.")
    if (~senza_prezzo & muto).any():
        frasi.append(f"**{elenco(~senza_prezzo & muto)}**: c'è il prezzo, ma Yahoo non ha risposto sui bilanci. "
                     "Riprova fra qualche minuto; per ora lo score si basa quasi solo sui prezzi.")
    if (vuoti & ~muto).any():
        frasi.append(f"**{elenco(vuoti & ~muto)}**: la fonte non pubblica P/E, ROE e margine. "
                     "Lo score si basa quasi solo sui prezzi.")
    return frasi


# ══════════════════════════════════════════════
# UNIVERSE: DATI COMPLETI (prezzi + fondamentali)
# ══════════════════════════════════════════════

def fetch_universe_data(tickers_df: pd.DataFrame, progress_cb=None) -> pd.DataFrame:
    """
    Pipeline completo per il foglio Universe.
    tickers_df deve avere colonne: ticker, nome, settore
    Ritorna DataFrame con tutte le metriche per il pre-filtro.
    """
    tickers = tickers_df["ticker"].tolist()
    if not tickers:
        return pd.DataFrame()

    # Step 1: prezzi batch
    if progress_cb:
        progress_cb(0.1, "Scaricamento prezzi storici...")
    prices = fetch_prices_batch(tuple(tickers))
    metrics = compute_price_metrics(prices) if not prices.empty else pd.DataFrame()

    # Step 2: fondamentali (parallelo, tutti i ticker)
    if progress_cb:
        progress_cb(0.4, "Caricamento dati fondamentali...")
    prezzi_oggi = metrics["prezzo"].to_dict() if not metrics.empty else {}
    fund = fondamentali_archivio({t: prezzi_oggi.get(t) for t in tickers})

    # Step 3: merge
    if progress_cb:
        progress_cb(0.85, "Elaborazione dati...")

    base = tickers_df.set_index("ticker")
    df = base.copy()

    if not metrics.empty:
        df = df.join(metrics[["prezzo", "ret_6m", "ret_12m", "vol_ann"]], how="left")
    else:
        for col in ["prezzo", "ret_6m", "ret_12m", "vol_ann"]:
            df[col] = np.nan

    if not fund.empty:
        # Deduplica l'indice per evitare ValueError in reindex
        fund = fund[~fund.index.duplicated(keep="first")]
        df   = df[~df.index.duplicated(keep="first")]
        for col in ["mktcap_M", "pe", "roe", "de_ratio", "gross_margin", "div_yield"]:
            if col in fund.columns:
                df[col] = fund[col].reindex(df.index)
            else:
                df[col] = np.nan
        # Aggiorna nome/settore se disponibile
        if "nome" in fund.columns:
            mask = fund["nome"].notna() & (fund["nome"] != fund.index)
            df.loc[mask[mask].index, "nome"] = fund.loc[mask[mask].index, "nome"]
        if "settore" in fund.columns:
            mask = fund["settore"].notna() & (fund["settore"] != "N/A")
            df.loc[mask[mask].index, "settore"] = fund.loc[mask[mask].index, "settore"]
    else:
        for col in ["mktcap_M", "pe", "roe", "de_ratio", "gross_margin", "div_yield"]:
            if col not in df.columns:
                df[col] = np.nan

    if progress_cb:
        progress_cb(1.0, "Completato!")

    return df.reset_index()


# ══════════════════════════════════════════════
# WATCHLIST: DATI DETTAGLIATI
# ══════════════════════════════════════════════

def _empty_row(ticker: str) -> dict:
    return {
        "ticker": ticker, "nome": ticker, "settore": "N/A",
        "mktcap_M": None, "prezzo": None,
        "ret_6m": None, "ret_12m": None, "vol_ann": None,
        "pe": None, "roe": None, "de_ratio": None,
        "gross_margin": None, "div_yield": None, "risposto": False,
    }


def fetch_watchlist_all(tickers: List[str], progress_cb=None) -> pd.DataFrame:
    """
    Fetch dati per tutti i ticker della Watchlist.
    Usa yfinance batch per prezzi (veloce) + yfinance info per fondamentali.
    Fallback a FMP se API key disponibile.
    """
    if not tickers:
        return pd.DataFrame()

    results = {t: _empty_row(t) for t in tickers}

    # ── STEP 1: prezzi batch con yfinance (sempre disponibile) ──
    if progress_cb:
        progress_cb(0.05, "Download prezzi storici (batch)...")
    try:
        raw = yf.download(
            tickers, period="1y", interval="1d",
            auto_adjust=True, progress=False, threads=True,
        )
        if not raw.empty:
            # Gestisci sia singolo ticker che multi-ticker
            if isinstance(raw.columns, pd.MultiIndex):
                close_df = raw["Close"]
            else:
                close_df = raw[["Close"]].rename(columns={"Close": tickers[0]}) if len(tickers) == 1 else raw

            for ticker in tickers:
                if ticker not in close_df.columns:
                    continue
                series = close_df[ticker].dropna()
                if len(series) < 20:
                    continue
                latest  = float(series.iloc[-1])
                idx_6m  = max(0, len(series) - 126)
                idx_12m = max(0, len(series) - 252)
                p6  = float(series.iloc[idx_6m])
                p12 = float(series.iloc[idx_12m])
                log_ret = np.log(series / series.shift(1)).dropna()
                results[ticker]["prezzo"]  = round(latest, 2)
                results[ticker]["ret_6m"]  = (latest / p6  - 1) if p6  > 0 else None
                results[ticker]["ret_12m"] = (latest / p12 - 1) if p12 > 0 else None
                results[ticker]["vol_ann"] = float(log_ret.std() * np.sqrt(252)) if len(log_ret) >= 20 else None
    except Exception:
        pass

    # ── STEP 2: fondamentali ──
    if progress_cb:
        progress_cb(0.3, "Caricamento dati fondamentali...")
    fondamentali = fetch_fundamentals_batch(tuple(tickers), 8)
    for ticker, riga in fondamentali.iterrows():
        results[ticker].update(riga.where(riga.notna(), None).to_dict())
    # Dove la fonte dal vivo non ha risposto si usano i bilanci raccolti ogni sera.
    muti = {t: r["prezzo"] for t, r in results.items() if not r["risposto"]}
    for ticker, riga in fondamentali_archivio(muti).iterrows():
        if riga["risposto"]:
            results[ticker].update(riga.where(riga.notna(), None).to_dict())

    if progress_cb:
        progress_cb(1.0, "Completato!")

    df = pd.DataFrame(list(results.values()))
    return df.set_index("ticker") if not df.empty else pd.DataFrame()


# funzione singola mantenuta per compatibilità con Preferiti e Dividendi
def fetch_watchlist_ticker(ticker: str) -> dict:
    df = fetch_watchlist_all([ticker])
    if not df.empty:
        row = df.iloc[0].to_dict()
        row["ticker"] = ticker
        return row
    return _empty_row(ticker)


@st.cache_data(ttl=3600, show_spinner=False)
def cambi_in_euro() -> Dict[str, float]:
    """Quanti euro vale un'unità di ogni valuta, con i simboli usati da `valuta`."""
    coppie = {"$": "EURUSD=X", "p ": "EURGBP=X", "CHF ": "EURCHF=X"}
    cambi = {"€": 1.0}
    prezzi = fetch_prices_batch(tuple(coppie.values()), period="5d")
    for simbolo, coppia in coppie.items():
        serie = prezzi[coppia].dropna() if coppia in prezzi.columns else []
        if len(serie):
            cambi[simbolo] = 1 / float(serie.iloc[-1])
    if "p " in cambi:
        cambi["p "] /= 100   # da sterline a pence
    return cambi


# ══════════════════════════════════════════════
# STORICO PREZZI (per grafici)
# ══════════════════════════════════════════════

@st.cache_data(ttl=3600, show_spinner=False)
def fetch_price_history(ticker: str, period: str = "1y") -> pd.DataFrame:
    """Scarica storico prezzi per un singolo ticker (grafico Storico)."""
    try:
        tkr = yf.Ticker(ticker)
        df = tkr.history(period=period, interval="1d", auto_adjust=True)
        df.index.name = "date"
        df = df.reset_index()
        df.columns = [c.lower() for c in df.columns]
        df["date"] = pd.to_datetime(df["date"])
        return df[["date", "open", "high", "low", "close", "volume"]]
    except Exception:
        return pd.DataFrame()


# ══════════════════════════════════════════════
# DIVIDENDI (per foglio Dividendi)
# ══════════════════════════════════════════════

@st.cache_data(ttl=14400, show_spinner=False)
def fetch_dividends(ticker: str) -> pd.DataFrame:
    """Scarica storico dividendi per un ticker."""
    try:
        tkr = yf.Ticker(ticker)
        divs = tkr.dividends
        if not divs.empty:
            df = divs.reset_index()
            df.columns = ["date", "dividendo"]
            df["date"] = pd.to_datetime(df["date"])
            return df.sort_values("date", ascending=False).head(MAX_DIVIDENDI)
        return pd.DataFrame()
    except Exception:
        return pd.DataFrame()
