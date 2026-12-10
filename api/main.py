"""API SmartEGrid (Yanis).

Étape 1 : API « factice ». Chaque route renvoie les exemples de api/exemples.json,
décidés pendant la conception. Le dashboard peut donc être construit tout de suite,
avant que le simulateur et l'IA existent.

Étape 2 (à partir du 14/12) : on remplace, route par route, la lecture du JSON
par une vraie requête SQL sur PostgreSQL. Le format de réponse ne change pas,
donc le dashboard n'a rien à modifier.

Lancer :   uv run fastapi dev api/main.py
Tester :   ouvrir http://localhost:8000/docs
"""

import copy
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException

# Les exemples sont chargés une seule fois, au démarrage du serveur.
EXEMPLES = json.loads((Path(__file__).parent / "exemples.json").read_text(encoding="utf-8"))

app = FastAPI(
    title="SmartEGrid",
    description="API du jumeau numérique énergétique (version factice).",
    version="0.1.0",
)

# Petite « fausse base » en mémoire pour que appliquer / refuser change vraiment
# le statut : appliquer deux fois la même recommandation renvoie une erreur 409.
RECOS = {r["id"]: r for r in copy.deepcopy(EXEMPLES["GET /recommandations"]["recommandations"])}


@app.get("/etat")
def etat():
    """Heure simulée et vitesse du rejeu (affichées en haut du dashboard)."""
    return EXEMPLES["GET /etat"]


@app.get("/consommation")
def consommation(
    debut: str | None = None,
    fin: str | None = None,
    pas: str = "heure",
    scenario: str = "les_deux",
):
    """Courbe de consommation sur une période, scénario référence et/ou optimisé.

    FastAPI lit debut, fin, pas et scenario dans l'URL (?debut=...&fin=...).
    Pour l'instant ils sont acceptés mais ignorés : on renvoie toujours l'exemple.
    """
    return EXEMPLES["GET /consommation"]


@app.get("/anomalies")
def anomalies(depuis: str | None = None):
    """Anomalies détectées par l'IA, les plus récentes d'abord, + pics prévus."""
    return EXEMPLES["GET /anomalies"]


@app.get("/prevision")
def prevision():
    """Prévision horaire des 24 prochaines heures."""
    return EXEMPLES["GET /prevision"]


@app.get("/recommandations")
def recommandations(statut: str | None = None):
    """Recommandations de l'optimiseur, filtrables par statut (?statut=proposee)."""
    recos = list(RECOS.values())
    if statut:
        recos = [r for r in recos if r["statut"] == statut]
    return {"recommandations": recos}


def _trouver_proposee(reco_id: int) -> dict:
    """Renvoie la recommandation si elle existe et n'est pas encore traitée.

    HTTPException arrête la route et renvoie le code d'erreur au client :
    404 = n'existe pas, 409 = conflit (déjà appliquée ou refusée).
    """
    reco = RECOS.get(reco_id)
    if reco is None:
        raise HTTPException(
            status_code=404,
            detail={"erreur": "recommandation_inconnue", "message": f"Aucune recommandation avec l'id {reco_id}."},
        )
    if reco["statut"] != "proposee":
        raise HTTPException(
            status_code=409,
            detail={
                "erreur": "recommandation_deja_traitee",
                "message": f"La recommandation {reco_id} a déjà été {reco['statut']}.",
            },
        )
    return reco


@app.post("/recommandations/{reco_id}/appliquer")
def appliquer(reco_id: int):
    """Applique une recommandation. Plus tard : écrit une ligne dans la table actions,
    que le simulateur lit pour modifier la courbe « optimise »."""
    reco = _trouver_proposee(reco_id)
    reco["statut"] = "appliquee"
    reponse = copy.deepcopy(EXEMPLES["POST /recommandations/12/appliquer"])
    reponse["recommandation"] = {"id": reco["id"], "code": reco["code"], "statut": "appliquee"}
    return reponse


@app.post("/recommandations/{reco_id}/refuser")
def refuser(reco_id: int):
    """Refuse une recommandation : elle disparaît de la liste des propositions."""
    reco = _trouver_proposee(reco_id)
    reco["statut"] = "refusee"
    return {"recommandation": {"id": reco["id"], "code": reco["code"], "statut": "refusee"}}
