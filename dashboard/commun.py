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


@st.cache_resource
def _client() -> httpx.Client:
    """Un seul client HTTP pour toute l'appli : la connexion à l'API est gardée ouverte."""
    return httpx.Client(base_url=API, timeout=10)


def _envoyer(methode: str, route: str, params: dict) -> tuple[int, dict | None]:
    """Fait l'appel HTTP. Renvoie (code HTTP, JSON) ; code 0 si l'API ne répond pas."""
    try:
        r = _client().request(methode, route, params=params)
    except httpx.HTTPError:
        return 0, None
    return r.status_code, r.json()


@st.cache_data(ttl=3, show_spinner=False)
def _lire(route: str, params: tuple) -> tuple[int, dict | None]:
    """GET mis en cache 3 s : changer de page ne redemande pas ce qu'on vient de lire."""
    return _envoyer("GET", route, dict(params))


def appeler(route: str, methode: str = "GET", **params) -> dict | None:
    """Appelle l'API. Renvoie le JSON, ou None après avoir affiché une erreur lisible.

    Les lectures (GET) passent par le cache ; une écriture (POST) vide le cache pour que la
    page suivante voie le changement. Les erreurs « métier » (404, 409) sont montrées avec le
    message de l'API, pas comme un plantage.
    """
    if methode == "GET":
        cle = tuple(sorted((k, tuple(v) if isinstance(v, list) else v) for k, v in params.items()))
        code, corps = _lire(route, cle)
    else:
        code, corps = _envoyer(methode, route, params)
        _lire.clear()
    if code == 0:
        _lire.clear()  # ne pas garder « API absente » en mémoire
        st.error(f"L'API ne répond pas sur {API}. Lance-la avec : uv run fastapi run api/main.py")
        return None
    if code >= 400:
        detail = (corps or {}).get("detail", {})
        st.warning(detail.get("message", f"Erreur {code}") if isinstance(detail, dict) else str(detail))
        return None
    return corps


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
