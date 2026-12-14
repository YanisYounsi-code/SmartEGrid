"""API SmartEGrid (Yanis).

Deux modes, choisis automatiquement au démarrage :
- DATABASE_URL présent dans .env  → mode RÉEL : chaque route lit PostgreSQL (api/donnees.py) ;
- DATABASE_URL absent             → mode FACTICE : chaque route renvoie les exemples de
                                    api/exemples.json (utile pour développer et pour les tests).
Le format des réponses est le même dans les deux modes : le dashboard ne voit pas la différence.

Lancer :   uv run fastapi dev api/main.py
Tester :   ouvrir http://localhost:8000/docs
"""

import copy
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query

from db.connexion import url

EXEMPLES = json.loads((Path(__file__).parent / "exemples.json").read_text(encoding="utf-8"))
MODE_REEL = url() is not None

app = FastAPI(
    title="SmartEGrid",
    description=f"API du jumeau numérique énergétique (mode {'réel' if MODE_REEL else 'factice'}).",
    version="0.2.0",
)

if MODE_REEL:
    from api import donnees

# Fausse base en mémoire du mode factice : appliquer / refuser y changent vraiment le statut.
RECOS = {r["id"]: r for r in copy.deepcopy(EXEMPLES["GET /recommandations"]["recommandations"])}


def _erreur_404(reco_id: int):
    return HTTPException(
        status_code=404,
        detail={"erreur": "recommandation_inconnue", "message": f"Aucune recommandation avec l'id {reco_id}."},
    )


STATUTS = {"appliquee": "appliquée", "refusee": "refusée", "expiree": "expirée"}


def _erreur_409(reco_id: int, statut: str):
    statut = STATUTS.get(statut, statut)
    return HTTPException(
        status_code=409,
        detail={
            "erreur": "recommandation_deja_traitee",
            "message": f"La recommandation {reco_id} a déjà été {statut}.",
        },
    )


@app.get("/etat")
def etat():
    """Heure simulée et vitesse du rejeu (affichées en haut du dashboard)."""
    return donnees.etat() if MODE_REEL else EXEMPLES["GET /etat"]


@app.get("/consommation")
def consommation(
    debut: str | None = None,
    fin: str | None = None,
    pas: str = Query("heure", pattern="^(heure|minute)$"),
    scenario: str = Query("les_deux", pattern="^(les_deux|reference|optimise)$"),
):
    """Courbe de consommation (kW, kWh, €). Par défaut : les 24 h qui précèdent l'heure simulée."""
    if MODE_REEL:
        return donnees.consommation(debut, fin, pas, scenario)
    return EXEMPLES["GET /consommation"]


@app.get("/anomalies")
def anomalies(depuis: str | None = None):
    """Anomalies détectées par l'IA (les plus récentes d'abord) et pics prévus."""
    return donnees.anomalies(depuis) if MODE_REEL else EXEMPLES["GET /anomalies"]


@app.post("/anomalies/{anomalie_id}/vue")
def anomalie_vue(anomalie_id: int):
    """Marque une alerte comme vue (elle n'est plus « nouvelle »)."""
    if MODE_REEL:
        donnees.marquer_anomalie(anomalie_id, "vue")
    return {"id": anomalie_id, "statut": "vue"}


@app.get("/prevision")
def prevision():
    """Prévision horaire des 24 prochaines heures : modèle IA et référence « même heure la veille »."""
    return donnees.prevision() if MODE_REEL else EXEMPLES["GET /prevision"]


@app.get("/recommandations")
def recommandations(
    statut: str | None = Query(None, pattern="^(proposee|appliquee|refusee|expiree|traitees)$"),
    hc_debut: int | None = Query(None, ge=0, le=23),
    hc_fin: int | None = Query(None, ge=0, le=23),
    zones: list[int] = Query([1, 2, 3]),
    mode: str = Query("conseil", pattern="^(conseil|auto)$"),
):
    """Recommandations de l'optimiseur. Avec statut=proposee, elles sont recalculées à la volée
    à partir des réglages de la page Optimiseur (heures creuses, zones, mode).
    statut=traitees renvoie d'un coup les appliquées et les refusées."""
    if MODE_REEL:
        return donnees.recommandations(statut, hc_debut, hc_fin, tuple(zones), mode)
    recos = list(RECOS.values())
    if statut:
        voulus = ("appliquee", "refusee") if statut == "traitees" else (statut,)
        recos = [r for r in recos if r["statut"] in voulus]
    return {"recommandations": recos}


def _traiter(reco_id: int, decision: str) -> dict:
    if MODE_REEL:
        try:
            return donnees.traiter(reco_id, decision)
        except donnees.Introuvable:
            raise _erreur_404(reco_id) from None
        except donnees.DejaTraitee as e:
            raise _erreur_409(reco_id, str(e)) from None
    reco = RECOS.get(reco_id)
    if reco is None:
        raise _erreur_404(reco_id)
    if reco["statut"] != "proposee":
        raise _erreur_409(reco_id, reco["statut"])
    reco["statut"] = decision
    if decision == "refusee":
        return {"recommandation": {"id": reco["id"], "code": reco["code"], "statut": "refusee"}}
    reponse = copy.deepcopy(EXEMPLES["POST /recommandations/12/appliquer"])
    reponse["recommandation"] = {"id": reco["id"], "code": reco["code"], "statut": "appliquee"}
    return reponse


@app.post("/recommandations/{reco_id}/appliquer")
def appliquer(reco_id: int):
    """Applique une recommandation : écrit une action, que le simulateur lit pour modifier
    la courbe « optimise ». 404 si elle n'existe pas, 409 si elle est déjà traitée."""
    return _traiter(reco_id, "appliquee")


@app.post("/recommandations/{reco_id}/refuser")
def refuser(reco_id: int):
    """Refuse une recommandation : elle disparaît de la liste des propositions."""
    return _traiter(reco_id, "refusee")
