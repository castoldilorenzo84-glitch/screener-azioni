"""
avvisi.py — Messaggio serale su Telegram con le novità del registro.

    python -m motore.avvisi            le novità di stasera
    python -m motore.avvisi --prova    un messaggio di prova con i titoli in portafoglio

Usa le variabili d'ambiente TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID. Se mancano, o se
stasera non è cambiato nulla, non invia niente.
"""

import json
import os
import sys
from html import escape

import requests

from motore.esegui import DATI
from motore.punteggi import NOMI

MOTIVI = {
    "stop": "sceso del 15% dal massimo",
    "tempo": "passati 3 mesi",
    "senza prezzi": "non arrivano più prezzi",
}


def _titolo(p: dict) -> str:
    return f"<b>{escape(p['nome'] or p['ticker'])}</b> ({escape(p['ticker'])})"


def _pct(x: float) -> str:
    return f"{x:+.1%}".replace(".", ",")


def testo(registro: dict) -> str:
    """Il messaggio di stasera, vuoto se non c'è niente di nuovo."""
    entra = [p for p in registro["novita"] if p["tipo"] == "entra"]
    esce = [p for p in registro["novita"] if p["tipo"] == "esce"]
    righe = []
    if entra:
        righe += ["🟢 <b>Entrano</b> (acquisto finto alla prossima apertura)"]
        righe += [f"• {_titolo(p)}, {p['area']}, {NOMI[p['profilo']].lower()}" for p in entra]
    if esce:
        righe += [""] if righe else []
        righe += ["🔴 <b>Escono</b>"]
        for p in esce:
            finora = f": {_pct(p['rendimento'])}, mercato {_pct(p['mercato'])}" if "rendimento" in p else ""
            righe.append(f"• {_titolo(p)}, {MOTIVI[p['motivo']]}{finora}")
    if not righe:
        return ""
    conti = [r for r in registro["riepilogo"] if r["tutte"]]
    if conti:
        righe += ["", "📒 <b>Vantaggio medio sul mercato finora</b>"]
        righe += [f"• {r['area']}, {NOMI[r['profilo']].lower()}: {_pct(r['tutte']['vantaggio'])} "
                  f"({r['aperte']} aperte, {r['chiuse']} chiuse)" for r in conti]
    righe += ["", "<i>Prova con soldi finti: in passato questa classifica non ha battuto il mercato.</i>"]
    return "\n".join(righe)


def testo_prova(registro: dict) -> str:
    """Conferma del collegamento, con ciò che il registro contiene ora."""
    dentro = [p for p in registro["posizioni"] if p["fase"] != "chiusa"]
    return "\n".join(["✅ <b>Telegram è collegato al tuo screener.</b>", "", "Nel registro ora:"]
                     + [f"• {_titolo(p)}, {p['area']}, {NOMI[p['profilo']].lower()}" for p in dentro]
                     + ["", "<i>Acquisti finti. Ti scrivo solo nelle sere in cui cambia qualcosa.</i>"])


def invia(messaggio: str, token: str, chat: str) -> None:
    try:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=20,
                          json={"chat_id": chat, "text": messaggio, "parse_mode": "HTML"})
    except requests.RequestException as e:
        # Il testo dell'errore contiene l'indirizzo, e quindi il token: non va nei log pubblici.
        sys.exit(f"Telegram non risponde ({type(e).__name__})")
    if r.status_code != 200:
        # La descrizione di Telegram spiega il problema (es. "chat not found") e non contiene il token.
        try:
            motivo = r.json().get("description", "")
        except ValueError:
            motivo = ""
        sys.exit(f"Telegram ha rifiutato il messaggio: HTTP {r.status_code} {motivo}")


def main() -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    prova = "--prova" in sys.argv[1:]
    registro = json.loads((DATI / "registro.json").read_text(encoding="utf-8"))
    messaggio = testo_prova(registro) if prova else testo(registro)
    if not messaggio:
        print("Nessuna novità: niente messaggio")
    elif not token or not chat:
        if prova:
            sys.exit("Mancano: " + ", ".join(n for n, v in [("TELEGRAM_BOT_TOKEN", token), ("TELEGRAM_CHAT_ID", chat)] if not v))
        print("Telegram non è configurato: niente messaggio")
    else:
        invia(messaggio, token, chat)
        print("Messaggio inviato")


if __name__ == "__main__":
    main()
