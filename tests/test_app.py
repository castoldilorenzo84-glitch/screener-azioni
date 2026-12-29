"""Prove dell'app Streamlit senza rete: Google Sheets e Yahoo sono sostituiti."""
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest

from utils import data, notifiche, scoring, storage
from utils.config import TICKER_MAP, pulisci_ticker, settore_standard, valuta

class Foglio:
    """Il minimo di un foglio gspread: righe numerate da 1, intestazione compresa."""

    def __init__(self, righe):
        self.righe = righe

    def get_all_values(self):
        return [[str(c) for c in r] for r in self.righe]

    def get_all_records(self, value_render_option=None):
        assert value_render_option == "UNFORMATTED_VALUE"
        return [dict(zip(self.righe[0], r)) for r in self.righe[1:]]

    def delete_rows(self, n):
        del self.righe[n - 1]

    def append_row(self, r):
        self.righe.append(r)


def test_elimina_solo_il_ticker_scelto(monkeypatch):
    f = Foglio([["ticker", "nome"], ["AAPL", "a"], ["ENI.MI", "b"], ["AAPL", "c"], ["KO", "d"]])
    monkeypatch.setattr(storage, "_get_sheet", lambda: f)
    assert storage.delete_ticker_history("AAPL")
    assert [r[0] for r in f.righe] == ["ticker", "ENI.MI", "KO"]


def test_settori_e_valute():
    assert settore_standard("Financial Services") == "Financials"
    assert settore_standard("Consumer Cyclical") == "Consumer Discretionary"
    assert settore_standard(None) == "N/A"
    assert [valuta(t) for t in ("AAPL", "ENI.MI", "SHEL.L", "NESN.SW")] == ["$", "€", "p ", "CHF "]
    # Le banche si confrontano con il P/E delle banche, non con quello generico.
    assert scoring._calc_fv_quick(pd.Series({"pe": 10, "prezzo": 100, "settore": "Financial Services"})) == 120


def test_liste_senza_doppioni():
    for nome, lista in TICKER_MAP.items():
        assert len(lista) == len(set(lista)), nome


class Ticker:
    info = {}

    def __init__(self, t):
        pass


def test_fondamentali_yahoo(monkeypatch):
    monkeypatch.setattr(data, "get_fmp_key", lambda: "")
    monkeypatch.setattr(data.yf, "Ticker", Ticker)
    monkeypatch.setattr(Ticker, "info", {"dividendYield": 2.5, "debtToEquity": 80, "trailingPE": 12})
    r = data._fetch_single_info("X")
    assert r["div_yield"] == 0.025 and r["de_ratio"] == 0.8
    monkeypatch.setattr(Ticker, "info", {"trailingPE": 12})
    # Un debito sconosciuto non è un debito zero.
    assert data._fetch_single_info("X")["de_ratio"] is None


def storico(*righe):
    df = pd.DataFrame(righe, columns=["score", "tier", "fonte"])
    df["ticker"], df["nome"] = "KO", "Coca-Cola"
    df["data_snapshot"] = pd.date_range("2026-01-01", periods=len(df))
    return df


def test_avvisi_solo_fra_score_confrontabili():
    vecchi_zeri = storico((0.6, "Alta", "watchlist"), (0.0, "—", "aggiornamento"))
    assert notifiche.controlla_alert_preferiti(vecchi_zeri) == []
    misti = storico((0.6, "Alta", "watchlist"), (0.1, "Alta", "aggiornamento"))
    assert notifiche.controlla_alert_preferiti(misti) == []
    veri = storico((0.6, "Alta", "aggiornamento"), (0.1, "Alta", "aggiornamento"))
    assert notifiche.controlla_alert_preferiti(veri)[0]["delta"] == pytest.approx(-0.5)


def test_paper_trading_in_euro(monkeypatch):
    import pathlib
    colonne = ["id", "data_apertura", "ticker", "nome", "direzione", "quantita", "prezzo_entrata",
               "prezzo_uscita", "data_uscita", "stato", "note", "score_entrata"]
    foglio = Foglio([colonne,
                     [1, "2026-01-01 10:00:00", "KO", "", "Long", 10, 50, "", "", "Aperta", "", ""],
                     [2, "2026-01-01 10:00:00", "SHEL.L", "", "Long", 10, 2000, 3000, "2026-02-01 10:00:00", "Chiusa", "", ""]])
    monkeypatch.setattr(storage, "apri_foglio", lambda *a: foglio)
    monkeypatch.setattr(storage, "gdrive_available", lambda: True)
    monkeypatch.setattr(data, "cambi_in_euro", lambda: {"€": 1.0, "$": 0.5, "p ": 0.01})
    # Ultima riga senza prezzo per KO: borsa chiusa quel giorno.
    prezzi = pd.DataFrame({("Close", "KO"): [60.0, np.nan], ("Close", "ENI.MI"): [1.0, 2.0]})
    monkeypatch.setattr(data.yf, "download", lambda *a, **k: prezzi)
    pagina = pathlib.Path(__file__).resolve().parent.parent / "pages" / "paper_trading.py"
    a = AppTest.from_file(str(pagina), default_timeout=30).run()
    assert not a.exception
    metriche = {m.label: m.value for m in a.metric}
    # KO: 10 x 10 $ x 0,5 = 50 €; Shell: 10 x 1000 pence x 0,01 = 100 €
    assert metriche["P&L Totale"] == "€+150.00"
    assert a.dataframe[0].value["P&L %"].iloc[0] == pytest.approx(20)


