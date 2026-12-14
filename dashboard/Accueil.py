"""Dashboard SmartEGrid, page d'accueil (Yanis).

Lancer (dans un 2e terminal, l'API doit tourner) :
    uv run streamlit run dashboard/Accueil.py

Rappel : Streamlit relit ce script de haut en bas à chaque interaction.
Les fonctions marquées par le décorateur fragment se relancent seules, sans recharger toute la page.
Les autres pages sont dans dashboard/pages/ : Streamlit les ajoute au menu de gauche.
"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="SmartEGrid", page_icon="⚡", layout="wide")

from commun import CORAIL, ROSE, appeler, entete  # noqa: E402  (set_page_config doit passer en premier)


@st.fragment(run_every="5s")
def bloc_live():
    etat = appeler("/etat")
    if not etat:
        return
    # Les euros se comptent depuis le début de la démo : une action déplace de l'énergie dans
    # le temps, donc sur une fenêtre trop courte on ne verrait qu'une moitié du déplacement.
    cumul = appeler("/consommation", debut=etat["periode_demo"]["debut"], pas="heure", scenario="les_deux")
    jour = appeler("/consommation", pas="heure", scenario="les_deux")  # les 24 dernières heures
    if not cumul or not jour:
        return

    totaux = cumul["totaux"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Coût sans SmartEGrid", f"{totaux['reference']['cout_eur']:.2f} €", help="Depuis le début de la démo")
    c2.metric("Coût avec SmartEGrid", f"{totaux['optimise']['cout_eur']:.2f} €")
    c3.metric("Économie", f"{totaux['economie_eur']:.2f} €")

    st.subheader("Les 24 dernières heures")
    fig = go.Figure()
    for nom, couleur, libelle in [("reference", ROSE, "Sans action"), ("optimise", CORAIL, "Avec recommandations")]:
        df = pd.DataFrame(jour["series"][nom])
        if df.empty:
            continue
        fig.add_scatter(x=df["ts"], y=df["puissance_kw"], name=libelle, line={"color": couleur, "width": 3})
    fig.update_layout(yaxis_title="Puissance moyenne (kW)", hovermode="x unified", margin={"t": 10})
    st.plotly_chart(fig, width="stretch")


entete("Ma maison, en direct")
bloc_live()
