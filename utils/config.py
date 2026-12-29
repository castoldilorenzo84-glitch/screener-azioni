"""
config.py — Configurazione globale dello screener
Contiene: parametri scoring, definizioni indici, ticker europei hardcoded.
"""

import re

# ══════════════════════════════════════════════
# PARAMETRI MODELLO DI SCORING (Watchlist)
# ══════════════════════════════════════════════

SCORING_WEIGHTS = {
    "mom_6m":   0.20,   # Momentum 6 mesi
    "mom_12m":  0.15,   # Momentum 12 mesi
    "roe":      0.10,   # Return on Equity
    "de_inv":   0.10,   # Debt/Equity inverso (meno debito = meglio)
    "margin":   0.10,   # Gross Margin
    "lowvol":   0.15,   # Bassa volatilità (inverso)
    "pe_inv":   0.10,   # P/E inverso (non troppo caro)
    "div_yld":  0.10,   # Dividend Yield
}

ZSCORE_CAP = 3.0        # Clip z-score a ±3 (elimina outlier)
MCAP_MIN_M  = 2000      # Market cap minima in milioni USD
VOL_MAX_PCT = 0.60      # Volatilità massima annualizzata (60%)
RET12M_MIN  = -0.30     # Rendimento 12M minimo per tier "Alta"

# ══════════════════════════════════════════════
# PRE-FILTRO UNIVERSE (colori semaforo)
# ══════════════════════════════════════════════

PREFILTER = {
    "verde": {
        "pe_min": 5, "pe_max": 35,
        "roe_min": 0.08,
        "de_max": 1.5,
        "mom6m_min": 0.0,
        "mcap_min_M": 2000,
    },
    "rosso": {
        "pe_max_abs": 60,       # P/E > 60 o negativo
        "roe_min_abs": 0.0,     # ROE negativo
        "de_max_abs": 3.0,      # D/E > 3
        "ret12m_min_abs": -0.30,# Crollo > 30%
    }
}

# ══════════════════════════════════════════════
# SETTORI: ogni fonte li chiama in modo diverso
# ══════════════════════════════════════════════

SETTORI_ALIAS = {
    "information technology": "Technology",
    "health care":            "Healthcare",
    "financial services":     "Financials",
    "financial":              "Financials",
    "consumer cyclical":      "Consumer Discretionary",
    "consumer disc.":         "Consumer Discretionary",
    "consumer defensive":     "Consumer Staples",
    "basic materials":        "Materials",
    "communication services": "Communication",
}


def settore_standard(nome) -> str:
    """Riporta il settore ai nomi usati dall'app (es. "Financial Services" → "Financials")."""
    testo = str(nome or "N/A").strip()
    return SETTORI_ALIAS.get(testo.lower(), testo)


def pulisci_ticker(testo: str) -> str:
    """
    Ticker come lo vuole Yahoo. Toglie la punteggiatura ai bordi (la tastiera del telefono
    aggiunge un punto dopo due spazi) e scrive BRK.B come BRK-B.
    """
    t = str(testo).strip(" .,;:'\"$").upper()
    return re.sub(r"^([A-Z]+)\.([AB])$", r"\1-\2", t)


def valuta(ticker: str) -> str:
    """Simbolo della valuta in cui è quotato il titolo. Londra quota in pence."""
    if "." not in str(ticker):
        return "$"
    return {"L": "p ", "SW": "CHF "}.get(str(ticker).rsplit(".", 1)[1], "€")


# ══════════════════════════════════════════════
# STRUTTURA MERCATI E INDICI
# ══════════════════════════════════════════════

MERCATI = {
    "🇺🇸 USA": {
        "indici": ["S&P 500", "Nasdaq 100", "Dow Jones 30", "Russell 2000 (selezione)"],
        "valuta": "USD",
        "suffisso_yf": "",
    },
    "🇩🇪 Germania (DAX)": {
        "indici": ["DAX 40"],
        "valuta": "EUR",
        "suffisso_yf": ".DE",
    },
    "🇬🇧 UK (FTSE)": {
        "indici": ["FTSE 100"],
        "valuta": "GBP",
        "suffisso_yf": ".L",
    },
    "🇫🇷 Francia (CAC)": {
        "indici": ["CAC 40"],
        "valuta": "EUR",
        "suffisso_yf": ".PA",
    },
    "🇮🇹 Italia (MIB)": {
        "indici": ["FTSE MIB", "Euronext Milan (selezione)"],
        "valuta": "EUR",
        "suffisso_yf": ".MI",
    },
    "🇳🇱 Olanda (AEX)": {
        "indici": ["AEX 25"],
        "valuta": "EUR",
        "suffisso_yf": ".AS",
    },
    "🇪🇸 Spagna (IBEX)": {
        "indici": ["IBEX 35"],
        "valuta": "EUR",
        "suffisso_yf": ".MC",
    },
}

