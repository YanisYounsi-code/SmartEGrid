"""Page Alertes : les anomalies repérées par l'IA et les pics prévus.

Lit GET /anomalies. Chaque alerte dit quoi, où (quelle zone de la maison), quand,
et combien d'énergie en trop.
"""

import pandas as pd
import streamlit as st
from commun import SOUS_COMPTEURS, TYPES_ANOMALIE, appeler, entete, heure

entete("Alertes")

data = appeler("/anomalies")
if data:
    anomalies = data["anomalies"]
    nouvelles = [a for a in anomalies if a["statut"] == "nouvelle"]

    c1, c2, c3 = st.columns(3)
    c1.metric("Nouvelles alertes", len(nouvelles))
    c2.metric("Énergie en trop", f"{sum(a['exces_kwh'] or 0 for a in anomalies):.1f} kWh")
    c3.metric("Pics prévus", len(data["pics_prevus"]))

    st.subheader("Anomalies détectées")
    if not anomalies:
        st.success("Rien d'anormal pour l'instant.")
    for a in anomalies:
        # Une carte par anomalie ; les nouvelles sont mises en avant avec une bordure.
        with st.container(border=a["statut"] == "nouvelle"):
            gauche, droite = st.columns([3, 1])
            gauche.markdown(f"**{TYPES_ANOMALIE[a['type']]}** · {SOUS_COMPTEURS[a['sous_compteur']]}")
            gauche.write(a["message"])
            gauche.caption(f"Du {heure(a['ts_debut'])} au {heure(a['ts_fin'])} · méthode {a['methode']}")
            droite.metric("En trop", f"{a['exces_kwh']:.1f} kWh")
            droite.progress(min(a["score"], 1.0), text=f"Certitude {a['score']:.0%}")

    if data["pics_prevus"]:
        st.subheader("Pics prévus dans les prochaines heures")
        pics = pd.DataFrame(data["pics_prevus"])
        pics["Heure"] = pics["ts"].map(heure)
        pics["Dépassement"] = (pics["valeur_kw"] - pics["seuil_kw"]).round(2).astype(str) + " kW"
        st.dataframe(
            pics[["Heure", "valeur_kw", "seuil_kw", "Dépassement"]].rename(
                columns={"valeur_kw": "Prévu (kW)", "seuil_kw": "Seuil (kW)"}
            ),
            hide_index=True,
        )
