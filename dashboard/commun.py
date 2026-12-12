"""Outils partagés par toutes les pages du dashboard.

Streamlit ajoute le dossier dashboard/ au chemin de Python, donc chaque page peut écrire
`from commun import ...`. Mettre ici ce qui sert partout évite de le copier dans chaque page.
"""

import os

import httpx
import streamlit as st

API = os.getenv("API_URL", "http://localhost:8000")
ROSE, CORAIL, ENCRE = "#DAB9B6", "#F28D64", "#2B1D20"

SOUS_COMPTEURS = {1: "Cuisine", 2: "Buanderie", 3: "Chauffe-eau et clim", None: "Toute la maison"}
TYPES_ANOMALIE = {
    "pic": "Pic de consommation",
    "veille_anormale": "Veille anormale",
    "appareil_oublie": "Appareil oublié",
    "derive": "Dérive lente",
}


def appeler(route: str, methode: str = "GET", **params) -> dict | None:
    """Appelle l'API. Renvoie le JSON, ou None après avoir affiché une erreur lisible.

    Les erreurs « métier » (404, 409) sont montrées avec le message de l'API, pas comme un plantage.
    """
    try:
        r = httpx.request(methode, f"{API}{route}", params=params, timeout=5)
    except httpx.HTTPError:
        st.error(f"L'API ne répond pas sur {API}. Lance-la avec : uv run fastapi dev api/main.py")
        return None
    if r.status_code >= 400:
        detail = r.json().get("detail", {})
        st.warning(detail.get("message", f"Erreur {r.status_code}") if isinstance(detail, dict) else str(detail))
        return None
    return r.json()


def entete(titre: str) -> None:
    """Titre de page + heure simulée, identiques sur toutes les pages."""
    st.title(titre)
    etat = appeler("/etat")
    if etat:
        st.caption(f"Heure simulée : {etat['ts_simule'].replace('T', ' à ')} · vitesse ×{etat['vitesse']:g}")


def heure(ts: str | None) -> str:
    """'2009-01-14T13:10:00' → '14/01 13:10' (ou « en cours » si None)."""
    if not ts:
        return "en cours"
    jour, h = ts.split("T")
    return f"{jour[8:10]}/{jour[5:7]} {h[:5]}"
