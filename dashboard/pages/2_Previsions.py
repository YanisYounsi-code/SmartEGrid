"""Page Prévisions : la consommation attendue sur les 24 prochaines heures.

Lit GET /prevision. On trace le modèle de l'IA contre une prévision « naïve »
(même heure la veille) : si le modèle ne fait pas mieux que ça, il ne sert à rien.
La ligne horizontale est le seuil au-delà duquel on parle de pic.
"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from commun import CORAIL, ENCRE, ROSE, appeler, entete, heure

entete("Prévisions 24 h")

data = appeler("/prevision")
if data:
    df = pd.DataFrame(data["points"])
    seuil = data["seuil_pic_kw"]
    pics = df[df["modele_kw"] > seuil]

    c1, c2 = st.columns(2)
    c1.metric("Pic prévu", f"{df['modele_kw'].max():.1f} kW à {heure(df.loc[df['modele_kw'].idxmax(), 'ts'])}")
    c2.metric("Heures au-dessus du seuil", len(pics))

    fig = go.Figure()
    fig.add_scatter(x=df["ts"], y=df["reference_kw"], name="Même heure la veille", line={"color": ROSE, "dash": "dot"})
    fig.add_scatter(x=df["ts"], y=df["modele_kw"], name="Modèle IA", line={"color": CORAIL, "width": 3})
    fig.add_hline(y=seuil, line={"color": ENCRE, "dash": "dash"}, annotation_text=f"Seuil de pic {seuil} kW")
    fig.update_layout(yaxis_title="Puissance moyenne (kW)", hovermode="x unified", margin={"t": 10})
    st.plotly_chart(fig, width="stretch")
    st.caption(f"Calculée le {heure(data['cree_le'])} (heure simulée).")
