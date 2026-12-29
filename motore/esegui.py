"""
esegui.py — Comandi del motore.

    python -m motore.esegui sera        prezzi di 3 anni, segnali delle ultime sedute, classifica, schede e registro
    python -m motore.esegui backtest    prezzi di 10 anni e prova storica di segnali e punteggi
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from motore import backtest, prezzi, punteggi, registro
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


def scrivi(nome: str, contenuto: dict, compatto: bool = False) -> None:
    contenuto = {"aggiornato": datetime.now(timezone.utc).isoformat(timespec="minutes"), **contenuto}
    testo = json.dumps(contenuto, ensure_ascii=False, indent=None if compatto else 1,
                       separators=(",", ":") if compatto else None)
    (DATI / nome).write_text(testo + "\n", encoding="utf-8")
    print(f"Scritto dati/{nome}")


def main() -> None:
    p = argparse.ArgumentParser(description="Motore di segnali e backtest")
    p.add_argument("comando", choices=["sera", "backtest"])
    p.add_argument("--prezzi", help="file parquet già scaricato, al posto dello scarico")
    p.add_argument("--salva-prezzi", help="dove salvare i prezzi scaricati (parquet)")
    a = p.parse_args()

    universo = pd.read_csv(DATI / "universo.csv")
    tabella = prezzi.carica(a.prezzi) if a.prezzi else scarica(universo, 3 if a.comando == "sera" else 10)
    if a.salva_prezzi:
        prezzi.salva(tabella, a.salva_prezzi)
    eventi = backtest.tabella_eventi(tabella, universo)
    if a.comando == "sera":
        scrivi("segnali.json", {"segnali": segnali_recenti(eventi, universo)})
        oggi = punteggi.oggi(tabella, universo)
        titoli = punteggi.classifica(oggi, universo)
        scrivi("classifica.json", {"titoli": titoli})
        scrivi("schede.json", punteggi.schede(oggi), compatto=True)
        f = DATI / "registro.json"
        ieri = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
        scrivi("registro.json", registro.aggiorna(ieri, tabella, titoli))
    else:
        scrivi("backtest.json", backtest.valuta(eventi))
        scrivi("punteggi.json", punteggi.valuta(punteggi.tabella_mensile(tabella, universo)))


if __name__ == "__main__":
    main()
