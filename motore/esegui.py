"""
esegui.py — Comandi del motore.

    python -m motore.esegui sera        prezzi di 3 anni, segnali delle ultime sedute e classifica
    python -m motore.esegui backtest    prezzi di 10 anni e prova storica di segnali e punteggi
    python -m motore.esegui bilanci     prova storica dei bilanci USA (serve CONTATTO_SEC)
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from motore import backtest, bilanci, prezzi, punteggi
from motore.segnali import SEGNALI

DATI = Path(__file__).resolve().parent.parent / "dati"
SEDUTE_RECENTI = 5
MAX_MANCANTI = 0.20


def scarica(universo: pd.DataFrame, anni: int) -> dict:
    tabella, errori = prezzi.scarica_tutti(prezzi.Yahoo(), universo["ticker"], anni)
    print(f"Prezzi scaricati: {len(tabella)} titoli, {len(errori)} senza dati")
    for t, e in sorted(errori.items()):
        print(f"  {t}: {e}")
    # Se manca troppo, meglio tenere i segnali di ieri che pubblicarne di parziali.
    if len(errori) > MAX_MANCANTI * len(universo):
        sys.exit("Troppi titoli senza dati: mi fermo senza aggiornare nulla.")
    return tabella


def segnali_recenti(tabella: pd.DataFrame, universo: pd.DataFrame) -> list:
    info = universo.set_index("ticker")
    righe = []
    for area, blocco in tabella.groupby("area"):
        ultime = sorted(blocco["data"].unique())[-SEDUTE_RECENTI:]
        blocco = blocco[blocco["data"].isin(ultime)]
        for s, dati in SEGNALI.items():
            for _, r in blocco[blocco[s]].iterrows():
                nome = info.at[r["ticker"], "nome"]
                righe.append({
                    "data": str(r["data"].date()), "ticker": r["ticker"],
                    "nome": nome if isinstance(nome, str) else "",
                    "area": area, "segnale": s, "descrizione": dati.nome,
                    "direzione": dati.direzione,
                })
    return sorted(righe, key=lambda r: (r["data"], r["ticker"]), reverse=True)


def scrivi(nome: str, contenuto: dict) -> None:
    contenuto = {"aggiornato": datetime.now(timezone.utc).isoformat(timespec="minutes"), **contenuto}
    testo = json.dumps(contenuto, ensure_ascii=False, indent=1)
    (DATI / nome).write_text(testo + "\n", encoding="utf-8")
    print(f"Scritto dati/{nome}")


def prova_bilanci(tabella: dict, universo: pd.DataFrame) -> None:
    fatti, errori = bilanci.scarica_tutti(bilanci.Sec(), universo["ticker"])
    print(f"Bilanci scaricati: {len(fatti)} titoli, {len(errori)} senza dati: {errori}")
    if len(errori) > MAX_MANCANTI * len(universo):
        sys.exit("Troppi titoli senza bilanci: mi fermo senza aggiornare nulla.")
    mensile = punteggi.assegna_bilanci(punteggi.tabella_mensile(tabella, universo, fatti))
    voci = [*bilanci.INGREDIENTI_BILANCIO, "capitale"]
    validi = mensile[mensile["valore"].notna()]
    ultimi = validi[validi["data"] == validi["data"].max()].set_index("ticker")
    with pd.option_context("display.width", 200, "display.max_columns", None, "display.max_rows", None):
        print("Quota di titoli con ogni voce, per anno")
        print(validi[voci].notna().groupby(validi["data"].dt.year).mean().round(2))
        print(validi[voci].describe(percentiles=[0.01, 0.5, 0.99]).T)
        for soglia, strani in {"sotto 2 miliardi": validi["capitale"] < 2e9, "utile oltre il 50% del valore":
                               validi["utile_su_prezzo"].abs() > 0.5}.items():
            print(soglia, validi[strani].groupby("ticker")["capitale"].agg(["size", "min", "max"]), sep="\n")
        # Controllo a occhio: valori estremi, dove si nascondono gli errori di lettura.
        for v in ["utile_su_prezzo", "patrimonio_su_prezzo", "capitale"]:
            ordine = ultimi[voci].sort_values(v)
            print(pd.concat([ordine.head(6), ordine.dropna(subset=[v]).tail(6)]))
    scrivi("bilanci.json", punteggi.valuta(mensile, ["valore", "bilanci", "valore_bilanci"]))


def main() -> None:
    p = argparse.ArgumentParser(description="Motore di segnali e backtest")
    p.add_argument("comando", choices=["sera", "backtest", "bilanci"])
    p.add_argument("--prezzi", help="file parquet già scaricato, al posto dello scarico")
    p.add_argument("--salva-prezzi", help="dove salvare i prezzi scaricati (parquet)")
    a = p.parse_args()

    universo = pd.read_csv(DATI / "universo.csv")
    if a.comando == "bilanci":
        universo = universo[universo["area"] == "USA"]
    tabella = prezzi.carica(a.prezzi) if a.prezzi else scarica(universo, 3 if a.comando == "sera" else 10)
    if a.salva_prezzi:
        prezzi.salva(tabella, a.salva_prezzi)
    if a.comando == "bilanci":
        prova_bilanci(tabella, universo)
        return
    eventi = backtest.tabella_eventi(tabella, universo)
    if a.comando == "sera":
        scrivi("segnali.json", {"segnali": segnali_recenti(eventi, universo)})
        scrivi("classifica.json", {"titoli": punteggi.classifica(tabella, universo)})
    else:
        scrivi("backtest.json", backtest.valuta(eventi))
        scrivi("punteggi.json", punteggi.valuta(punteggi.tabella_mensile(tabella, universo)))


if __name__ == "__main__":
    main()