# ══════════════════════════════════════════════
# TICKER HARDCODED PER INDICI EUROPEI + DOW JONES
# (S&P 500 e Nasdaq 100 vengono da Wikipedia)
# ══════════════════════════════════════════════

TICKERS_DOW30 = [
    "AAPL","AMGN","AXP","BA","CAT","CRM","CSCO","CVX",
    "DIS","SHW","GS","HD","HON","IBM","JNJ","JPM",
    "KO","MCD","MMM","MRK","MSFT","NKE","PG","TRV",
    "UNH","V","VZ","WMT","NVDA","AMZN",
]

TICKERS_RUSSELL200 = [
    "SMCI","RBLX","LYFT","AFRM","ASAN","BILL","CLOV","DKNG",
    "FROG","GTLB","IONQ","JOBY","LOVE","MNDY","NCNO","OUST",
    "PLMR","QLYS","RELY","TDUP","UPST","WDAY","XMTR","YEXT",
    "ZETA","BARK","DOCS","FRSH","GDRX","HIMS","INVA","KROS",
    "MAPS","OPEN","PTLO","QUBT","RXRX","SANA","EVER","TASK",
    "TLRY","ENVX","HALO","IOVA","JMIA","KIDS","LIDR","NRIX",
    "OPRX","PHAT","SIBN","TELA","VNDA","XNCR","ALTO","BLNK",
    "CRIS","ESTA","HRMY","IMTX","LQDA","MGNI","ORGO","QURE",
    "RCUS","SNDL","URGN","VLRS","WKHS","XBIT","ZYME","ATRC",
    "DCBO","EVFM","GEVO","HOWL","JANX","LMND","NKTR","OFIX",
    "QDEL","RGEN","SEER","TPVG","UTHR","VNET","WOOF","XAIR",
    "YCBD","CHRS","DFIN","FENC","IDCC","JBSS","LKFN","NBTB",
    "OCFC","PFIS","QCRH","RBCAA","SBCF","TRMK","UVSP","VLGEA",
    "WABC","ZION","ABCB","BSVN","CASS","DCOM","EGBN","FFIN",
    "HAFC","ITIC","JOUT","KFRC","LCNB","MFIN","OVBC","PFBX",
    "QFIN","RBKB","TCBK","UNTY","WASH","AMSF","FCNCA","GABC",
    "HOPE","ISTR","JFBC","KRNY",
]

TICKERS_DAX40 = [
    "ADS.DE","AIR.DE","ALV.DE","BAS.DE","BAYN.DE","BEI.DE","BMW.DE","BNR.DE",
    "CON.DE","DB1.DE","DBK.DE","DHL.DE","DTE.DE","EOAN.DE","FME.DE","FRE.DE",
    "HEI.DE","HEN3.DE","HNR1.DE","IFX.DE","LIN.DE","MBG.DE","MRK.DE","MTX.DE",
    "MUV2.DE","P911.DE","PAH3.DE","PUM.DE","QIA.DE","RHM.DE","RWE.DE","SAP.DE",
    "SHL.DE","SIE.DE","SY1.DE","VNA.DE","VOW3.DE","ZAL.DE","ENR.DE","CBK.DE",
    "SRT3.DE","G1A.DE",
]

