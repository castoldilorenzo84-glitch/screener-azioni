import json

import numpy as np
import pandas as pd
import pytest

from motore import avvisi, punteggi, registro
from test_motore import serie, universo


def test_stesse_regole_della_prova_storica():
    df = serie(700, seme=3)
    atteso = punteggi.con_stop(df, registro.SEDUTE)
    motivi = set()
    for i in range(0, 700 - registro.SEDUTE, 7):
        s = registro.stato(df, str(df.index[i].date()))
        assert s["fase"] == "chiusa"
        assert s["rendimento"] == pytest.approx(atteso[i], abs=1e-4)
        motivi.add(s["motivo"])
    assert motivi == {"stop", "tempo"}


def simula(sere, da=600):
    """Il registro sera per sera, con i soli prezzi noti ogni sera."""
    prezzi = {f"T{i:02d}": serie(700, seme=i) for i in range(40)}
    u, r, storia = universo(list(prezzi)), None, []
    for k in range(da, da + sere):
        noti = {t: d.iloc[:k] for t, d in prezzi.items()}
        r = json.loads(json.dumps(registro.aggiorna(r, noti, punteggi.classifica(punteggi.oggi(noti, u), u)), allow_nan=False))
        storia.append(r)
    return prezzi, u, storia


def test_una_entrata_per_sera_e_mai_oltre_i_posti():
    _, _, storia = simula(90)
    for profilo in punteggi.PUNTEGGI:
        for r in storia:
            sue = [p for p in r["posizioni"] if p["profilo"] == profilo and p["fase"] != "chiusa"]
            assert len(sue) <= registro.POSTI and len({p["ticker"] for p in sue}) == len(sue)
            assert sum(n["tipo"] == "entra" and n["profilo"] == profilo for n in r["novita"]) <= 1
    # Ogni uscita si annuncia una volta sola.
    uscite = [(n["profilo"], n["ticker"], n["scelto"]) for r in storia for n in r["novita"] if n["tipo"] == "esce"]
    assert uscite and len(uscite) == len(set(uscite))
    chiuse = [p for p in storia[-1]["posizioni"] if p["fase"] == "chiusa"]
    assert {(p["profilo"], p["ticker"], p["scelto"]) for p in chiuse} <= set(uscite)


def test_ripetere_la_sera_non_cambia_nulla():
    prezzi, u, storia = simula(5)
    noti = {t: d.iloc[:604] for t, d in prezzi.items()}
    ancora = registro.aggiorna(storia[-1], noti, punteggi.classifica(punteggi.oggi(noti, u), u))
    assert ancora["novita"] == []
    assert ancora["posizioni"] == storia[-1]["posizioni"]


def test_titolo_senza_prezzi_si_chiude():
    prezzi, u, storia = simula(10)
    sparito = storia[-1]["posizioni"][0]["ticker"]
    noti = {t: d.iloc[:630] for t, d in prezzi.items() if t != sparito}
    r = registro.aggiorna(storia[-1], noti, punteggi.classifica(punteggi.oggi(noti, u), u))
    p = next(p for p in r["posizioni"] if p["ticker"] == sparito)
    assert (p["fase"], p["motivo"]) == ("chiusa", "senza prezzi")


def test_messaggio():
    p = {"ticker": "T", "nome": "A & B", "area": "USA", "profilo": "spinta", "scelto": "2026-01-01"}
    r = {"novita": [{"tipo": "entra", **p},
                    {"tipo": "esce", **p, "motivo": "stop", "rendimento": -0.151, "mercato": 0.02}],
         "riepilogo": []}
    t = avvisi.testo(r)
    assert "A &amp; B" in t and "-15,1%" in t and "+2,0%" in t
    assert avvisi.testo({"novita": [], "riepilogo": []}) == ""


def test_il_token_non_finisce_nei_log(monkeypatch):
    def cade(url, **k):
        raise avvisi.requests.ConnectionError(url)
    monkeypatch.setattr(avvisi.requests, "post", cade)
    with pytest.raises(SystemExit) as e:
        avvisi.invia("x", "SEGRETO", "1")
    assert "SEGRETO" not in str(e.value)
