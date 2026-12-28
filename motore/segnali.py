"""
segnali.py — Segnali tecnici calcolati sulle chiusure giornaliere.

Ogni segnale è un evento: è vero solo nel giorno in cui scatta, e usa soltanto
dati fino alla chiusura di quel giorno.
"""

from typing import Dict, NamedTuple

import numpy as np
import pandas as pd


class Segnale(NamedTuple):
    nome: str
    famiglia: str
    direzione: int  # +1 rialzista, -1 ribassista


SEGNALI: Dict[str, Segnale] = {
    "incrocio_oro":       Segnale("Media 50 sopra media 200", "Medie mobili", +1),
    "incrocio_morte":     Segnale("Media 50 sotto media 200", "Medie mobili", -1),
    "sopra_media200":     Segnale("Prezzo torna sopra media 200", "Medie mobili", +1),
    "sotto_media200":     Segnale("Prezzo scende sotto media 200", "Medie mobili", -1),
    "momentum_alto":      Segnale("Momentum 12 mesi nel 20% migliore", "Momentum", +1),
    "momentum_basso":     Segnale("Momentum 12 mesi nel 20% peggiore", "Momentum", -1),
    "macd_su":            Segnale("MACD incrocia al rialzo", "Momentum", +1),
    "macd_giu":           Segnale("MACD incrocia al ribasso", "Momentum", -1),
    "massimo_52s":        Segnale("Nuovo massimo a 52 settimane", "Momentum", +1),
    "rsi_esce_ipervenduto": Segnale("RSI risale sopra 30", "RSI", +1),
    "rsi_esce_ipercomprato": Segnale("RSI scende sotto 70", "RSI", -1),
    "volume_acquisto":    Segnale("Volume doppio in giornata positiva", "Volumi", +1),
    "volume_vendita":     Segnale("Volume doppio in giornata negativa", "Volumi", -1),
    "flusso_su":          Segnale("Flusso di denaro (CMF) diventa positivo", "Volumi", +1),
    "flusso_giu":         Segnale("Flusso di denaro (CMF) diventa negativo", "Volumi", -1),
    "martello":           Segnale("Candela martello", "Candele", +1),
    "stella_cadente":     Segnale("Candela stella cadente", "Candele", -1),
    "engulfing_rialzo":   Segnale("Engulfing rialzista", "Candele", +1),
    "engulfing_ribasso":  Segnale("Engulfing ribassista", "Candele", -1),
    "stella_mattino":     Segnale("Stella del mattino", "Candele", +1),
    "stella_sera":        Segnale("Stella della sera", "Candele", -1),
}

STORIA_MINIMA = 253  # sedute necessarie prima di accettare un segnale


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """RSI con la media di Wilder."""
    delta = close.diff()
    su = delta.clip(lower=0).ewm(alpha=1 / n, min_periods=n, adjust=False).mean()
    giu = (-delta.clip(upper=0)).ewm(alpha=1 / n, min_periods=n, adjust=False).mean()
    return 100 * su / (su + giu)


def _sale(a: pd.Series, b) -> pd.Series:
    """a passa da non sopra b a sopra b."""
    b = b if isinstance(b, pd.Series) else pd.Series(b, index=a.index)
    return (a > b) & (a.shift(1) <= b.shift(1))


def _scende(a: pd.Series, b) -> pd.Series:
    b = b if isinstance(b, pd.Series) else pd.Series(b, index=a.index)
    return (a < b) & (a.shift(1) >= b.shift(1))


