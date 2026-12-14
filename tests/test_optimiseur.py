"""Tests de l'optimiseur. Lancer : uv run pytest"""

import pandas as pd
from fabrique import fabriquer

from optimiseur.recommandations import Tarif, recommander

TARIF = Tarif(hc_debut=22, hc_fin=6, prix_hp=0.2142, prix_hc=0.1589)


def test_heures_creuses_qui_passent_minuit():
    assert TARIF.est_creuse(pd.Timestamp("2009-01-14 23:30"))
    assert TARIF.est_creuse(pd.Timestamp("2009-01-15 05:59"))
    assert not TARIF.est_creuse(pd.Timestamp("2009-01-15 06:00"))
    assert TARIF.prochaine_creuse(pd.Timestamp("2009-01-14 19:05")) == pd.Timestamp("2009-01-14 22:00")


def _jour_avec_lavage():
    df = fabriquer("2009-01-14", "2009-01-14 23:59", graine=4)
    soir = df["ts"].between("2009-01-14 19:00", "2009-01-14 20:10")
    df.loc[soir, "sub_metering_2"] = 30.0  # un cycle de lave-linge en heures pleines
    df.loc[soir, "global_active_power"] += 1.8
    return df


def test_decaler_le_lavage_lance_en_heures_pleines():
    recos = recommander(_jour_avec_lavage(), [], TARIF, pd.Timestamp("2009-01-14 20:30"), zones=(2,))
    lavage = [r for r in recos if r["code"] == "decaler_lavage"]
    assert len(lavage) == 1
    r = lavage[0]
    assert r["nouveau_debut"] == pd.Timestamp("2009-01-14 22:00")
    assert (
        r["gain_eur"] == round(r["energie_kwh"] * (0.2142 - 0.1589), 2)
        or abs(r["gain_eur"] - r["energie_kwh"] * (0.2142 - 0.1589)) < 0.011
    )


def test_les_zones_decochees_ne_sont_pas_decalees():
    recos = recommander(_jour_avec_lavage(), [], TARIF, pd.Timestamp("2009-01-14 20:30"), zones=(3,))
    assert all(r["sous_compteur"] == 3 for r in recos)


def test_couper_un_appareil_oublie():
    df = _jour_avec_lavage()
    oubli = {"id": 7, "type": "appareil_oublie", "sous_compteur": 1, "ts_debut": "2009-01-14 13:00", "ts_fin": None}
    recos = recommander(df, [oubli], TARIF, pd.Timestamp("2009-01-14 14:30"), zones=(2, 3))  # cuisine décochée
    coupe = [r for r in recos if r["code"] == "couper_oubli"]
    assert len(coupe) == 1 and coupe[0]["mode"] == "auto" and coupe[0]["anomalie_id"] == 7
