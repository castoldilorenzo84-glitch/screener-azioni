"""segreti.py — Lettura delle chiavi salvate nei Secrets di Streamlit."""

import streamlit as st


def leggi_segreto(nome: str, predefinito: str = "") -> str:
    """
    Cerca la chiave al livello principale e poi dentro [gcp_service_account]:
    nel TOML le righe scritte dopo quella intestazione finiscono lì dentro.
    """
    try:
        if nome in st.secrets:
            return str(st.secrets[nome])
        return str(st.secrets.get("gcp_service_account", {}).get(nome, predefinito))
    except FileNotFoundError:  # nessun file secrets.toml
        return predefinito
