"""Dashboard SmartEGrid, page d'accueil (Yanis).

Lancer (dans un 2e terminal, l'API doit tourner) :
    uv run streamlit run dashboard/Accueil.py

Rappel : Streamlit relit ce script de haut en bas à chaque interaction.
Les fonctions marquées @st.fragment se relancent seules, sans recharger toute la page.
"""

import os

import httpx
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

API = os.getenv("API_URL", "http://localhost:8000")
ROSE, CORAIL = "#DAB9B6", "#F28D64"

st.set_page_config(page_title="SmartEGrid", page_icon="⚡", layout="wide")


def appeler(route: str, **params) -> dict | None:
    """Appelle l'API et affiche une erreur lisible si elle ne répond pas."""
    try:
        r = httpx.get(f"{API}{route}", params=params, timeout=5)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPError as e:
        st.error(f"L'API ne répond pas sur {API}{route} ({e}). Lance-la avec : uv run fastapi dev api/main.py")
        return None


@st.fragment(run_every="5s")
def bloc_live():
    etat = appeler("/etat")
    conso = appeler("/consommation", pas="heure", scenario="les_deux")
    if not etat or not conso:
        return

    st.caption(f"Heure simulée : {etat['ts_simule'].replace('T', ' à ')}")

    totaux = conso["totaux"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Coût sans SmartEGrid", f"{totaux['reference']['cout_eur']:.2f} €")
    c2.metric("Coût avec SmartEGrid", f"{totaux['optimise']['cout_eur']:.2f} €")
    c3.metric("Économie", f"{totaux['economie_eur']:.2f} €")

    fig = go.Figure()
    for nom, couleur, libelle in [("reference", ROSE, "Sans action"), ("optimise", CORAIL, "Avec recommandations")]:
        df = pd.DataFrame(conso["series"][nom])
        fig.add_scatter(x=df["ts"], y=df["puissance_kw"], name=libelle, line={"color": couleur, "width": 3})
    fig.update_layout(yaxis_title="Puissance (kW)", hovermode="x unified", margin={"t": 10})
    st.plotly_chart(fig, use_container_width=True)


st.title("Ma maison, en direct")
bloc_live()