TICKERS_FTSE100 = [
    "AZN.L","SHEL.L","HSBA.L","ULVR.L","BP.L","GSK.L","RIO.L","BATS.L",
    "LSEG.L","NG.L","VOD.L","DGE.L","GLEN.L","BARC.L","LLOY.L","REL.L",
    "NWG.L","PRU.L","IMB.L","AAL.L","EXPN.L","RR.L","STAN.L","TSCO.L",
    "PSON.L","SGE.L","BA.L","ABF.L","WPP.L","HIK.L","HLN.L","HLMA.L",
    "IHG.L","KGF.L","NXT.L","OCDO.L","RTO.L","SGRO.L","SMIN.L","SMT.L",
    "SN.L","SSE.L","SVT.L","WEIR.L","III.L","CRDA.L","LAND.L","MNG.L",
    "PSN.L","JD.L","MKS.L","RKT.L","UTG.L","CCH.L","DCC.L","FRAS.L",
    "WTB.L","ENT.L","IMI.L","RS1.L","CPG.L","ITRK.L","PAG.L","MNDI.L",
    "AUTO.L","BNZL.L","BWY.L","CNA.L","DPLM.L","EZJ.L","HWDN.L","IGG.L",
    "JMAT.L","LMP.L","MSLH.L","SPX.L","TBCG.L","TRIG.L","UU.L","VCT.L",
    "WISE.L","OXIG.L","BT-A.L","BTRW.L","ANTO.L","ADM.L","AV.L","LGEN.L",
    "INF.L","ICG.L","HSX.L","AAF.L","EDV.L","FRES.L",
]

TICKERS_CAC40 = [
    "AI.PA","AIR.PA","ALO.PA","BN.PA","BNP.PA","CA.PA","CAP.PA","DG.PA",
    "DSY.PA","ENGI.PA","EL.PA","GLE.PA","HO.PA","KER.PA","LR.PA","MC.PA",
    "ML.PA","ORA.PA","RI.PA","RMS.PA","RNO.PA","SAF.PA","SAN.PA","SGO.PA",
    "SU.PA","TTE.PA","VIE.PA","VIV.PA","FR.PA","PUB.PA","SW.PA","AC.PA",
    "WLN.PA","TE.PA","RCO.PA","TFI.PA","URW.PA","CS.PA","STLAP.PA","STMPA.PA",
]

TICKERS_FTSEMIB = [
    "A2A.MI","AMP.MI","AZM.MI","BAMI.MI","CPR.MI","ENEL.MI","ENI.MI","ERG.MI",
    "FBK.MI","G.MI","HER.MI","ISP.MI","LDO.MI","MB.MI","MONC.MI","NEXI.MI",
    "PRY.MI","PST.MI","RACE.MI","SRG.MI","TEN.MI","TIT.MI","TRN.MI","UCG.MI",
    "SFER.MI","SPM.MI","DIA.MI","INW.MI","PIRC.MI","BGN.MI","BMED.MI","SFL.MI",
    "UNI.MI","STLAM.MI","STMMI.MI","BZU.MI","BPE.MI","BMPS.MI","LTMC.MI","IG.MI",
    "IVG.MI","IRE.MI",
]

TICKERS_AEX25 = [
    "ASML.AS","ADYEN.AS","HEIA.AS","INGA.AS","PHIA.AS","REN.AS","AKZA.AS","ABN.AS",
    "AGN.AS","ASM.AS","BESI.AS","IMCD.AS","KPN.AS","NN.AS","RAND.AS","SBMO.AS",
    "UMG.AS","UNA.AS","WKL.AS","DSFIR.AS","LIGHT.AS","EXO.AS","MT.AS","AD.AS",
    "PRX.AS",
]

TICKERS_IBEX35 = [
    "ACS.MC","ACX.MC","AENA.MC","ANA.MC","BBVA.MC","BKT.MC","CABK.MC","CLNX.MC",
    "COL.MC","ELE.MC","ENG.MC","GRF.MC","IAG.MC","IBE.MC","IDR.MC","ITX.MC",
    "MAP.MC","MEL.MC","MTS.MC","NTGY.MC","RED.MC","REP.MC","ROVI.MC","SAB.MC",
    "SAN.MC","TEF.MC","VIS.MC","FER.MC","LOG.MC","AMS.MC","CAF.MC","CIE.MC",
    "PHM.MC","TRE.MC","SLR.MC","PUIG.MC","UNI.MC",
]

