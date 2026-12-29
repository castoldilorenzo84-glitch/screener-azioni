"""Prove dell'app Streamlit senza rete: Google Sheets e Yahoo sono sostituiti."""
import pathlib

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest

from utils import data, notifiche, scoring, seguiti, simulatore, storage
from viste import comuni
from utils.config import TICKER_MAP, pulisci_ticker, settore_standard, valuta
from utils.price_targets import ScaleOutPlan

class Foglio:
    """Il minimo di un foglio gspread: righe numerate da 1, intestazione compresa."""

    def __init__(self, righe):
        self.righe = righe

    row_count, col_count = 5000, 12

    def get_all_values(self, value_render_option=None):
        return [[c if value_render_option else str(c) for c in r] for r in self.righe]

    def resize(self, rows, cols):
        self.row_count, self.col_count = rows, cols

    def batch_update(self, richieste, value_input_option):
        assert value_input_option == "RAW"
        for r in richieste:
            inizio = r["range"].split(":")[0]
            colonna, riga = ord(inizio[0]) - ord("A"), int(inizio[1:]) - 1
            for n, valori in enumerate(r["values"], start=riga):
                assert n < self.row_count and colonna + len(valori) <= self.col_count
                while len(self.righe) <= n:
                    self.righe.append([])
                self.righe[n] += [""] * (colonna + len(valori) - len(self.righe[n]))
                self.righe[n][colonna:colonna + len(valori)] = valori

    def get_all_records(self, value_render_option=None):
        assert value_render_option == "UNFORMATTED_VALUE"
        return [dict(zip(self.righe[0], r)) for r in self.righe[1:]]

    def delete_rows(self, n):
        del self.righe[n - 1]

    def append_row(self, r):
        self.righe.append(r)

    def insert_row(self, r, n):
        self.righe.insert(n - 1, list(r))

    def append_rows(self, righe):
        self.righe.extend(righe)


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


PAGINA = str(pathlib.Path(__file__).resolve().parent.parent / "pagine" / "portafoglio.py")
VECCHIE = simulatore.COLONNE[:12]   # i fogli creati prima del simulatore


def apri_simulatore(monkeypatch, foglio, prezzo=60.0):
    comuni.st.cache_data.clear()
    if not isinstance(foglio, Exception):
        monkeypatch.setattr(simulatore, "apri_o_spiega", lambda *a: foglio)
    if isinstance(foglio, Foglio):
        monkeypatch.setattr(simulatore, "_browser", lambda dati: "")
    monkeypatch.setattr(storage, "gdrive_available", lambda: foglio is not None)
    monkeypatch.setattr(data, "cambi_in_euro", lambda: {"€": 1.0, "$": 0.5, "p ": 0.01})
    storia = pd.DataFrame({"close": [80.0, 60.0]}, index=pd.to_datetime(["2026-01-05", "2026-01-06"]))
    monkeypatch.setattr(comuni, "_prezzi", lambda t, anni: storia)
    monkeypatch.setattr(comuni, "_adesso", lambda t: (prezzo, pd.Timestamp("2026-01-07 15:00"), True))
    a = AppTest.from_file(PAGINA, default_timeout=30).run()
    assert not a.exception
    return a


def metriche(a):
    return {m.label: m.value for m in a.metric}


def premi(a, nome):
    a = next(b for b in a.button if b.label == nome).click().run()
    assert not a.exception
    return a


def test_simulatore_con_gli_acquisti_vecchi(monkeypatch):
    foglio = Foglio([VECCHIE,
                     [1, "2026-01-01 10:00:00", "KO", "", "Long", 10, 50, "", "", "Aperta", "", ""],
                     [2, "2026-01-01 10:00:00", "SHEL.L", "", "Long", 10, 2000, 3000, 46054, "Chiusa", "", ""]])
    a = apri_simulatore(monkeypatch, foglio)
    # KO: 10 x 10 $ x 0,5 = 50 €; Shell: 10 x 1000 pence x 0,01 = 100 €
    assert metriche(a) == {"Il conto vale": "1.150,00 €", "Guadagno totale": "+150,00 €", "Da spendere": "850,00 €",
                           "Vendite in utile": "1 su 1"}
    assert a.dataframe[0].value["Guadagno %"].iloc[0] == pytest.approx(20)
    # Il massimo dopo l'acquisto è 80: si esce sotto 68, e 60 è già sotto.
    assert a.dataframe[0].value["Esci sotto"].iloc[0] == pytest.approx(68)
    assert any("Sotto il livello di uscita" in e.value for e in a.error)
    # Google aveva trasformato la data di vendita in un numero: 46054 è il 1/2/2026.
    assert any("Giorni" in d.value and d.value["Giorni"].iloc[0] == 30 for d in a.dataframe)


