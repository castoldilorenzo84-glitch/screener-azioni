"""
portafoglio.py — Il simulatore: compri e vendi con soldi finti, al prezzo di mercato.
I conti e il salvataggio stanno in utils/simulatore.py.
"""

import math
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from motore.punteggi import STOP
from utils import simulatore as sim
from utils.config import valuta
from utils.data import cambi_in_euro
from utils.storage import GoogleNonRisponde, gdrive_available
from viste.comuni import (adesso, apri, chiedi_prezzo, con_sigla, euro, fatto, guida_google, nome, numero, pct, prezzi,
                          scegli_titolo, scelta, soldi)

st.title("Simulatore")

# ── Il conto salvato ─────────────────────────────────────
s = st.session_state
su_google, guasto = False, s.get("sim_guasto")   # il guasto si ricorda, per non aspettare Google a ogni tocco
if gdrive_available() and not guasto:
    try:
        tutte, su_google = sim.leggi_google(), True
    except GoogleNonRisponde as e:
        guasto = s["sim_guasto"] = {"motivo": e.motivo, "da_sistemare": e.da_sistemare, "codice": e.codice}


def riprova_google():
    if st.button("Riprova con Google"):
        s.pop("sim_guasto", None)
        s.pop("sim_intanto", None)
        st.rerun()


if guasto and not guasto["da_sistemare"] and not s.get("sim_intanto"):
    # Un guasto di passaggio: chi ha il conto su Google non deve trovarsi davanti un conto vuoto senza saperlo.
    st.error("Google Sheets non risponde. Se avevi acquisti salvati lì non sono persi: riprova fra qualche minuto.")
    riprova_google()
    if st.button("Usa intanto un conto in questo browser"):
        s["sim_intanto"] = True
        st.rerun()
    st.stop()

nel_browser, avviso = sim.leggi_browser()
if su_google:
    presenti = set(sim.tabella(tutte)["id"])
    da_portare = [r for r in nel_browser or [] if str(r["id"]) not in presenti]
    if da_portare:
        st.info("In questo browser ci sono operazioni fatte quando Google non funzionava.")
        if st.button("Portale su Google", type="primary"):
            if sim.scrivi_google({}, da_portare):
                sim.svuota_browser()
                fatto("Operazioni portate su Google")
                st.rerun()
            st.error("Google non risponde e non ho spostato niente. Riprova fra poco.")
else:
    tutte = nel_browser
    if tutte is None:
        st.caption("Apro il tuo conto finto...")
        st.stop()
    if avviso:
        st.warning(avviso)
    if guasto:
        st.caption("⚠️ Il conto è salvato solo in questo browser: il collegamento a Google va sistemato. "
                   "I dettagli sono in fondo, in «Dove è salvato il conto».")

capitale, commissione, operazioni = sim.apri_conto(sim.tabella(tutte))
aperte, chiuse = operazioni[operazioni["stato"] == "Aperta"], operazioni[operazioni["stato"] == "Chiusa"]
cambi = cambi_in_euro()


def salva(modifiche, nuove, messaggio):
    if (sim.scrivi_google if su_google else sim.scrivi_browser)(modifiche, nuove):
        fatto(messaggio)
        return True
    st.error("Google non risponde e l'operazione non è stata salvata. Premi di nuovo fra poco.")
    return False


def azioni(x) -> str:
    return f"{x:.4f}".rstrip("0").rstrip(".").replace(".", ",")


# ── Prezzi e guadagni ────────────────────────────────────
storie = {t: storia["close"] for t in aperte["ticker"].unique() if t and (storia := prezzi(t, 2)) is not None}
ultimi = {}
for t in aperte["ticker"].unique():
    if t and (quota := adesso(t)):
        ultimi[t] = quota[0]
    elif t in storie:
        ultimi[t] = float(storie[t].iloc[-1])


