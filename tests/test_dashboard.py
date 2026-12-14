"""Tests du dashboard : chaque page s'exécute sans erreur sur l'API factice. Lancer : uv run pytest

AppTest de Streamlit exécute une page comme un navigateur le ferait, sans l'ouvrir.
On remplace les appels réseau (httpx.request) par le TestClient de FastAPI :
pas besoin de lancer l'API à côté.
"""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from api import main

DASH = Path(__file__).resolve().parent.parent / "dashboard"
PAGES = ["Accueil.py", "pages/1_Alertes.py", "pages/2_Previsions.py", "pages/3_Optimiseur.py"]


@pytest.fixture(autouse=True)
def api_factice(monkeypatch):
    main.RECOS = {r["id"]: dict(r) for r in main.EXEMPLES["GET /recommandations"]["recommandations"]}
    client = TestClient(main.app)
    monkeypatch.syspath_prepend(str(DASH))
    sys.modules.pop("commun", None)
    import commun

    monkeypatch.setattr(
        commun.httpx,
        "request",
        lambda methode, url, params=None, timeout=None: client.request(
            methode, url.removeprefix(commun.API), params=params
        ),
    )


@pytest.mark.parametrize("page", PAGES)
def test_page_sans_erreur(page):
    at = AppTest.from_file(str(DASH / page), default_timeout=20).run()
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]
    assert at.title, "la page n'a rien affiché (erreur de syntaxe ?)"
    assert at.metric, "aucun chiffre clé affiché"


def test_appliquer_retire_la_recommandation():
    at = AppTest.from_file(str(DASH / "pages/3_Optimiseur.py"), default_timeout=20).run()
    avant = len([b for b in at.button if b.label == "Appliquer"])
    at.button(key="ok12").click().run()
    apres = len([b for b in at.button if b.label == "Appliquer"])
    assert apres == avant - 1
    assert main.RECOS[12]["statut"] == "appliquee"
