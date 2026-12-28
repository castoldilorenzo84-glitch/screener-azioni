import numpy as np
import pandas as pd
import pytest

from motore import backtest, prezzi
from motore.segnali import SEGNALI, calcola, rsi


def serie(n=900, seme=0, deriva=0.0003):
    g = np.random.default_rng(seme)
    c = 100 * np.exp(np.cumsum(g.normal(deriva, 0.015, n)))
    o = c * np.exp(g.normal(0, 0.006, n))
    h = np.maximum(o, c) * np.exp(np.abs(g.normal(0, 0.005, n)))
    l = np.minimum(o, c) * np.exp(-np.abs(g.normal(0, 0.005, n)))
    v = g.lognormal(14, 0.6, n)
    return pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=v),
                        index=pd.bdate_range("2018-01-01", periods=n))


def universo(tickers):
    return pd.DataFrame({"ticker": tickers, "nome": tickers, "area": "USA", "dal": None})


def test_i_segnali_non_guardano_il_futuro():
    df = serie()
    intero = calcola(df)
    for taglio in (400, 555, 731):
        pd.testing.assert_frame_equal(calcola(df.iloc[:taglio]), intero.iloc[:taglio])


def test_ogni_segnale_scatta_su_dati_casuali():
    tab = backtest.tabella_eventi({f"T{i}": serie(seme=i) for i in range(30)},
                                  universo([f"T{i}" for i in range(30)]))
    assert [s for s in SEGNALI if not tab[s].any()] == []


def test_rsi_ai_limiti():
    assert rsi(pd.Series(np.arange(1.0, 40))).iloc[-1] == 100
    assert rsi(pd.Series(np.arange(40.0, 1, -1))).iloc[-1] == 0


def test_engulfing_costruito_a_mano():
    df = serie(400)
    i = 350
    df.iloc[i - 12:i, :4] = np.array([[x + .5, x + .6, x - .1, x] for x in np.linspace(100, 90, 12)])
    df.iloc[i, :4] = [89.5, 93, 89, 92.5]
    assert calcola(df)["engulfing_rialzo"].iloc[i]


def test_rendimento_dal_giorno_dopo():
    df = serie()
    t = backtest.tabella_eventi({"A": df}, universo(["A"]))
    atteso = df["close"].iloc[500 + 21] / df["open"].iloc[501] - 1
    assert t["r_1m"].iloc[500] == pytest.approx(atteso)


def test_backtest_non_promuove_il_caso():
    nomi = [f"T{i}" for i in range(60)]
    t = backtest.tabella_eventi({n: serie(2500, i) for i, n in enumerate(nomi)}, universo(nomi))
    esito = backtest.valuta(t)
    assert sum(r["giudizio"] == "tiene" for r in esito["risultati"]) <= 1


def test_backtest_riconosce_un_vantaggio_vero():
    nomi = [f"T{i}" for i in range(40)]
    dati = {}
    for i, n in enumerate(nomi):
        df = serie(2500, i)
        spinta = calcola(df)["volume_acquisto"].astype(float).shift(1).rolling(20, min_periods=1).sum()
        k = np.exp((0.003 * spinta.fillna(0)).cumsum())
        df[["open", "high", "low", "close"]] = df[["open", "high", "low", "close"]].mul(k, axis=0)
        dati[n] = df
    esito = backtest.valuta(backtest.tabella_eventi(dati, universo(nomi)))
    trovato = [r for r in esito["risultati"] if r["segnale"] == "volume_acquisto" and r["orizzonte"] == "1m"]
    assert trovato[0]["giudizio"] == "tiene"


def risposta_yahoo(chiusura):
    giorno = 86400
    ts = [1_700_000_000 + i * giorno for i in range(4)]
    return {"chart": {"result": [{
        "timestamp": ts,
        "meta": {"gmtoffset": 0, "currentTradingPeriod": {"regular": {"end": ts[-1] + chiusura}}},
        "indicators": {
            "quote": [{"open": [10, None, 10, 10], "high": [11, None, 11, 11], "low": [9, None, 9, 9],
                       "close": [10, None, 10, 10], "volume": [5, None, 5, 5]}],
            "adjclose": [{"adjclose": [5, None, 10, 10]}]}}]}}, ts[-1]


def test_yahoo_rettifica_e_scarta_la_seduta_aperta():
    dati, ultimo = risposta_yahoo(3600)
    aperto = prezzi.leggi_yahoo(dati, ultimo + 60)
    chiuso = prezzi.leggi_yahoo(dati, ultimo + 7200)
    assert len(aperto) == 2 and len(chiuso) == 3
    assert chiuso["open"].iloc[0] == 5 and chiuso["high"].iloc[0] == 5.5


def test_yahoo_scarta_la_riga_di_un_giorno_festivo():
    dati, ultimo = risposta_yahoo(-86400 + 3600)
    assert len(prezzi.leggi_yahoo(dati, ultimo + 60)) == 2


def test_un_ticker_senza_dati_non_ferma_gli_altri():
    class Finta:
        def scarica(self, t, anni):
            if t == "NO":
                raise prezzi.ErroreFonte("HTTP 404")
            return serie(10)
    ok, errori = prezzi.scarica_tutti(Finta(), ["A", "NO", "B"], 1)
    assert list(ok) == ["A", "B"] and errori == {"NO": "HTTP 404"}