TICKERS_EURONEXT_MILAN = [
    "A2A.MI","AMP.MI","AZM.MI","BAMI.MI","CPR.MI","ENEL.MI","ENI.MI","ERG.MI",
    "FBK.MI","G.MI","HER.MI","ISP.MI","LDO.MI","MB.MI","MONC.MI","NEXI.MI",
    "PRY.MI","PST.MI","RACE.MI","SRG.MI","TEN.MI","TIT.MI","TRN.MI","UCG.MI",
    "SFER.MI","SPM.MI","DIA.MI","INW.MI","PIRC.MI","BGN.MI","BMED.MI","SFL.MI",
    "UNI.MI","MAIRE.MI","MFEA.MI","MFEB.MI","CALT.MI","FNM.MI","IGD.MI","MARR.MI",
    "OVS.MI","SOL.MI","WIIT.MI","ENAV.MI","CLABO.MI","GEDI.MI","GEL.MI","GVS.MI",
    "KME.MI","MAPS.MI","RCS.MI","REVO.MI","RWAY.MI","STLAM.MI","STMMI.MI","BZU.MI",
    "BPE.MI","BMPS.MI","LTMC.MI","IG.MI","IVG.MI","IRE.MI","WBD.MI","BC.MI",
    "CE.MI","DAL.MI","ELC.MI","EM.MI","GE.MI","IP.MI","ITM.MI","JUVE.MI",
    "MOL.MI","PIA.MI","REY.MI","SL.MI","TGYM.MI","SES.MI","TNXT.MI","BAN.MI",
    "LUVE.MI","ELN.MI","IMS.MI","PHN.MI","ARN.MI","NWL.MI","AEF.MI",
]

# Mappa indice → lista ticker hardcoded
TICKER_MAP = {
    "Dow Jones 30":            TICKERS_DOW30,
    "Russell 2000 (selezione)":  TICKERS_RUSSELL200,
    "DAX 40":                  TICKERS_DAX40,
    "FTSE 100":                TICKERS_FTSE100,
    "CAC 40":                  TICKERS_CAC40,
    "FTSE MIB":                TICKERS_FTSEMIB,
    "Euronext Milan (selezione)": TICKERS_EURONEXT_MILAN,
    "AEX 25":                  TICKERS_AEX25,
    "IBEX 35":                 TICKERS_IBEX35,
    # S&P 500 e Nasdaq 100 → Wikipedia scraping
}

# ══════════════════════════════════════════════
# UI / STILE
# ══════════════════════════════════════════════

COLORI = {
    "verde":  "#2d7a2d",
    "giallo": "#b38600",
    "rosso":  "#c0392b",
    "blu":    "#1a5276",
    "grigio": "#7f8c8d",
}

COLORI_BG = {
    "verde":  "#d5f5e3",
    "giallo": "#fef9e7",
    "rosso":  "#fadbd8",
    "blu":    "#d6eaf8",
}

# Schema colori tier Watchlist
TIER_COLORI = {
    "Alta":   {"bg": "#C6EFCE", "fg": "#276221"},
    "Media":  {"bg": "#FFEB9C", "fg": "#7D5A00"},
    "Bassa":  {"bg": "#FFC7CE", "fg": "#9C0006"},
}

# Nomi mostrati del tier. I codici Alta/Media/Bassa restano nei calcoli e negli snapshot salvati.
NOMI_TIER = {
    "Alta":  "🟢 Dati solidi",
    "Media": "🟡 Dati discreti",
    "Bassa": "🔴 Dati fragili",
}
AIUTO_TIER = ("Dice quanto ti puoi fidare dei numeri, non se comprare. Solidi: dati completi, azienda grande, "
              "titolo senza oscillazioni o perdite eccessive. Fragili: mancano molti dati, azienda piccola "
              "o titolo molto instabile.")


def nome_tier(tier) -> str:
    return NOMI_TIER.get(str(tier), str(tier))


# Etichette per la UI
LABEL_RATING = {
    "verde":  "🟢 Verde",
    "giallo": "🟡 Giallo",
    "rosso":  "🔴 Rosso",
}

# Colonne visualizzate nella tabella Universe
UNIVERSE_DISPLAY_COLS = [
    "ticker", "nome", "settore", "mktcap_M", "prezzo",
    "ret_6m", "ret_12m", "vol_ann", "pe", "roe", "de_ratio", "rating"
]

UNIVERSE_COL_LABELS = {
    "ticker":    "Ticker",
    "nome":      "Nome",
    "settore":   "Settore",
    "mktcap_M":  "MktCap $M",
    "prezzo":    "Prezzo",
    "ret_6m":    "Ret 6M",
    "ret_12m":   "Ret 12M",
    "vol_ann":   "Vol Ann",
    "pe":        "P/E",
    "roe":       "ROE",
    "de_ratio":  "D/E",
    "rating":    "Rating",
}