def righe(elenco, chiusa):
    fatte = []
    for _, op in elenco.iterrows():
        t = op["ticker"]
        prezzo = op["prezzo_uscita"] if chiusa else ultimi.get(t)
        r = sim.risultato(op, prezzo, cambi)
        riga = {
            "Titolo": op["nome"] or t, "Guadagno %": r["pct"] * 100 if r["pct"] is not None else None,
            "Guadagno €": r["euro"], "Costo €": r["costo"], "Vale €": r["valore"], "Sigla": t, "Azioni": op["quantita"],
            "Pagato": op["prezzo_entrata"], "Comprato il": op["data_apertura"], "Commissioni €": op["commissioni"],
            "Punteggio": op["score_entrata"], "Note": op["note"], "id": op["id"],
        }
        if chiusa:
            riga |= {"Venduto a": prezzo, "Venduto il": op["data_uscita"],
                     "Giorni": (op["data_uscita"] - op["data_apertura"]).days}
        else:
            # L'uscita si decide sulle chiusure: un calo durante la giornata non conta.
            dopo = storie[t][storie[t].index >= op["data_apertura"]] if t in storie else []
            uscita = max([op["prezzo_entrata"], *dopo]) * (1 - STOP)
            riga |= {"Prezzo ora": prezzo, "Esci sotto": uscita, "sotto": len(dopo) > 0 and dopo.iloc[-1] < uscita}
        fatte.append(riga)
    return pd.DataFrame(fatte)


def tabella(df, colonne):
    percento = {c: lambda x: pct(x / 100, True, 1) for c in ("Guadagno %",)}
    importi = {c: lambda x: numero(x, 2, True) for c in ("Guadagno €",)}
    prezzi_ = {c: numero for c in ("Esci sotto", "Pagato", "Prezzo ora", "Venduto a", "Costo €", "Vale €", "Commissioni €")}
    altri = {"Azioni": azioni, "Punteggio": lambda x: numero(x, 3), "Giorni": lambda x: numero(x, 0),
             **{c: lambda x: f"{x:%d/%m/%Y}" if pd.notna(x) else "—" for c in ("Comprato il", "Venduto il")}}
    formati = {c: f for c, f in {**percento, **importi, **prezzi_, **altri}.items() if c in colonne}
    vista = df[colonne].astype({c: float for c in (*percento, *importi, *prezzi_, "Punteggio") if c in colonne})
    st.dataframe(vista.style.format(formati), width="stretch", hide_index=True, column_config={
        c: st.column_config.Column(width="small") for c in ("Titolo", "Guadagno %", "Guadagno €", "Esci sotto", "Giorni")})


df_ap, df_ch = righe(aperte, False), righe(chiuse.sort_values("data_uscita"), True)
guadagni = pd.concat([d["Guadagno €"] for d in (df_ap, df_ch) if not d.empty] or [pd.Series(dtype=float)]).astype(float)
costi = df_ap["Costo €"].astype(float) if len(df_ap) else pd.Series(dtype=float)
incassi = df_ch["Guadagno €"].astype(float) if len(df_ch) else pd.Series(dtype=float)
# Se manca il cambio di un'operazione non si sa quanto resta: meglio non dirlo che dire un numero sbagliato.
liquidi = None if costi.isna().any() or incassi.isna().any() else capitale + incassi.sum() - costi.sum()

a, b, c, d = st.columns(4)
a.metric("Il conto vale", euro(capitale + guadagni.sum()))
b.metric("Guadagno totale", euro(guadagni.sum(), segno=True))
c.metric("Da spendere", euro(liquidi))
d.metric("Vendite in utile", f"{int((df_ch['Guadagno %'] >= 0).sum())} su {len(df_ch)}" if len(df_ch) else "—")
if guadagni.isna().any():
    st.warning(f"{int(guadagni.isna().sum())} operazioni non sono nel totale: manca il prezzo o il cambio.")
if liquidi is not None and liquidi < 0:
    st.warning("Hai comprato per più del capitale finto. Puoi alzarlo in fondo, in «Capitale e commissioni».")


