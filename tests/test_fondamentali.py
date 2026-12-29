import pandas as pd
import pytest

from motore import fondamentali as f

OGGI = pd.Timestamp("2026-12-29")
G = lambda giorno: int(pd.Timestamp(giorno).timestamp())


def voci(**extra):
    base = {
        "trailing" + f.UTILE: ("2026-09-30", "USD", 200e6),
        "trailingOperatingRevenue": ("2026-09-30", "USD", 1000e6),
        "trailingGrossProfit": ("2026-09-30", "USD", 400e6),
        "quarterlyStockholdersEquity": ("2026-09-30", "USD", 800e6),
        "quarterlyTotalDebt": ("2026-09-30", "USD", 400e6),
        "annualTotalDebt": ("2025-12-31", "USD", 500e6),
        "quarterlyOrdinarySharesNumber": ("2026-09-30", "USD", 100e6),
    }
    return {k: (pd.Timestamp(d), v, x) for k, (d, v, x) in {**base, **extra}.items()}


def grafico(valuta="USD", **eventi):
    return {"meta": {"currency": valuta, "longName": "A &amp; B"}, "events": eventi}


def cambio(da, a):
    return {("USD", "USD"): 1, ("USD", "GBP"): 0.8}[(da, a)]


def test_rapporti():
    d = f.calcola(voci(), grafico(dividends={"x": {"amount": 0.5}, "y": {"amount": 0.5}}), cambio, OGGI)
    assert (d["nome"], d["eps"], d["azioni_M"], d["roe"], d["de_ratio"], d["gross_margin"]) == (
        "A & B", 2, 100, 0.25, 0.5, 0.4)
    assert f.con_prezzo(d, 20) == {"pe": 10, "mktcap_M": 2000, "div_yield": 0.05,
                                   "roe": 0.25, "de_ratio": 0.5, "gross_margin": 0.4}
    assert f.con_prezzo(d, None)["pe"] is None and f.con_prezzo(d, float("nan"))["mktcap_M"] is None
    assert set(f.con_prezzo(None, 20).values()) == {None}


def test_londra_in_pence_con_bilancio_in_dollari():
    d = f.calcola(voci(), grafico("GBp"), cambio, OGGI)
    assert d["eps"] == pytest.approx(160)               # 2 $ = 1,60 £ = 160 pence
    prezzo = f.con_prezzo(d, 1600)
    assert prezzo["pe"] == pytest.approx(10) and prezzo["mktcap_M"] == pytest.approx(1600)


def test_frazionamento_dopo_il_bilancio():
    s = {"numerator": 4, "denominator": 1}
    dopo = f.calcola(voci(), grafico(splits={"x": {"date": G("2026-11-02"), **s}}), cambio, OGGI)
    prima = f.calcola(voci(), grafico(splits={"x": {"date": G("2026-05-04"), **s}}), cambio, OGGI)
    assert (dopo["azioni_M"], dopo["eps"], prima["azioni_M"]) == (400, 0.5, 100)


def test_casi_limite():
    perdita = f.calcola(voci(**{"trailing" + f.UTILE: ("2026-09-30", "USD", -50e6)}), grafico(), cambio, OGGI)
    assert f.con_prezzo(perdita, 20)["pe"] is None and perdita["roe"] < 0
    parziale = f.calcola(voci(quarterlyTotalDebt=("2026-09-30", "USD", 5e6)), grafico(), cambio, OGGI)
    assert parziale["de_ratio"] == 500 / 800
    negativo = f.calcola(voci(quarterlyStockholdersEquity=("2026-09-30", "USD", -1e6)), grafico(), cambio, OGGI)
    assert negativo["roe"] is None and negativo["de_ratio"] is None
    with pytest.raises(f.ErroreFondamentali):
        f.calcola(voci(), grafico(), cambio, OGGI + pd.Timedelta(days=900))
