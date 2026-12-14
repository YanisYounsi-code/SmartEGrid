"""Page Optimiseur : réglages, recommandations chiffrées, bouton Appliquer.

Décision du 10/12 : l'optimiseur vit ici, dans le dashboard.
À chaque changement de réglage, la page redemande GET /recommandations avec ces réglages ;
l'API appelle alors optimiseur/recommandations.py et renvoie des recommandations recalculées.
« Appliquer » appelle POST /recommandations/{id}/appliquer, qui écrira dans la table actions ;
le simulateur la lit et modifie la courbe « optimisée » visible sur l'accueil.
"""

import streamlit as st
from commun import SOUS_COMPTEURS, appeler, entete, heure

entete("Optimiseur")

# 1. Les réglages, dans la barre de gauche. st.session_state garde les choix d'une page à l'autre.
with st.sidebar:
    st.header("Réglages")
    # Deux listes plutôt qu'un curseur : la plage creuse passe minuit (22 h → 6 h).
    heures = list(range(24))
    debut_hc = st.selectbox(
        "Début des heures creuses", heures, index=22, format_func=lambda h: f"{h} h", key="hc_debut"
    )
    fin_hc = st.selectbox("Fin des heures creuses", heures, index=6, format_func=lambda h: f"{h} h", key="hc_fin")
    zones = st.multiselect(
        "Zones qu'on accepte de décaler",
        help="Couper un appareil oublié est toujours proposé, quelle que soit la zone.",
        options=[1, 2, 3],
        default=[2, 3],
        format_func=lambda z: SOUS_COMPTEURS[z],
        key="zones",
    )
    mode = st.radio(
        "Mode", ["conseil", "auto"], horizontal=True, key="mode", help="auto : règles simples appliquées seules"
    )
st.caption(
    f"Heures creuses de {debut_hc} h à {fin_hc} h · zones : {', '.join(SOUS_COMPTEURS[z] for z in zones) or 'aucune'}"
)

# 2. Les recommandations, recalculées par l'optimiseur avec ces réglages
data = appeler("/recommandations", statut="proposee", hc_debut=debut_hc, hc_fin=fin_hc, zones=zones, mode=mode)
if data is not None:
    recos = data["recommandations"]  # déjà filtrées par l'optimiseur selon les zones
    # Mode auto : les règles simples (mode « auto », ex. couper un appareil oublié) s'appliquent seules
    if mode == "auto":
        for r in [r for r in recos if r["mode"] == "auto"]:
            if appeler(f"/recommandations/{r['id']}/appliquer", methode="POST"):
                st.toast(f"Appliqué automatiquement : {r['titre']}")
        recos = [r for r in recos if r["mode"] != "auto"]
    st.metric("Économie possible", f"{sum(float(r['gain_eur']) for r in recos):.2f} €")
    if not recos:
        st.info("Aucune recommandation pour ces réglages.")

    for r in recos:
        with st.container(border=True):
            gauche, droite = st.columns([3, 1])
            gauche.markdown(f"**{r['titre']}**")
            gauche.write(r["explication"])
            if r.get("effet_confort"):
                gauche.caption(f"Confort : {r['effet_confort']}")
            gauche.caption(f"{SOUS_COMPTEURS[r['sous_compteur']]} · de {heure(r['ts_debut'])} à {heure(r['ts_fin'])}")
            droite.metric("Gain", f"{float(r['gain_eur']):.2f} €")
            # 3. Les boutons. Chaque bouton a une clé unique, sinon Streamlit ne sait pas lequel a été cliqué.
            #    L'un sous l'autre, sur toute la largeur : côte à côte, « Appliquer » était coupé.
            if droite.button("Appliquer", key=f"ok{r['id']}", type="primary", width="stretch"):
                if appeler(f"/recommandations/{r['id']}/appliquer", methode="POST"):
                    st.toast(f"Appliqué : {r['titre']}")
                    st.rerun()  # on relit la page : la recommandation disparaît de la liste
            if droite.button("Refuser", key=f"non{r['id']}", width="stretch"):
                if appeler(f"/recommandations/{r['id']}/refuser", methode="POST"):
                    st.rerun()

    with st.expander("Déjà traitées"):
        for r in (appeler("/recommandations", statut="traitees") or {"recommandations": []})["recommandations"]:
            st.write(f"{'✓' if r['statut'] == 'appliquee' else '✗'} {r['titre']} ({float(r['gain_eur']):.2f} €)")
