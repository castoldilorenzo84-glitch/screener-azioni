import numpy as np
import pandas as pd
import pytest

from motore import backtest, bilanci, punteggi
from motore.prezzi import leggi_yahoo
from test_motore import serie, universo


def fatto(concetto, inizio, fine, valore, deposito):
    return concetto, inizio, fine, valore, deposito


def tabella(righe):
    t = pd.DataFrame(righe, columns=["concetto", "inizio", "fine", "valore", "deposito"])
    return t.assign(**{c: pd.to_datetime(t[c]) for c in ["inizio", "fine", "deposito"]})


UTILE, AZIONI = "NetIncomeLoss", "WeightedAverageNumberOfDilutedSharesOutstanding"
ESEMPIO = tabella([
    fatto(UTILE, "2019-01-01", "2019-03-31", 10, "2019-05-01"),
    fatto(UTILE, "2019-01-01", "2019-12-31", 100, "2020-02-15"),
    fatto("Assets", None, "2019-12-31", 1000, "2020-02-15"),
    fatto(AZIONI, "2019-01-01", "2019-12-31", 50, "2020-02-15"),
    fatto(UTILE, "2020-01-01", "2020-03-31", 30, "2020-05-01"),
    fatto("Assets", None, "2020-03-31", 1200, "2020-05-01"),
    fatto(AZIONI, "2020-01-01", "2020-03-31", 50, "2020-05-01"),
    # Correzione tardiva dell'anno: conta solo da agosto.
    fatto(UTILE, "2019-01-01", "2019-12-31", 90, "2020-08-01"),
])


M = 1_000_000
ESEMPIO["valore"] *= M


def prezzi_piatti(split=None):
    giorni = pd.bdate_range("2020-01-01", "2021-06-30")
    p = pd.DataFrame({"chiusura": 10.0, "frazionamento": 1.0}, index=giorni)
    if split:
        p.loc[split, "frazionamento"] = 2.0
    return p


def test_ultimi_dodici_mesi():
    s = bilanci.storia(ESEMPIO).set_index("deposito")["utile"]
    assert np.isnan(s["2019-05-01"])          # un solo trimestre non basta
    assert s["2020-02-15"] == 100 * M
    assert s["2020-05-01"] == (100 + 30 - 10) * M
    assert s["2020-08-01"] == (90 + 30 - 10) * M


def test_un_bilancio_vale_dal_giorno_dopo_il_deposito_e_scade():
    f = bilanci.ingredienti(prezzi_piatti(), ESEMPIO, False)["utile_su_prezzo"]
    assert np.isnan(f["2020-02-14"])
    assert f["2020-02-17"] == pytest.approx(100 / 500)
    assert f["2020-05-01"] == pytest.approx(100 / 500)
    assert f["2020-05-04"] == pytest.approx(120 / 500)
    assert np.isnan(f["2020-12-01"])


def test_i_bilanci_non_guardano_il_futuro():
    intero = bilanci.ingredienti(prezzi_piatti(), ESEMPIO, False)
    for taglio in ["2020-03-02", "2020-05-01", "2020-07-31"]:
        passato = bilanci.ingredienti(prezzi_piatti()[:taglio], ESEMPIO[ESEMPIO["deposito"] <= taglio], False)
        pd.testing.assert_frame_equal(passato, intero[:taglio])


def test_frazionamento_dopo_il_deposito():
    f = bilanci.ingredienti(prezzi_piatti(split="2020-04-01"), ESEMPIO, False)["capitale"]
    assert f["2020-03-02"] == f["2020-04-20"] == 10 * 100 * M    # deposito di febbraio: azioni da raddoppiare
    assert f["2020-05-04"] == 10 * 50 * M                        # deposito di maggio: già aggiornate


def test_yahoo_da_chiusura_senza_dividendi_e_frazionamenti():
    giorni = [1598880600 + 86400 * k for k in range(3)]
    q = {c: [10.0, 10.0, 10.0] for c in ["open", "high", "low", "close", "volume"]}
    df = leggi_yahoo({"chart": {"result": [{
        "timestamp": giorni, "meta": {}, "indicators": {"quote": [q], "adjclose": [{"adjclose": [5.0, 5.0, 10.0]}]},
        "events": {"splits": {"x": {"date": giorni[1], "numerator": 4, "denominator": 1}}}}]}}, 0)
    assert list(df["close"]) == [5, 5, 10] and list(df["chiusura"]) == [10, 10, 10]
    assert list(df["frazionamento"]) == [1, 4, 1]


def test_sec_senza_contatto_si_ferma(monkeypatch):
    monkeypatch.delenv("CONTATTO_SEC", raising=False)
    with pytest.raises(bilanci.ErroreBilancio):
        bilanci.Sec()


def test_prova_dei_bilanci_su_dati_casuali():
    nomi = [f"T{i}" for i in range(60)]
    g = np.random.default_rng(0)
    prezzi, fatti = {}, {}
    for i, t in enumerate(nomi):
        prezzi[t] = serie(2000, seme=i).assign(chiusura=lambda d: d["close"], frazionamento=1.0)
        fatti[t] = tabella([r for a in range(2016, 2026) for r in [
            fatto(UTILE, f"{a}-01-01", f"{a}-12-31", g.normal(5, 5), f"{a + 1}-02-15"),
            fatto("NetCashProvidedByUsedInOperatingActivities", f"{a}-01-01", f"{a}-12-31", g.normal(6, 5), f"{a + 1}-02-15"),
            fatto("StockholdersEquity", None, f"{a}-12-31", g.uniform(20, 90), f"{a + 1}-02-15"),
            fatto("Assets", None, f"{a}-12-31", g.uniform(100, 200), f"{a + 1}-02-15"),
            fatto(AZIONI, f"{a}-01-01", f"{a}-12-31", 10 * M, f"{a + 1}-02-15"),
        ]])
    u = universo(nomi).assign(settore="Industrials")
    t = punteggi.assegna_bilanci(punteggi.tabella_mensile(prezzi, u, fatti))
    assert t["bilanci"].notna().any()
    esito = punteggi.valuta(t, ["valore", "bilanci", "valore_bilanci"])
    assert len(esito["risultati"]) == 3 * len(backtest.ORIZZONTI)
    assert "tiene" not in {r["giudizio"] for r in esito["risultati"]}


def test_azioni_depositate_nella_scala_sbagliata():
    sbagliato = ESEMPIO.copy()
    sbagliato.loc[sbagliato["concetto"] == AZIONI, "valore"] /= M
    giusto = bilanci.ingredienti(prezzi_piatti(), ESEMPIO, False)
    pd.testing.assert_frame_equal(bilanci.ingredienti(prezzi_piatti(), sbagliato, False), giusto)
