"""
storage.py — Gestione Google Sheets per la memoria storica (Preferiti)
Usa gspread con Service Account memorizzato in st.secrets.
"""

import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Optional, List, Dict

from utils.segreti import leggi_segreto

SHEET_NAME_DEFAULT = "Screener_Preferiti"
COLUMNS = [
    "ticker", "nome", "settore", "data_snapshot",
    "prezzo", "ret_6m", "ret_12m", "vol_ann",
    "pe", "roe", "de_ratio", "gross_margin", "div_yield",
    "score", "tier", "percentile", "note", "fonte",
]


class GoogleNonRisponde(Exception):
    """
    Google è configurato ma la lettura è fallita: non vuol dire che il foglio sia vuoto.
    `da_sistemare` distingue un collegamento da correggere da un guasto che passa da solo.
    """

    def __init__(self, motivo: str = "Google Sheets non risponde", da_sistemare: bool = False, codice: str = ""):
        super().__init__(motivo)
        self.motivo, self.da_sistemare, self.codice = motivo, da_sistemare, codice


def _spiega(e: Exception) -> GoogleNonRisponde:
    """Il motivo di un errore di Google in parole semplici, senza mai mostrare le credenziali."""
    import gspread
    from google.auth.exceptions import RefreshError
    codice = getattr(e, "code", None) or getattr(getattr(e, "response", None), "status_code", None)
    causa = e.__cause__ if isinstance(e, PermissionError) and e.__cause__ else e
    testo = str(causa).lower()
    sigla = f"{type(e).__name__} {codice or ''}".strip()
    if isinstance(e, RefreshError) and not getattr(e, "retryable", False):
        return GoogleNonRisponde("Google non accetta più la chiave salvata nell'app", True, sigla)
    if isinstance(e, (KeyError, ValueError, TypeError)):
        return GoogleNonRisponde("La chiave di Google salvata nell'app è incompleta o scritta male", True, sigla)
    if "has not been used" in testo or "is disabled" in testo:
        return GoogleNonRisponde("Nel progetto Google manca un'autorizzazione: Google Sheets API o Google Drive API", True, sigla)
    if isinstance(e, gspread.SpreadsheetNotFound):
        return GoogleNonRisponde("L'app non trova il file di Google Sheets, o il file non è condiviso con lei", True, sigla)
    if isinstance(e, PermissionError) or codice in (401, 403) and "rate" not in testo:
        return GoogleNonRisponde("L'app non ha il permesso di scrivere nel file di Google Sheets", True, sigla)
    return GoogleNonRisponde(codice=sigla)


def _apri_file(client, nome_file: str):
    """
    Il file chiesto; se non c'è, quello principale, l'unico che la guida fa condividere con l'app.
    Un account di servizio non ha spazio su Drive e di solito non può creare file suoi.
    """
    import gspread
    for nome in dict.fromkeys([nome_file, leggi_segreto("GSHEET_NAME", SHEET_NAME_DEFAULT)]):
        try:
            return client.open(nome)
        except gspread.SpreadsheetNotFound as e:
            mancante = e
    try:
        return client.create(nome_file)
    except gspread.exceptions.APIError as e:
        if e.code == 403:
            raise mancante
        raise


def apri_o_spiega(nome_file: str, nome_foglio: str, colonne: List[str]):
    """Apre un foglio di Google Sheets, creandolo solo se davvero non esiste. Solleva GoogleNonRisponde con il motivo."""
    try:
        import gspread
        from google.oauth2.service_account import Credentials
        creds = Credentials.from_service_account_info(
            dict(st.secrets["gcp_service_account"]),
            scopes=["https://www.googleapis.com/auth/spreadsheets",
                    "https://www.googleapis.com/auth/drive"],
        )
        sh = _apri_file(gspread.authorize(creds), nome_file)
        try:
            return sh.worksheet(nome_foglio)
        except gspread.WorksheetNotFound:
            ws = sh.add_worksheet(title=nome_foglio, rows=5000, cols=len(colonne))
            ws.append_row(colonne)
            return ws
    except Exception as e:
        raise _spiega(e) from e


def apri_foglio(nome_file: str, nome_foglio: str, colonne: List[str]):
    """Come `apri_o_spiega`, ma ritorna None se Google non è configurato o non risponde."""
    try:
        return apri_o_spiega(nome_file, nome_foglio, colonne)
    except GoogleNonRisponde:
        return None


def leggi_righe(ws) -> List[dict]:
    """
    Righe del foglio con i numeri come sono salvati: il testo mostrato da un foglio
    in italiano ("0,123") verrebbe letto come 123.
    """
    return ws.get_all_records(value_render_option="UNFORMATTED_VALUE")


def _get_sheet():
    """Apre (o crea) il Google Sheet dei Preferiti."""
    return apri_foglio(leggi_segreto("GSHEET_NAME", SHEET_NAME_DEFAULT), "Preferiti", COLUMNS)