def test_simulatore_compra_e_vende_una_parte(monkeypatch):
    foglio = Foglio([list(VECCHIE)])
    a = apri_simulatore(monkeypatch, foglio, prezzo=40.0)
    a = a.selectbox[0].set_value("KO").run()
    quanto = next(n for n in a.number_input if n.label == "Quanti euro")
    a = quanto.set_value(1000.0).run()   # con la commissione supera i 1000 euro finti
    assert any("Servono 1.001,00 €" in e.value for e in a.error)
    assert next(b for b in a.button if b.label == "Compra").disabled
    a = next(n for n in a.number_input if n.label == "Quanti euro").set_value(200.0).run()
    a = premi(a, "Compra")
    # 10 azioni a 40 $ x 0,5 più 1 € di commissione
    assert foglio.righe[0] == simulatore.COLONNE and foglio.righe[1][5:7] == [10.0, 40.0]
    assert metriche(a)["Da spendere"] == "799,00 €" and metriche(a)["Il conto vale"] == "999,00 €"

    # Il prezzo sale a 60: vende 4 azioni su 10.
    monkeypatch.setattr(comuni, "_adesso", lambda t: (60.0, pd.Timestamp("2026-01-08 15:00"), False))
    a = next(t for t in a.toggle if t.label == "Vendo solo una parte").set_value(True).run()
    a = next(n for n in a.number_input if n.label.startswith("Quante azioni (ne hai 10)")).set_value(4.0).run()
    a = premi(a, "Vendi")
    aperta, chiusa = (dict(zip(simulatore.COLONNE, r)) for r in foglio.righe[1:])
    assert (aperta["stato"], aperta["quantita"], aperta["commissioni"]) == ("Aperta", 6, 0.6)
    assert (chiusa["stato"], chiusa["quantita"], chiusa["commissioni"]) == ("Chiusa", 4, 1.4)
    # Incasso 4 x 60 x 0,5 - 1 = 119; in tutto 10 x 20 x 0,5 = 100 di guadagno meno 2 di commissioni.
    assert metriche(a)["Da spendere"] == "918,00 €" and metriche(a)["Guadagno totale"] == "+98,00 €"

    assert not any(b.label == "Vendi" for b in a.button)   # un secondo tocco non vende il resto
    a = a.selectbox(key="sel_close_1").select_index(0).run()
    a = premi(a, "Vendi")
    assert [r[9] for r in foglio.righe[1:]] == ["Chiusa", "Chiusa"]
    assert metriche(a)["Il conto vale"] == metriche(a)["Da spendere"] == "1.097,00 €"

    # Ricominciare toglie le operazioni dal conto, non dal foglio.
    a = next(t for t in a.toggle if t.label == "Ricomincia da capo").set_value(True).run()
    a = premi(a, "Ricomincia")
    assert metriche(a)["Il conto vale"] == "1.000,00 €" and len(foglio.righe) == 4


def test_simulatore_se_google_non_salva_lo_dice(monkeypatch):
    foglio = Foglio([list(VECCHIE), ["1", "2026-01-01", "KO", "", "Long", 10, 50, "", "", "Aperta", "", ""]])
    a = apri_simulatore(monkeypatch, foglio)
    foglio.righe[1][9] = "Chiusa"   # venduta intanto da un altro dispositivo
    a = premi(a, "Vendi")
    assert any("non è stata salvata" in e.value for e in a.error) and len(foglio.righe) == 2


def test_simulatore_nel_browser(monkeypatch):
    """Il browser finto risponde con quello che ha, come il pezzo JavaScript."""
    memoria = {"testo": "", "risponde": False}

    def browser(dati):
        if dati["testo"] is not None and memoria["testo"] in dati["prima"]:
            memoria["testo"] = dati["testo"]
        return memoria["testo"] if memoria["risponde"] else None
    monkeypatch.setattr(simulatore, "_browser", browser)
    a = apri_simulatore(monkeypatch, None, prezzo=40.0)
    assert not a.metric   # finché il browser non risponde non si mostra un conto vuoto
    memoria["risponde"] = True
    a = a.run()

    def compra(a):
        a = a.selectbox[0].set_value("KO").run()
        a = next(n for n in a.number_input if n.label == "Quanti euro").set_value(200.0).run()
        return premi(a, "Compra")
    a = compra(a)
    assert "KO" in memoria["testo"] and metriche(a)["Da spendere"] == "799,00 €"
    # Un'altra finestra ha svuotato il conto: vale quello che c'è nel browser, senza sovrascriverlo.
    memoria["testo"] = "[]"
    a = a.run()
    assert metriche(a)["Da spendere"] == "1.000,00 €" and memoria["testo"] == "[]"


