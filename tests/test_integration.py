"""Test de bout en bout sur une VRAIE base PostgreSQL (jamais sur Neon).

Il ne tourne que si DATABASE_URL_TEST est défini (la CI GitHub lance un PostgreSQL exprès).
Chez toi : DATABASE_URL_TEST=postgresql+psycopg://…/une_base_de_test uv run pytest tests/test_integration.py

Le scénario complet de la démo :
données → simulateur (anomalies, IA) → optimiseur → Appliquer → la courbe optimisée coûte moins cher.
"""

import os
from pathlib import Path

import pandas as pd
import pytest
from fabrique import fabriquer
from sqlalchemy import text

URL_TEST = os.getenv("DATABASE_URL_TEST")
pytestmark = pytest.mark.skipif(not URL_TEST, reason="DATABASE_URL_TEST non défini")
RACINE = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def base():
    mp = pytest.MonkeyPatch()
    mp.setenv("DATABASE_URL", URL_TEST)
    from db import connexion

    connexion.engine.cache_clear()
    with connexion.engine().begin() as cx:
        for f in ("schema.sql", "entrepot.sql"):
            cx.exec_driver_sql((RACINE / "db" / f).read_text(encoding="utf-8"))

    from pipeline.nettoyage import charger_en_base

    df = fabriquer("2008-11-01", "2009-01-25 23:59", graine=3)
    soir = df["ts"].between("2009-01-14 19:00", "2009-01-14 20:10")  # un lave-linge en heures pleines
    df.loc[soir, "sub_metering_2"] = 30.0
    df.loc[soir, "global_active_power"] = df.loc[soir, "global_active_power"].fillna(1) + 1.8
    charger_en_base(df)
    yield connexion.engine()
    connexion.engine.cache_clear()
    mp.undo()


def test_boucle_complete(base):
    from api import donnees
    from simulateur import rejeu

    with base.connect() as cx:
        rejeu.reinitialiser(cx)
        profil, modele = rejeu.modeles(cx, reentrainer=True, sauvegarder=False)  # ne pas écraser tes modèles
        sim = rejeu.Simulateur(cx, profil, modele)
        while sim.maintenant < pd.Timestamp("2009-01-14 20:30"):
            sim.avancer(60)

    assert donnees.etat()["ts_simule"] >= "2009-01-14T20:30:00"
    assert len(donnees.prevision()["points"]) == 24

    recos = donnees.recommandations("proposee", 22, 6, [1, 2, 3], "conseil")["recommandations"]
    lavage = next(r for r in recos if r["code"] == "decaler_lavage")
    reponse = donnees.traiter(lavage["id"], "appliquee")
    assert reponse["action"]["nouveau_debut"] == "2009-01-14T22:00:00"
    with pytest.raises(donnees.DejaTraitee):
        donnees.traiter(lavage["id"], "appliquee")

    with base.connect() as cx:
        sim = rejeu.Simulateur(cx, profil, modele)
        while sim.maintenant < pd.Timestamp("2009-01-15 01:00"):
            sim.avancer(60)
        assert cx.execute(text("SELECT count(*) FROM actions")).scalar() == 1

    conso = donnees.consommation("2009-01-14T18:00:00", "2009-01-15T00:59:00", "heure", "les_deux")
    assert conso["totaux"]["economie_eur"] > 0
    ref, opt = conso["totaux"]["reference"], conso["totaux"]["optimise"]
    assert abs(ref["energie_kwh"] - opt["energie_kwh"]) < 0.1  # l'énergie est déplacée, pas perdue