def gdrive_available() -> bool:
    """Controlla se la connessione a Google Sheets è configurata."""
    try:
        _ = st.secrets["gcp_service_account"]
        return True
    except Exception:
        return False


def load_preferiti() -> pd.DataFrame:
    """Carica tutti i salvataggi da Google Sheets. Solleva GoogleNonRisponde se la lettura fallisce."""
    ws = _get_sheet()
    if ws is None:
        raise GoogleNonRisponde
    try:
        records = leggi_righe(ws)
        if not records:
            return pd.DataFrame(columns=COLUMNS)
        df = pd.DataFrame(records)
        # Assicura che tutte le colonne esistano
        for col in COLUMNS:
            if col not in df.columns:
                df[col] = None
        df["data_snapshot"] = pd.to_datetime(df["data_snapshot"], errors="coerce")
        # Tipi numerici
        for col in ["prezzo", "ret_6m", "ret_12m", "vol_ann", "pe", "roe",
                    "de_ratio", "gross_margin", "div_yield", "score", "percentile"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        return df[COLUMNS]
    except Exception as e:
        raise GoogleNonRisponde from e


def save_snapshot(ticker_data: dict, note: str = "", fonte: str = "manuale") -> bool:
    """
    Salva uno snapshot del ticker nel Google Sheet.
    ticker_data deve contenere tutti i campi chiave.
    """
    ws = _get_sheet()
    if ws is None:
        return False
    try:
        row = [
            str(ticker_data.get("ticker", "")),
            str(ticker_data.get("nome", "")),
            str(ticker_data.get("settore", "")),
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            _safe_num(ticker_data.get("prezzo")),
            _safe_num(ticker_data.get("ret_6m")),
            _safe_num(ticker_data.get("ret_12m")),
            _safe_num(ticker_data.get("vol_ann")),
            _safe_num(ticker_data.get("pe")),
            _safe_num(ticker_data.get("roe")),
            _safe_num(ticker_data.get("de_ratio")),
            _safe_num(ticker_data.get("gross_margin")),
            _safe_num(ticker_data.get("div_yield")),
            _safe_num(ticker_data.get("score")),
            str(ticker_data.get("tier", "")),
            _safe_num(ticker_data.get("percentile")),
            str(note),
            str(fonte),
        ]
        ws.append_row(row)
        return True
    except Exception:
        return False


def save_snapshots_bulk(rows: List[dict], fonte: str = "watchlist") -> int:
    """Salva più snapshot in bulk. Ritorna numero di righe salvate."""
    ws = _get_sheet()
    if ws is None:
        return 0
    saved = 0
    for row_data in rows:
        if save_snapshot(row_data, fonte=fonte):
            saved += 1
    return saved


def delete_ticker_history(ticker: str) -> bool:
    """Rimuove tutte le righe di un ticker dai Preferiti."""
    ws = _get_sheet()
    if ws is None:
        return False
    try:
        all_data = ws.get_all_values()
        if not all_data or len(all_data) < 2:
            return True
        header = all_data[0]
        ticker_col = header.index("ticker") if "ticker" in header else 0
        # Trova righe da eliminare (dal basso verso l'alto per non spostare gli indici)
        rows_to_delete = [
            i
            for i, row in enumerate(all_data[1:], start=2)  # riga 1 = intestazione
            if len(row) > ticker_col and row[ticker_col].upper() == ticker.upper()
        ]
        for row_idx in sorted(rows_to_delete, reverse=True):
            ws.delete_rows(row_idx)
        return True
    except Exception:
        return False


def get_ticker_evolution(ticker: str, df: pd.DataFrame = None) -> pd.DataFrame:
    """
    Ritorna l'evoluzione storica di un ticker (tutti gli snapshot).
    Se df è fornito, filtra da lì; altrimenti carica da Sheets.
    """
    if df is None:
        df = load_preferiti()
    if df.empty:
        return pd.DataFrame()
    mask = df["ticker"].str.upper() == ticker.upper()
    evo = df[mask].sort_values("data_snapshot").copy()
    return evo


def get_latest_snapshot(ticker: str, df: pd.DataFrame = None) -> Optional[dict]:
    """Ritorna l'ultimo snapshot di un ticker."""
    evo = get_ticker_evolution(ticker, df)
    if evo.empty:
        return None
    return evo.iloc[-1].to_dict()


def get_tracked_tickers(df: pd.DataFrame = None) -> List[str]:
    """Lista dei ticker distinti nei Preferiti."""
    if df is None:
        df = load_preferiti()
    if df.empty:
        return []
    return sorted(df["ticker"].dropna().unique().tolist())


def _safe_num(val):
    """Converte a float sicuro, ritorna stringa vuota se None/NaN."""
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return ""
    try:
        return round(float(val), 6)
    except Exception:
        return ""