def test_nomi_della_qualita_dati(monkeypatch):
    # Cambia solo il testo: i codici salvati negli snapshot restano quelli, altrimenti partirebbero falsi avvisi.
    riga = pd.Series({"ret_6m": 0.1, "ret_12m": 0.1, "vol_ann": 0.2, "pe": 10, "roe": 0.1,
                      "de_ratio": 1, "gross_margin": 0.3, "mktcap_M": 50000})
    assert scoring._classify_tier(riga) == "Alta"
    inviati = []
    monkeypatch.setattr(notifiche, "send_message", lambda testo, **k: inviati.append(testo) or True)
    notifiche.invia_digest_top5(pd.DataFrame([{"ticker": "KO", "nome": "Coca", "rank": 1, "score": 0.5, "tier": "Alta"}]))
    assert "🟢 Dati solidi" in inviati[0] and "Alta" not in inviati[0]


def test_pulisce_i_ticker_scritti_dal_telefono():
    casi = {"msft.": "MSFT", " ENI.MI. ": "ENI.MI", "$aapl,": "AAPL", "BRK.B": "BRK-B", "shel.l": "SHEL.L", "": ""}
    assert {k: pulisci_ticker(k) for k in casi} == casi


def test_riprova_chi_resta_vuoto_e_ricorda_solo_le_risposte(monkeypatch):
    BUONA = {"longName": "Buona", "trailingPE": 10, "returnOnEquity": 0.1, "marketCap": 1e9}
    chiamate = []

    class Yahoo:
        def __init__(self, t):
            self.t = t

        @property
        def info(self):
            chiamate.append(self.t)
            # Yahoo rifiuta una volta "INCERTO" con una risposta vuota, e sempre "MAI".
            vuota = self.t == "MAI" or (self.t == "INCERTO" and chiamate.count("INCERTO") == 1)
            return {"trailingPegRatio": None} if vuota else BUONA

    monkeypatch.setattr(data, "get_fmp_key", lambda: "")
    monkeypatch.setattr(data.yf, "Ticker", Yahoo)
    monkeypatch.setattr(data, "PAUSE_RIPROVA", (0, 0))
    prezzi = pd.DataFrame({("Close", t): np.linspace(10, 12, 60) for t in ["OK1", "INCERTO", "MAI"]})
    monkeypatch.setattr(data.yf, "download", lambda *a, **k: prezzi)
    data._info_in_memoria.clear()
    archivio = {}
    monkeypatch.setattr(data, "_archivio", lambda nome: archivio.get(nome, {}))

    def niente(t):
        raise data.fondamentali.ErroreFondamentali(t)
    monkeypatch.setattr(data, "_bilancio_dal_vivo", niente)

    df = data.fetch_watchlist_all(["OK1", "INCERTO", "MAI", "SBAGLIATO"])
    assert df["risposto"].to_dict() == {"OK1": True, "INCERTO": True, "MAI": False, "SBAGLIATO": True}
    assert (chiamate.count("OK1"), chiamate.count("INCERTO"), chiamate.count("MAI")) == (1, 2, 3)
    assert len(data.problemi(df)) == 1 and "MAI" in data.problemi(df)[0]
    # Se Yahoo continua a rifiutare, valgono i bilanci raccolti ogni sera.
    archivio["fondamentali.json"] = {"titoli": {"MAI": {
        "nome": "Mai Spa", "eps": 2.0, "azioni_M": 10.0, "dividendo": 0.6, "roe": 0.2, "de_ratio": 1.0,
        "gross_margin": None, "valuta": "EUR", "al": "2026-09-30"}}}
    archivio["settori.json"] = {"MAI": "Energy"}
    mai = data.fetch_watchlist_all(["OK1", "MAI"]).loc["MAI"]
    assert chiamate.count("OK1") == 1 and chiamate.count("MAI") == 6
    assert (mai["nome"], mai["settore"], mai["pe"], mai["mktcap_M"]) == ("Mai Spa", "Energy", 6, 120)
    data._info_in_memoria.clear()


def test_universe_usa_i_bilanci_della_sera(monkeypatch):
    prezzi = pd.DataFrame({"A.MI": np.linspace(10, 12, 60), "B.MI": np.linspace(10, 12, 60)})
    monkeypatch.setattr(data, "fetch_prices_batch", lambda t: prezzi)
    monkeypatch.setattr(data.yf, "Ticker", None)      # .info non va mai chiamato per interi indici
    monkeypatch.setattr(data, "_archivio", lambda nome: {"titoli": {"A.MI": {
        "nome": "A Spa", "eps": 1.0, "azioni_M": 500.0, "dividendo": 0.0, "roe": 0.2, "de_ratio": 0.5,
        "gross_margin": 0.4, "valuta": "EUR", "al": "2026-09-30"}}} if nome == "fondamentali.json" else {"A.MI": "Energy"})

    def niente(t):
        raise data.fondamentali.ErroreFondamentali(t)
    monkeypatch.setattr(data, "_bilancio_dal_vivo", niente)
    df = scoring.apply_universe_ratings(data.fetch_universe_data(
        pd.DataFrame({"ticker": ["A.MI", "B.MI"], "nome": ["A.MI", "B.MI"], "settore": "N/A"}))).set_index("ticker")
    assert (df.at["A.MI", "nome"], df.at["A.MI", "settore"], df.at["A.MI", "pe"]) == ("A Spa", "Energy", 12)
    assert (df.at["A.MI", "rating"], df.at["B.MI", "rating"]) == ("verde", "giallo")
    assert data.senza_fondamentali(df) == 1