def browser_finto(monkeypatch):
    memoria = {"testo": ""}

    def browser(dati):
        if dati["testo"] is not None and memoria["testo"] in dati["prima"]:
            memoria["testo"] = dati["testo"]
        return memoria["testo"]
    monkeypatch.setattr(simulatore, "_browser", browser)
    return memoria


def test_simulatore_con_google_da_sistemare(monkeypatch):
    memoria, foglio = browser_finto(monkeypatch), Foglio([list(simulatore.COLONNE)])
    stato = {"guasto": storage.GoogleNonRisponde("L'app non trova il file", True, "SpreadsheetNotFound")}

    def apri(*a):
        if stato["guasto"]:
            raise stato["guasto"]
        return foglio
    monkeypatch.setattr(simulatore, "apri_o_spiega", apri)
    a = apri_simulatore(monkeypatch, stato["guasto"], prezzo=40.0)
    assert any("SpreadsheetNotFound" in w.value for w in a.warning)
    a = a.selectbox[0].set_value("KO").run()
    a = next(n for n in a.number_input if n.label == "Quanti euro").set_value(200.0).run()
    a = premi(a, "Compra")
    assert "KO" in memoria["testo"] and len(foglio.righe) == 1

    # Sistemato Google, l'acquisto fatto nel browser si porta di là una volta sola.
    stato["guasto"] = None
    a = premi(a, "Riprova con Google")
    a = premi(a, "Portale su Google")
    assert [r[2] for r in foglio.righe] == ["ticker", "KO"] and memoria["testo"] == "[]"
    assert metriche(a)["Da spendere"] == "799,00 €"
    assert not any(b.label == "Portale su Google" for b in a.button)


def test_simulatore_con_un_guasto_di_passaggio(monkeypatch):
    browser_finto(monkeypatch)

    def apri(*a):
        raise storage.GoogleNonRisponde
    monkeypatch.setattr(simulatore, "apri_o_spiega", apri)
    a = apri_simulatore(monkeypatch, storage.GoogleNonRisponde())
    assert a.error and not a.metric   # non un conto vuoto al posto di quello vero
    assert metriche(premi(a, "Usa intanto un conto in questo browser"))["Da spendere"] == "1.000,00 €"


def errore_api(codice, messaggio):
    import gspread
    import requests
    r = requests.Response()
    r.status_code = codice
    r._content = simulatore.json.dumps({"error": {"code": codice, "message": messaggio}}).encode()
    return gspread.exceptions.APIError(r)


def test_il_file_mancante_diventa_un_foglio_del_file_principale():
    import gspread

    class Client:
        def __init__(self, esistenti):
            self.esistenti = esistenti

        def open(self, nome):
            if nome in self.esistenti:
                return nome
            raise gspread.SpreadsheetNotFound

        def create(self, nome):
            raise errore_api(403, "The user's Drive storage quota has been exceeded.")
    principale = storage.SHEET_NAME_DEFAULT
    assert storage._apri_file(Client([principale]), "Screener_PaperTrading") == principale
    assert storage._apri_file(Client([principale, "Screener_PaperTrading"]), "Screener_PaperTrading") == "Screener_PaperTrading"
    with pytest.raises(gspread.SpreadsheetNotFound):
        storage._apri_file(Client([]), "Screener_PaperTrading")


def test_motivi_degli_errori_di_google():
    from google.auth.exceptions import RefreshError
    casi = [(RefreshError("invalid_grant"), True, "chiave"), (KeyError("private_key"), True, "incompleta"),
            (errore_api(403, "Google Drive API has not been used in project 1"), True, "autorizzazione"),
            (errore_api(403, "The caller does not have permission"), True, "permesso"),
            (errore_api(429, "Quota exceeded"), False, "non risponde"), (errore_api(503, "x"), False, "non risponde"),
            (ConnectionError(), False, "non risponde")]
    for errore, da_sistemare, parola in casi:
        g = storage._spiega(errore)
        assert g.da_sistemare == da_sistemare and parola in g.motivo, errore


