"""Tests de l'IA sur des données fabriquées. Lancer : uv run pytest"""

import pandas as pd
import pytest
from fabrique import fabriquer

from ia import detection, prevision
from ia.evaluation import anomalies_injectees, precision_rappel
from simulateur.anomalies import injecter

TRAIN = fabriquer("2008-11-01", "2009-01-11 23:59", graine=1)
DEMO = injecter(fabriquer("2009-01-12", "2009-01-25 23:59", graine=2), 42)


@pytest.fixture(scope="module")
def profil():
    return detection.entrainer(TRAIN)


def test_detection_retrouve_les_anomalies_injectees(profil):
    res = precision_rappel(anomalies_injectees(DEMO), detection.detecter(DEMO, profil), DEMO["ts"].max())
    assert res["rappel"] >= 0.8
    assert res["precision"] >= 0.8


def test_pas_d_alerte_sur_une_journee_normale(profil):
    calme = fabriquer("2009-02-02", "2009-02-02 23:59", graine=9)
    assert detection.detecter(calme, profil) == []


def test_prevision_fait_mieux_que_la_veille():
    serie = prevision.horaire(pd.concat([TRAIN, DEMO]))
    modele = prevision.entrainer(prevision.horaire(TRAIN))
    res = prevision.evaluer(modele, serie, pd.Timestamp("2009-01-12"), pd.Timestamp("2009-01-25 23:00"))
    assert res["mae_modele"] < res["mae_reference"]
    p = prevision.prevoir(modele, serie, pd.Timestamp("2009-01-14 19:20"))
    assert len(p) == 24 and p["ts"].iloc[0] == pd.Timestamp("2009-01-14 20:00")