def calcola(df: pd.DataFrame) -> pd.DataFrame:
    """
    Segnali di un titolo, una colonna booleana ciascuno, più `momentum` (numero).
    I due segnali di momentum confrontano i titoli fra loro: li aggiunge
    `aggiungi_momentum`.
    """
    o, h, l, c, v = (df[x] for x in ["open", "high", "low", "close", "volume"])
    s = pd.DataFrame(index=df.index)

    m50, m200 = c.rolling(50).mean(), c.rolling(200).mean()
    s["incrocio_oro"] = _sale(m50, m200)
    s["incrocio_morte"] = _scende(m50, m200)
    s["sopra_media200"] = _sale(c, m200)
    s["sotto_media200"] = _scende(c, m200)

    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    linea = macd.ewm(span=9, adjust=False).mean()
    s["macd_su"] = _sale(macd, linea)
    s["macd_giu"] = _scende(macd, linea)

    # Primo massimo annuale dopo almeno 21 sedute senza: evita di contare ogni giorno di un rialzo.
    massimo = c >= c.rolling(252).max()
    s["massimo_52s"] = massimo & (massimo.shift(1).rolling(21).sum() == 0)

    forza = rsi(c)
    s["rsi_esce_ipervenduto"] = _sale(forza, 30)
    s["rsi_esce_ipercomprato"] = _scende(forza, 70)

    volume_doppio = v > 2 * v.shift(1).rolling(20).mean()
    s["volume_acquisto"] = volume_doppio & (c > c.shift(1)) & (c > o)
    s["volume_vendita"] = volume_doppio & (c < c.shift(1)) & (c < o)
    escursione = (h - l).replace(0, np.nan)
    pressione = (((c - l) - (h - c)) / escursione).fillna(0) * v
    cmf = pressione.rolling(20).sum() / v.rolling(20).sum().replace(0, np.nan)
    s["flusso_su"] = _sale(cmf, 0.0)
    s["flusso_giu"] = _scende(cmf, 0.0)

    corpo = (c - o).abs()
    media_corpo = corpo.shift(1).rolling(20).mean()
    ombra_su, ombra_giu = h - np.maximum(o, c), np.minimum(o, c) - l
    # Le figure di inversione valgono solo dopo un movimento contrario.
    in_calo, in_salita = c.shift(1) < c.shift(11), c.shift(1) > c.shift(11)
    piccolo = (corpo > 0) & (corpo < media_corpo)
    s["martello"] = in_calo & piccolo & (ombra_giu >= 2 * corpo) & (ombra_su <= 0.5 * corpo)
    s["stella_cadente"] = in_salita & piccolo & (ombra_su >= 2 * corpo) & (ombra_giu <= 0.5 * corpo)
    o1, c1 = o.shift(1), c.shift(1)
    grande = corpo > media_corpo
    s["engulfing_rialzo"] = in_calo & grande & (c1 < o1) & (c > o) & (o <= c1) & (c >= o1)
    s["engulfing_ribasso"] = in_salita & grande & (c1 > o1) & (c < o) & (o >= c1) & (c <= o1)
    o2, c2, corpo2 = o.shift(2), c.shift(2), corpo.shift(2)
    base = (corpo2 > media_corpo.shift(2)) & (corpo.shift(1) < 0.5 * corpo2)
    prima_calo, prima_salita = c.shift(3) < c.shift(13), c.shift(3) > c.shift(13)
    meta = (o2 + c2) / 2
    s["stella_mattino"] = prima_calo & base & (c2 < o2) & (c > o) & (c > meta) & (np.maximum(o1, c1) < meta)
    s["stella_sera"] = prima_salita & base & (c2 > o2) & (c < o) & (c < meta) & (np.minimum(o1, c1) > meta)

    s = s.astype(bool)
    s.iloc[:STORIA_MINIMA] = False
    # Rendimento a 12 mesi escluso l'ultimo mese, la definizione classica del momentum.
    s["momentum"] = c.shift(21) / c.shift(252) - 1
    return s


def aggiungi_momentum(tabella: pd.DataFrame) -> pd.DataFrame:
    """
    Aggiunge momentum_alto e momentum_basso a una tabella lunga con colonne
    data, area, momentum, valido. La classifica si fa per area, alla prima seduta del mese.
    """
    validi = tabella["momentum"].where(tabella["valido"])
    rango = validi.groupby([tabella["area"], tabella["data"]]).rank(pct=True)
    mese = tabella["data"].dt.to_period("M")
    prima = tabella["data"] == tabella.groupby([tabella["area"], mese])["data"].transform("min")
    tabella["momentum_alto"] = prima & (rango > 0.8)
    tabella["momentum_basso"] = prima & (rango <= 0.2)
    return tabella
