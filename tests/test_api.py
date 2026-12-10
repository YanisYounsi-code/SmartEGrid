"""Tests de l'API factice. Lancer : uv run pytest

TestClient appelle les routes comme un navigateur, sans démarrer le serveur.
"""

import pytest
from fastapi.testclient import TestClient

from api import main


@pytest.fixture
def client():
    # On remet la fausse base à zéro avant chaque test pour qu'ils soient indépendants.
    main.RECOS = {r["id"]: dict(r) for r in main.EXEMPLES["GET /recommandations"]["recommandations"]}
    return TestClient(main.app)


def test_etat(client):
    r = client.get("/etat")
    assert r.status_code == 200
    assert "ts_simule" in r.json()


def test_consommation_a_deux_scenarios(client):
    series = client.get("/consommation").json()["series"]
    assert set(series) == {"reference", "optimise"}


def test_appliquer_puis_reappliquer_donne_409(client):
    assert client.post("/recommandations/12/appliquer").status_code == 200
    r = client.post("/recommandations/12/appliquer")
    assert r.status_code == 409
    assert r.json()["detail"]["erreur"] == "recommandation_deja_traitee"


def test_recommandation_inconnue_donne_404(client):
    assert client.post("/recommandations/99/appliquer").status_code == 404


def test_filtre_par_statut(client):
    client.post("/recommandations/12/refuser")
    proposees = client.get("/recommandations", params={"statut": "proposee"}).json()["recommandations"]
    assert all(r["id"] != 12 for r in proposees)
