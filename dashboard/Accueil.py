"""Dashboard SmartEGrid, page d'accueil (Yanis).

Lancer (dans un 2e terminal, l'API doit tourner) :
    uv run streamlit run dashboard/Accueil.py

Rappel : Streamlit relit ce script de haut en bas à chaque interaction.
Les fonctions marquées @st.fragment se relancent seules, sans recharger toute la page.
Les autres pages sont dans dashboard/pages/ : Streamlit les ajoute au menu de gauche.
"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="SmartEGrid", page_icon="⚡", layout="wide")

from commun import CORAIL, ROSE, appeler, entete  # noqa: E402  (set_page_config doit passer en premier)


@st.fragment(run_every="5s")
def bloc_live():
    conso = appeler("/consommation", pas="heure", scenario="les_deux")
    if not conso:
        return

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
    st.plotly_chart(fig, width="stretch")


entete("Ma maison, en direct")
bloc_live()