def test_copia_del_simulatore():
    buona = [{"id": "1", "stato": "Aperta", "ticker": "KO", "quantita": 1, "prezzo_entrata": 2.5, "altro": "x"}]
    assert simulatore.leggi_copia(simulatore.json.dumps(buona))[0]["prezzo_entrata"] == 2.5
    for storta in ("ciao", "[]", "{}", '[{"id": "1", "stato": "Aperta", "ticker": "KO", "quantita": "tre"}]',
                   '[{"id": "1", "stato": "Capitale"}]'):
        with pytest.raises(ValueError):
            simulatore.leggi_copia(storta)


def test_due_acquisti_uguali_restano_distinti(monkeypatch):
    # Streamlit riconosce la scelta dal testo: con testi uguali la vendita finirebbe sull'acquisto sbagliato.
    foglio = Foglio([VECCHIE] + [[i, "2026-01-01 10:00:00", "KO", "", "Long", 10, 50, "", "", "Aperta", "", ""]
                                 for i in (1, 2, 3)])
    a = apri_simulatore(monkeypatch, foglio)
    scelta = a.selectbox(key="sel_close_0")
    assert len(set(scelta.options)) == 3
    primo = scelta.value
    a = a.toggle(key=f"mano_v_{primo}_10").set_value(True).run()
    a = a.text_input(key=f"prezzo_v_{primo}_10").input("70").run()
    assert not a.exception and a.selectbox(key="sel_close_0").value == primo
    assert a.text_input(key=f"prezzo_v_{primo}_10").value == "70"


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


@pytest.fixture
def lista_su_google(monkeypatch):
    """Seguiti con un foglio finto. `rotto["si"]` simula Google che non risponde."""
    foglio, rotto = Foglio([["ticker", "data"], ["AAPL", "2026-01-01"], ["KO", "2026-01-02"]]), {"si": False}
    stato = {}
    monkeypatch.setattr(seguiti.st, "session_state", stato)
    monkeypatch.setattr(seguiti, "gdrive_available", lambda: True)
    monkeypatch.setattr(seguiti, "apri_foglio", lambda *a: None if rotto["si"] else foglio)
    return foglio, rotto, stato


def test_seguiti_salvati(lista_su_google):
    foglio, _, stato = lista_su_google
    seguiti.carica()
    assert seguiti.elenco() == ["AAPL", "KO"]
    assert seguiti.aggiungi(["eni.mi", "KO"]) == ["ENI.MI"]
    seguiti.togli(["AAPL"])
    assert [r[0] for r in foglio.righe] == ["ticker", "KO", "ENI.MI"]
    assert seguiti.elenco() == ["KO", "ENI.MI"] and stato["seguiti_stato"] == "salvata"


def test_seguiti_se_google_non_risponde_non_si_perde_niente(lista_su_google):
    foglio, rotto, stato = lista_su_google
    rotto["si"] = True
    seguiti.carica()
    seguiti.aggiungi(["MSFT"])
    assert stato["seguiti_stato"] == "errore" and seguiti.elenco() == ["MSFT"]
    assert len(foglio.righe) == 3   # il foglio non è stato toccato
    rotto["si"] = False
    seguiti.riprova()
    assert seguiti.elenco() == ["AAPL", "KO", "MSFT"] and stato["seguiti_stato"] == "salvata"


def test_google_che_non_risponde_non_e_una_storia_vuota(monkeypatch):
    monkeypatch.setattr(storage, "_get_sheet", lambda: None)
    with pytest.raises(storage.GoogleNonRisponde):
        storage.load_preferiti()


def test_terza_tappa_di_vendita():
    p = ScaleOutPlan("KO", 10, 100, 11, 12, 13, 0.5, 0.5, 0.4)
    assert (p.qty1, p.qty2, p.qty3) == (50, 25, 10)


def test_seguiti_con_foglio_senza_intestazione(lista_su_google):
    foglio, _, stato = lista_su_google
    foglio.righe.clear()
    seguiti.carica()
    seguiti.aggiungi(["MSFT"])
    seguiti.aggiungi(["KO"])
    assert [r[0] for r in foglio.righe] == ["ticker", "MSFT", "KO"] and stato["seguiti_stato"] == "salvata"


@pytest.mark.parametrize("scritto, letto", [("90,5", 90.5), ("90.5", 90.5), ("1.234,50 €", 1234.5), ("", None),
                                            ("abc", None), ("-3", None)])
def test_prezzo_scritto_con_la_virgola(monkeypatch, scritto, letto):
    monkeypatch.setattr(comuni.st, "text_input", lambda *a, **k: scritto)
    monkeypatch.setattr(comuni.st, "error", lambda *a: None)
    assert comuni.chiedi_prezzo("Prezzo", "k") == letto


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
