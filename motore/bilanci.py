"""
bilanci.py — Bilanci ufficiali delle aziende USA, dalla SEC (gratis, senza chiave).

Ogni dato vale dal giorno dopo il deposito alla SEC, non dalla fine del trimestre:
così la prova storica usa solo ciò che allora si poteva sapere. Le correzioni
pubblicate più tardi contano da quando sono state depositate.

La SEC chiede un contatto a chi scarica in automatico: va nella variabile
d'ambiente CONTATTO_SEC, mai nel codice.
"""

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests

# voce: nomi usati nei depositi, dal preferito
FLUSSI = {
    "utile": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],
    "cassa": ["NetCashProvidedByUsedInOperatingActivities",
              "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "investimenti": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
                     "PaymentsForCapitalImprovements"],
}
SALDI = {
    "patrimonio": ["StockholdersEquity",
                   "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "attivo": ["Assets"],
}
AZIONI = ["WeightedAverageNumberOfDilutedSharesOutstanding",
          "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
          "WeightedAverageNumberOfSharesOutstandingBasic"]
VOCI = [*FLUSSI, *SALDI, "attivo_anno_prima", "azioni"]
CONCETTI = {c for nomi in [*FLUSSI.values(), *SALDI.values(), AZIONI] for c in nomi}
GIORNI_VALIDI = 200                  # un dato più vecchio di così non si usa

# ingrediente: +1 se è meglio alto, -1 se è meglio basso
INGREDIENTI_BILANCIO = {
    "utile_su_prezzo": +1, "cassa_su_prezzo": +1, "patrimonio_su_prezzo": +1,
    "redditivita": +1, "utile_in_cassa": +1, "crescita_attivo": -1,
}
SOLO_NON_FINANZIARI = ["cassa_su_prezzo", "utile_in_cassa"]   # per banche e assicurazioni non dicono nulla
CAPITALE_MINIMO, CAPITALE_MASSIMO = 3e8, 1e13     # dollari
EPOCA = pd.Timestamp("1970-01-01")


class ErroreBilancio(Exception):
    """La SEC non ha dato bilanci utilizzabili per questo titolo."""


class Sec:
    """Bilanci dalla SEC, restando sotto il limite di 10 richieste al secondo."""

    ELENCO = "https://www.sec.gov/files/company_tickers.json"
    BILANCI = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"
    INTERVALLO = 0.15
    TENTATIVI = 4

    def __init__(self):
        contatto = os.environ.get("CONTATTO_SEC", "").strip()
        if not contatto:
            raise ErroreBilancio("manca CONTATTO_SEC")
        self.intestazioni = {"User-Agent": f"screener personale {contatto}"}
        self._turno = threading.Lock()
        self._prossima = 0.0

    def _leggi(self, url: str) -> dict:
        errore = "nessuna risposta"
        for tentativo in range(self.TENTATIVI):
            if tentativo:
                time.sleep(2 ** tentativo)
            with self._turno:
                time.sleep(max(0.0, self._prossima - time.monotonic()))
                self._prossima = time.monotonic() + self.INTERVALLO
            try:
                r = requests.get(url, headers=self.intestazioni, timeout=60)
            except requests.RequestException as e:
                errore = type(e).__name__
                continue
            if r.status_code == 200:
                return r.json()
            errore = f"HTTP {r.status_code}"
            if r.status_code not in (429, 500, 502, 503, 504):
                break
        raise ErroreBilancio(errore)

    def codici(self) -> Dict[str, int]:
        return {v["ticker"]: int(v["cik_str"]) for v in self._leggi(self.ELENCO).values()}

    def scarica(self, cik: int) -> pd.DataFrame:
        return leggi_fatti(self._leggi(self.BILANCI.format(cik)))


def leggi_fatti(risposta: dict) -> pd.DataFrame:
    """Le sole voci che servono: concetto, inizio, fine, valore, deposito."""
    righe = []
    for concetto, dati in (risposta.get("facts", {}).get("us-gaap") or {}).items():
        if concetto in CONCETTI:
            for unita in ("USD", "shares"):
                for f in dati["units"].get(unita, []):
                    righe.append((concetto, f.get("start"), f["end"], float(f["val"]), f["filed"]))
    if not righe:
        raise ErroreBilancio("nessuna voce")
    fatti = pd.DataFrame(righe, columns=["concetto", "inizio", "fine", "valore", "deposito"])
    for c in ["inizio", "fine", "deposito"]:
        fatti[c] = pd.to_datetime(fatti[c])
    return fatti


def scarica_tutti(fonte: Sec, tickers: Iterable[str]) -> Tuple[Dict[str, pd.DataFrame], Dict[str, str]]:
    """Scarica tutti i ticker. Ritorna i bilanci e, a parte, gli errori per ticker."""
    codici = fonte.codici()

    def uno(t: str):
        if t not in codici:
            return t, None, "non è nell'elenco SEC"
        try:
            return t, fonte.scarica(codici[t]), None
        except ErroreBilancio as e:
            return t, None, str(e)

    bilanci, errori = {}, {}
    with ThreadPoolExecutor(6) as pool:
        for t, fatti, errore in pool.map(uno, list(tickers)):
            if errore is None:
                bilanci[t] = fatti
            else:
                errori[t] = errore
    return bilanci, errori


Fatti = Dict[Tuple[int, int], float]         # (inizio, fine) in giorni -> valore
Trovato = Optional[Tuple[int, float]]        # (fine del periodo, valore)


def _dodici_mesi(noti: Fatti) -> Trovato:
    """Ultimi dodici mesi: l'anno intero, o anno + parte dell'anno in corso - stessa parte dell'anno prima."""
    if not noti:
        return None
    recente = max(f for _, f in noti)
    for fine in sorted({f for _, f in noti if f > recente - 100}, reverse=True):
        periodi = sorted((i, v) for (i, f), v in noti.items() if f == fine and f - i <= 380)
        for inizio, valore in periodi:                # dal più lungo
            durata = fine - inizio
            if durata >= 350:
                return fine, valore
            anno = [v for (i, f), v in noti.items() if abs(f - inizio) <= 7 and 350 <= f - i <= 380]
            prima = [v for (i, f), v in noti.items()
                     if abs(fine - 365 - f) <= 10 and abs((f - i) - durata) <= 10]
            if anno and prima:
                return fine, anno[0] + valore - prima[0]
    return None


def _saldo(noti: Fatti, vicino_a: Optional[int] = None) -> Trovato:
    """Ultimo saldo, oppure quello entro 20 giorni da `vicino_a`."""
    saldi = {f: v for (_, f), v in noti.items()}
    if not saldi:
        return None
    fine = max(saldi) if vicino_a is None else min(saldi, key=lambda f: abs(f - vicino_a))
    if vicino_a is not None and abs(fine - vicino_a) > 20:
        return None
    return fine, saldi[fine]


def _azioni(noti: Fatti) -> Trovato:
    """Media delle azioni nel periodo più recente e, a parità, più breve."""
    validi = [(f, i, v) for (i, f), v in noti.items() if v > 0]
    if not validi:
        return None
    fine, _, valore = max(validi)
    return fine, valore


def _migliore(nomi: List[str], noti: Dict[str, Fatti], leggi) -> Trovato:
    """Fra i nomi possibili della stessa voce, quello aggiornato più di recente; a parità, il primo."""
    trovati = [x for x in (leggi(noti.get(n, {})) for n in nomi) if x]
    return max(trovati, key=lambda x: x[0]) if trovati else None


def storia(fatti: pd.DataFrame) -> pd.DataFrame:
    """Una riga per giorno di deposito, con ogni voce come era nota allora e la fine del suo periodo."""
    fatti = fatti.assign(i=(fatti["inizio"] - EPOCA).dt.days.fillna(-1).astype(int),
                         f=(fatti["fine"] - EPOCA).dt.days)
    noti: Dict[str, Fatti] = {}
    righe = []
    for deposito, blocco in fatti.sort_values("deposito", kind="stable").groupby("deposito"):
        for r in blocco.itertuples():
            noti.setdefault(r.concetto, {})[(r.i, r.f)] = r.valore
        trovate = {v: _migliore(n, noti, _dodici_mesi) for v, n in FLUSSI.items()}
        trovate.update({v: _migliore(n, noti, _saldo) for v, n in SALDI.items()})
        if trovate["attivo"]:
            fine = trovate["attivo"][0]
            anno_prima = _saldo(noti["Assets"], fine - 365)
            # Scade insieme all'attivo di oggi, con cui si confronta.
            trovate["attivo_anno_prima"] = (fine, anno_prima[1]) if anno_prima else None
        trovate["azioni"] = _migliore(AZIONI, noti, _azioni)
        riga = {"deposito": deposito}
        for voce in VOCI:
            x = trovate.get(voce)
            riga[voce] = x[1] if x else np.nan
            riga[f"fine_{voce}"] = EPOCA + pd.Timedelta(days=x[0]) if x else pd.NaT
        righe.append(riga)
    return pd.DataFrame(righe)


def _correggi_scala(capitale: pd.Series) -> pd.Series:
    """
    Qualche azienda deposita le azioni in migliaia o in milioni invece che in unità. Nessuna di
    quelle dell'S&P 500 vale così poco o così tanto, quindi lo scarto rivela l'errore.
    """
    for _ in range(2):
        capitale = capitale.where(~(capitale < CAPITALE_MINIMO), capitale * 1000)
        capitale = capitale.where(~(capitale > CAPITALE_MASSIMO), capitale / 1000)
    return capitale.where(capitale.between(CAPITALE_MINIMO, CAPITALE_MASSIMO))


def ingredienti(prezzi: pd.DataFrame, fatti: pd.DataFrame, finanziario: bool) -> pd.DataFrame:
    """Ingredienti di bilancio per ogni seduta. Servono le colonne `chiusura` e `frazionamento`."""
    s = storia(fatti)
    # I prezzi sono già corretti per i frazionamenti, le azioni solo se il deposito è successivo.
    split = prezzi["frazionamento"][prezzi["frazionamento"] != 1]
    s["azioni"] *= [float(split[split.index > d].prod()) for d in s["deposito"]]
    sedute = pd.DataFrame({"data": prezzi.index.astype("datetime64[ns]")})
    s["deposito"] = s["deposito"].astype("datetime64[ns]")
    t = pd.merge_asof(sedute, s, left_on="data", right_on="deposito", allow_exact_matches=False)
    for voce in VOCI:
        t[voce] = t[voce].where(t["data"] - pd.to_datetime(t[f"fine_{voce}"]) <= pd.Timedelta(days=GIORNI_VALIDI))
    t.index = prezzi.index
    capitale = _correggi_scala(prezzi["chiusura"] * t["azioni"])
    attivo = t["attivo"].where(t["attivo"] > 0)
    f = pd.DataFrame(index=prezzi.index)
    f["utile_su_prezzo"] = t["utile"] / capitale
    f["cassa_su_prezzo"] = (t["cassa"] - t["investimenti"].fillna(0)) / capitale
    f["patrimonio_su_prezzo"] = t["patrimonio"] / capitale
    f["redditivita"] = t["utile"] / attivo
    f["utile_in_cassa"] = (t["cassa"] - t["utile"]) / attivo
    f["crescita_attivo"] = attivo / t["attivo_anno_prima"].where(t["attivo_anno_prima"] > 0) - 1
    if finanziario:
        f[SOLO_NON_FINANZIARI] = np.nan
    f["capitale"] = capitale
    return f