def prezzo_e_giorno(ticker, chiave, dal=None):
    """Il prezzo di mercato di adesso, oppure prezzo e giorno scritti a mano."""
    quota = adesso(ticker)
    a_mano = st.toggle("Scrivo io prezzo e data", key=f"mano_{chiave}")
    if a_mano:
        x, y = st.columns(2)
        with x:
            prezzo = chiedi_prezzo(f"Prezzo ({valuta(ticker).strip()})", f"prezzo_{chiave}", quota[0] if quota else None)
        giorno = y.date_input("Quando", value=date.today(), min_value=dal, max_value=date.today(), format="DD/MM/YYYY",
                              key=f"giorno_{chiave}")
        return prezzo, giorno
    if not quota:
        st.warning(f"Yahoo non dà il prezzo di {ticker}. Controlla la sigla, riprova fra poco o scrivi tu il prezzo.")
        return None, date.today()
    prezzo, quando, aperta = quota
    st.markdown(f"Prezzo: **{soldi(prezzo, ticker)}**")
    st.caption(f"Alle {quando:%H:%M} del {quando:%d/%m}, ora della borsa. Può avere 15 minuti di ritardo." if aperta
               else f"La borsa è chiusa: vale l'ultimo prezzo, del {quando:%d/%m}. Alla riapertura può essere diverso.")
    return prezzo, date.today()


# ── Compra ───────────────────────────────────────────────
def compra():
    # Il numero nella chiave cambia dopo ogni salvataggio: i campi tornano vuoti e non si compra due volte.
    giro = st.session_state.setdefault("acquisto_giro", 0)
    ticker = scegli_titolo("Titolo", st.session_state.get("acquisto"))
    if not ticker:
        return
    st.session_state["acquisto"] = ticker
    k = f"{ticker}_{giro}"
    prezzo, giorno = prezzo_e_giorno(ticker, k)
    cambio = cambi.get(valuta(ticker))
    if not cambio:
        cambi_in_euro.clear()
        st.warning("Manca il cambio con l'euro: riprova fra poco.")
        return
    in_euro = scelta("Come scegli quanto comprare", ["Euro da spendere", "Numero di azioni"], "sim_modo") == "Euro da spendere"
    quanto = st.number_input("Quanti euro" if in_euro else "Quante azioni", min_value=0.0, value=None, format="%g",
                             step=50.0 if in_euro else 1.0, key=f"quanto_{in_euro}_{k}",
                             placeholder=f"Hai {euro(liquidi)} da spendere")
    note = st.text_input("Perché lo compri (facoltativo)", key=f"note_{k}")
    pronto = False
    if quanto and prezzo:
        quantita = math.floor(quanto / (prezzo * cambio) * 10000) / 10000 if in_euro else quanto
        spesa = quantita * prezzo * cambio + commissione
        if not quantita:
            st.error("L'importo è troppo piccolo per questo titolo.")
        elif liquidi is None:
            st.error("Non so quanti soldi finti restano, perché manca un cambio. Riprova fra poco.")
        elif spesa > liquidi + 0.005:
            st.error(f"Servono {euro(spesa)}, commissione compresa, ma restano {euro(liquidi)}.")
        else:
            pronto = True
            st.markdown(f"**{azioni(quantita)} azioni** per **{euro(spesa)}**, commissione di {euro(commissione)} compresa. "
                        f"Vendi se chiude sotto **{soldi(prezzo * (1 - STOP), ticker)}**.")
    if st.button("Compra", type="primary", width="stretch", disabled=not pronto) and pronto:
        wl = st.session_state.get("watchlist_data")
        punteggio = float(wl.loc[ticker, "score"] or 0) if wl is not None and ticker in wl.index else None
        riga = {"id": sim.nuovo_id(), "data_apertura": f"{giorno} 00:00:00", "ticker": ticker, "nome": nome(ticker),
                "direzione": "Long", "quantita": quantita, "prezzo_entrata": round(prezzo, 4), "stato": "Aperta",
                "note": note, "score_entrata": punteggio, "cambio_entrata": cambio, "commissioni": commissione}
        if salva({}, [riga], f"Comprato: {azioni(quantita)} {nome(ticker)} a {soldi(prezzo, ticker)}"):
            st.session_state["acquisto"], st.session_state["acquisto_giro"] = None, giro + 1
            st.rerun()


with st.expander("Compra", icon=":material/add_shopping_cart:",
                 expanded=bool(st.session_state.get("acquisto")) or operazioni.empty):
    compra()


