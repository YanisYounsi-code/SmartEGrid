"""Tests du simulateur : injection d'anomalies et effet des actions. Lancer : uv run pytest"""

import pandas as pd
from fabrique import fabriquer

from simulateur.actions import appliquer_action
from simulateur.anomalies import injecter

JOURS = fabriquer("2009-01-12", "2009-01-18 23:59", graine=5)


def test_injection_reproductible_et_etiquetee():
    a, b = injecter(JOURS, 42), injecter(JOURS, 42)
    pd.testing.assert_frame_equal(a, b)  # même graine → mêmes anomalies
    assert a["is_anomaly"].sum() > 0
    assert set(a.loc[a["is_anomaly"], "type_anomalie"]) <= {"pic", "veille_anormale", "appareil_oublie", "derive"}
    ecart = (a["global_active_power"] - JOURS["global_active_power"]).dropna()
    assert (ecart >= 0).all()  # on ajoute de la consommation, on n'en retire jamais


def test_injection_ne_remplit_pas_les_trous():
    a = injecter(JOURS, 42)
    assert a["global_active_power"].isna().sum() == JOURS["global_active_power"].isna().sum()


def test_decalage_deplace_l_energie_sans_la_perdre():
    action = {"type": "decalage", "sous_compteur": 2, "debut": "2009-01-13 19:00", "fin": "2009-01-13 20:15",
              "nouveau_debut": "2009-01-13 22:00"}  # fmt: skip
    apres = appliquer_action(JOURS, action)
    avant_19h = JOURS[JOURS["ts"].between("2009-01-13 19:00", "2009-01-13 20:14")]["sub_metering_2"].sum()
    apres_19h = apres[apres["ts"].between("2009-01-13 19:00", "2009-01-13 20:14")]["sub_metering_2"].sum()
    assert apres_19h < avant_19h * 0.2  # le cycle a quitté les heures pleines
    assert abs(apres["sub_metering_2"].sum() - JOURS["sub_metering_2"].sum()) < 5  # énergie conservée (à 5 Wh près)


def test_coupure_reduit_la_consommation():
    action = {"type": "coupure", "sous_compteur": 1, "debut": "2009-01-14 12:00", "fin": "2009-01-14 14:00"}
    apres = appliquer_action(JOURS, action)
    assert apres["global_active_power"].sum() < JOURS["global_active_power"].sum()