# ── Vendi ────────────────────────────────────────────────
def vendi():
    voci = {r["id"]: r for _, r in df_ap.iterrows()}

    def descrivi(i):
        r = voci[i]
        dal = f" il {r['Comprato il']:%d/%m/%Y}" if pd.notna(r["Comprato il"]) else ""
        return f"{r['Titolo']}, {azioni(r['Azioni'])} azioni a {soldi(r['Pagato'], r['Sigla'])}{dal}"

    # Due acquisti uguali devono avere testi diversi, altrimenti Streamlit li scambia fra loro.
    testi = {}
    for i in voci:
        testo, n = descrivi(i), sum(t.split(" · n. ")[0] == descrivi(i) for t in testi.values())
        testi[i] = f"{testo} · n. {n + 1}" if n else testo

    # Dopo una vendita la scelta riparte vuota: un secondo tocco su "Vendi" non deve vendere anche il resto.
    giro = st.session_state.setdefault("vendita_giro", 0)
    scelto = st.selectbox("Quale acquisto", list(voci), index=None if giro else 0, format_func=lambda i: testi.get(i, i),
                          placeholder="Scegli cosa vendere", key=f"sel_close_{giro}")
    if not scelto:
        return
    op = aperte[aperte["id"] == scelto].iloc[0]
    ticker, k = op["ticker"], f"{scelto}_{op['quantita']:g}"
    comprato = op["data_apertura"].date() if pd.notna(op["data_apertura"]) else None
    prezzo, giorno = prezzo_e_giorno(ticker, f"v_{k}", comprato)
    quantita = op["quantita"]
    if st.toggle("Vendo solo una parte", key=f"parte_{k}"):
        quantita = st.number_input(f"Quante azioni (ne hai {azioni(op['quantita'])})", min_value=0.0, step=1.0, value=None,
                                   max_value=float(op["quantita"]), format="%g", key=f"quante_{k}")
    note = st.text_input("Note (facoltative)", key=f"note_v_{k}")
    cambio = cambi.get(valuta(ticker))
    pronto = bool(quantita and prezzo and cambio)
    if pronto:
        campi, venduta = sim.dividi_vendita(op, quantita, prezzo, cambio, commissione, giorno, note)
        conto = sim.risultato(pd.Series({**op, **(venduta or campi)}), prezzo, cambi)
        st.markdown(f"Incassi **{euro(quantita * prezzo * cambio - commissione)}**, "
                    f"guadagno **{euro(conto['euro'], True)}** ({pct(conto['pct'], True, 1)}), commissioni comprese.")
    elif not cambio:
        cambi_in_euro.clear()
        st.warning("Manca il cambio con l'euro: riprova fra poco.")
    if st.button("Vendi", type="primary", width="stretch", disabled=not pronto) and pronto:
        if salva({scelto: campi}, [venduta] if venduta else [],
                 f"Venduto: {azioni(quantita)} {op['nome'] or ticker} a {soldi(prezzo, ticker)}"):
            st.session_state["vendita_giro"] = giro + 1
            st.rerun()


if not df_ap.empty:
    with st.expander("Vendi", icon=":material/sell:"):
        vendi()

# ── Titoli in portafoglio ────────────────────────────────
st.subheader("Titoli che hai")
if df_ap.empty:
    st.info("Nessun titolo. Comprane uno qui sopra, oppure parti dalla pagina di un titolo.")
else:
    da_vendere = df_ap[df_ap["sotto"].astype(bool)]
    if len(da_vendere):
        st.error("Sotto il livello di uscita: **" + ", ".join(da_vendere["Titolo"]) + "**.")
    tabella(df_ap, ["Titolo", "Guadagno %", "Esci sotto", "Guadagno €"])
    st.caption(f"«Esci sotto» è il {STOP:.0%} sotto il massimo dopo l'acquisto, nella valuta del titolo. L'app non vende "
               "da sola. Il guadagno conta cambio e commissioni, non i dividendi e le tasse.")
    with st.expander("Tutti i dati degli acquisti"):
        tabella(df_ap, ["Titolo", "Sigla", "Azioni", "Pagato", "Prezzo ora", "Costo €", "Vale €", "Guadagno €",
                        "Commissioni €", "Comprato il", "Punteggio", "Note"])
        scelto = st.selectbox("Apri la pagina di", df_ap["Sigla"].unique(), format_func=con_sigla, index=None,
                              placeholder="Scegli un titolo")
        if scelto:
            apri(scelto)

# ── Venduti ──────────────────────────────────────────────
if not df_ch.empty:
    st.subheader("Titoli venduti")
    tabella(df_ch, ["Titolo", "Guadagno %", "Giorni", "Guadagno €"])
    with st.expander("Tutti i dati delle vendite"):
        tabella(df_ch, ["Titolo", "Sigla", "Azioni", "Pagato", "Venduto a", "Costo €", "Vale €", "Guadagno €",
                        "Commissioni €", "Comprato il", "Venduto il", "Giorni", "Punteggio", "Note"])
    in_euro = df_ch.dropna(subset=["Guadagno €"])
    if len(in_euro) >= 2:
        with st.expander("Il guadagno nel tempo"):
            etichette = in_euro["Sigla"] + " " + in_euro["Venduto il"].dt.strftime("%d/%m/%y")
            fig = go.Figure()
            fig.add_trace(go.Bar(x=etichette, y=in_euro["Guadagno €"], name="Singola vendita",
                                 marker_color=["#2d7a2d" if v >= 0 else "#c0392b" for v in in_euro["Guadagno €"]]))
            fig.add_trace(go.Scatter(x=etichette, y=in_euro["Guadagno €"].cumsum(), name="Totale",
                                     mode="lines+markers", line=dict(color="#1a5276", width=2.5)))
            fig.add_hline(y=0, line_dash="dash", line_color="#999")
            fig.update_layout(height=320, margin=dict(l=10, r=10, t=20, b=80), legend=dict(orientation="h"),
                              yaxis=dict(title="€"), xaxis=dict(tickangle=-30), dragmode=False)
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

# ── Impostazioni ─────────────────────────────────────────
st.subheader("Impostazioni")
with st.expander("Capitale e commissioni"):
    x, y = st.columns(2)
    nuovo = x.number_input("Soldi finti (€)", min_value=1.0, value=capitale, step=500.0, format="%g")
    nuova = y.number_input("Commissione per ordine (€)", min_value=0.0, value=commissione, step=0.5, format="%g")
    da_capo = st.toggle("Ricomincia da capo", help="Toglie dal conto gli acquisti e le vendite fatti finora")
    if da_capo:
        st.warning("Acquisti e vendite fatti finora spariscono dal conto. Restano solo nella copia scaricabile qui sotto.")
    cambiato = da_capo or (nuovo, nuova) != (capitale, commissione)
    if st.button("Ricomincia" if da_capo else "Salva", width="stretch", disabled=not cambiato):
        regola = {"id": sim.nuovo_id(), "data_apertura": f"{date.today()} 00:00:00", "stato": "Capitale", "quantita": nuovo,
                  "commissioni": nuova, "note": sim.DA_CAPO if da_capo else ""}
        if salva({}, [regola], "Conto ripartito" if da_capo else "Salvato"):
            st.rerun()

with st.expander("Dove è salvato il conto"):
    if su_google:
        st.markdown("Nel tuo Google Sheets, foglio «Operazioni»: lo ritrovi da ogni dispositivo.")
    else:
        st.markdown("**Solo in questo browser.** Da un altro telefono o computer non lo vedi, e lo perdi se cancelli i dati "
                    "del browser. Su iPhone Safari può cancellarlo dopo 7 giorni senza aprire l'app. "
                    "Scarica una copia ogni tanto, oppure collega Google Sheets.")
        if guasto:
            st.warning(f"{guasto['motivo']}. Codice: {guasto['codice'] or 'nessuno'}.")
            riprova_google()
        guida_google()
    if tutte:
        st.download_button("Scarica una copia", sim.json.dumps(tutte, ensure_ascii=False, default=str),
                           f"simulatore-{date.today()}.json", "application/json", width="stretch")
    copia = st.file_uploader("Riprendi da una copia", type="json")
    if copia and st.button("Aggiungi le operazioni della copia", width="stretch"):
        try:
            presenti = set(sim.tabella(tutte)["id"])
            mancanti = [r for r in sim.leggi_copia(copia.getvalue().decode("utf-8")) if str(r["id"]) not in presenti]
        except (ValueError, TypeError):
            st.error("Questo file non è una copia del simulatore.")
        else:
            if not mancanti:
                st.info("Le operazioni della copia ci sono già tutte.")
            elif salva({}, mancanti, f"Riprese {len(mancanti)} righe"):
                st.rerun()
