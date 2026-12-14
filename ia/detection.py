"""Détection d'anomalies (Melissa, Chahinaz).

Principe : on apprend d'abord à quoi ressemble une consommation NORMALE (sur 2007-2008),
puis on signale ce qui s'en écarte trop. Quatre règles, une par type d'anomalie :

- pic             : puissance totale à plus de 4 écarts-types de la normale de cette heure
                    (z-score) et 2,5 kW au-dessus, pendant au moins 5 minutes ;
- veille_anormale : la nuit (1 h - 5 h), la consommation hors sous-compteurs dépasse nettement la veille habituelle ;
- appareil_oublie : la cuisine consomme fort sans interruption pendant plus d'une heure ;
- derive          : le chauffe-eau consomme plus que ce qu'on a jamais vu à l'entraînement.

Méthode alternative pour les pics : IsolationForest (scikit-learn). Il isole les minutes
« rares » sans qu'on écrive de règle. On compare les deux dans ia/evaluation.py.

Les fonctions de calcul sont PURES (DataFrame en entrée, liste d'événements en sortie).
Seule `enregistrer()` écrit dans la base.
"""

from dataclasses import dataclass, field
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sqlalchemy import text

FICHIER = Path(__file__).resolve().parent.parent / "data" / "modele_detection.joblib"
KW_PAR_WH_MINUTE = 60 / 1000


@dataclass
class Profil:
    """Ce qu'on a appris de la consommation normale."""

    moyenne_h: np.ndarray  # puissance moyenne (kW) pour chaque heure de la journée (24 valeurs)
    ecart_h: np.ndarray  # écart-type (kW) pour chaque heure
    veille_nuit: float  # consommation de fond typique la nuit, hors sous-compteurs (kW), médiane
    cuisine_max_60: float  # plus forte moyenne cuisine sur 60 min jamais vue (Wh/min), 99,9e centile
    chauffe_eau_max_30: float  # idem pour le chauffe-eau sur 30 min (Wh/min)
    foret: IsolationForest | None = field(default=None, repr=False)


def _fond(df: pd.DataFrame) -> pd.Series:
    """Consommation « hors sous-compteurs » (kW) : total moins cuisine, buanderie et chauffe-eau.

    C'est là que se voit une veille anormale (box, TV, chargeurs…), sans être masquée
    par le chauffe-eau qui tourne justement la nuit en heures creuses.
    """
    sous = df[["sub_metering_1", "sub_metering_2", "sub_metering_3"]].sum(axis=1, min_count=1)
    return (df["global_active_power"] - sous * KW_PAR_WH_MINUTE).clip(lower=0)


def _variables(df: pd.DataFrame) -> pd.DataFrame:
    """Variables données à IsolationForest : l'heure (en cercle, pour que 23 h soit proche de 0 h) + mesures."""
    h = df["ts"].dt.hour + df["ts"].dt.minute / 60
    return pd.DataFrame(
        {
            "h_sin": np.sin(2 * np.pi * h / 24),
            "h_cos": np.cos(2 * np.pi * h / 24),
            "total": df["global_active_power"],
            "total_15": df["global_active_power"].rolling(15, min_periods=1).mean(),
            "s1": df["sub_metering_1"],
            "s2": df["sub_metering_2"],
            "s3": df["sub_metering_3"],
        }
    ).fillna(0)


def entrainer(historique: pd.DataFrame, avec_foret: bool = True, graine: int = 42) -> Profil:
    """Apprend le profil normal sur des minutes historiques (colonnes de la table mesures)."""
    df = historique.dropna(subset=["global_active_power"])
    par_heure = df.groupby(df["ts"].dt.hour)["global_active_power"]
    nuit = df[df["ts"].dt.hour.between(1, 4)]
    fond_nuit = _fond(nuit).set_axis(nuit["ts"]).rolling("60min").median()
    profil = Profil(
        moyenne_h=par_heure.mean().reindex(range(24)).to_numpy(),
        ecart_h=par_heure.std().reindex(range(24)).to_numpy(),
        veille_nuit=float(fond_nuit.median()),
        cuisine_max_60=float(df["sub_metering_1"].rolling(60, min_periods=45).mean().quantile(0.999)),
        chauffe_eau_max_30=float(df["sub_metering_3"].rolling(30, min_periods=20).mean().quantile(0.999)),
    )
    if avec_foret:
        echantillon = _variables(df).sample(min(len(df), 200_000), random_state=graine)
        profil.foret = IsolationForest(n_estimators=100, contamination=0.002, random_state=graine).fit(echantillon)
    return profil


def sauver(profil: Profil) -> None:
    FICHIER.parent.mkdir(exist_ok=True)
    joblib.dump(profil, FICHIER)


def charger() -> Profil:
    return joblib.load(FICHIER)


def _evenements(masque: pd.Series, ts: pd.Series, duree_min: int, trou_max: int = 5) -> list[tuple[int, int]]:
    """Regroupe les minutes signalées en événements (début, fin) d'au moins `duree_min` minutes.

    Deux groupes séparés par moins de `trou_max` minutes calmes sont fusionnés.
    """
    idx = np.flatnonzero(masque.to_numpy())
    if len(idx) == 0:
        return []
    groupes, debut, prec = [], idx[0], idx[0]
    for i in idx[1:]:
        if i - prec > trou_max:
            groupes.append((debut, prec))
            debut = i
        prec = i
    groupes.append((debut, prec))
    return [(a, b) for a, b in groupes if b - a + 1 >= duree_min]


def detecter(minutes: pd.DataFrame, profil: Profil, methode: str = "zscore") -> list[dict]:
    """Cherche les anomalies dans une fenêtre de minutes. Renvoie une liste d'événements.

    Chaque événement : type, sous_compteur, ts_debut, ts_fin (None s'il dure encore à la fin
    de la fenêtre), score entre 0 et 1, exces_kwh, methode.
    """
    df = minutes.sort_values("ts").reset_index(drop=True)
    if df.empty:
        return []
    total = df["global_active_power"]
    heure = df["ts"].dt.hour.to_numpy()
    attendu = pd.Series(profil.moyenne_h[heure])
    z = (total - attendu) / pd.Series(profil.ecart_h[heure])
    dernier = len(df) - 1
    sortie = []

    def ajouter(type_, sc, a, b, score, exces_kw):
        sortie.append(
            {
                "type": type_,
                "sous_compteur": sc,
                "ts_debut": df.at[a, "ts"],
                "ts_fin": None if b >= dernier - 1 else df.at[b, "ts"],
                "score": round(float(np.clip(score, 0, 1)), 2),
                "exces_kwh": round(float(exces_kw.clip(lower=0).sum() / 60), 2),
                "methode": methode if type_ == "pic" else "zscore",
            }
        )

    # 1. Veille anormale : consommation hors sous-compteurs, médiane glissante sur 60 min, la nuit
    fond = _fond(df).rolling(60, min_periods=40).median()
    nuit = pd.Series((heure >= 1) & (heure < 5))
    seuil_veille = profil.veille_nuit + 0.6  # 600 W de plus que d'habitude, toute la nuit
    for a, b in _evenements(nuit & (fond > seuil_veille), df["ts"], duree_min=120, trou_max=15):
        ajouter(
            "veille_anormale",
            None,
            a,
            b,
            (fond[a : b + 1].max() - seuil_veille) * 2 + 0.5,
            fond[a : b + 1] - profil.veille_nuit,
        )

    # 2. Appareil oublié : cuisine au-dessus de tout ce qu'on a vu, en moyenne sur 60 min
    cuisine = df["sub_metering_1"]
    c60 = cuisine.rolling(60, min_periods=45).mean()
    for a, b in _evenements(c60 > profil.cuisine_max_60, df["ts"], duree_min=10, trou_max=15):
        a = max(0, a - 59)  # l'appareil tournait déjà depuis 1 h quand la moyenne a franchi le seuil
        ajouter(
            "appareil_oublie",
            1,
            a,
            b,
            0.6 + (c60[a : b + 1].max() / profil.cuisine_max_60 - 1),
            cuisine[a : b + 1] * KW_PAR_WH_MINUTE * 0.8,
        )

    # 3. Dérive du chauffe-eau
    c30 = df["sub_metering_3"].rolling(30, min_periods=20).mean()
    for a, b in _evenements(c30 > profil.chauffe_eau_max_30 * 1.1, df["ts"], duree_min=20, trou_max=30):
        exces = (df["sub_metering_3"] - profil.chauffe_eau_max_30)[a : b + 1] * KW_PAR_WH_MINUTE
        ajouter("derive", 3, a, b, 0.5 + (c30[a : b + 1].max() / profil.chauffe_eau_max_30 - 1), exces)

    # 4. Pics, en dernier : on ignore les minutes déjà expliquées par une autre anomalie,
    #    et un « pic » dure peu (moins de 45 min) ; au-delà, c'est une autre histoire.
    couvert = pd.Series(False, index=df.index)
    for e in sortie:
        fin = e["ts_fin"] if e["ts_fin"] is not None else df["ts"].iloc[-1]
        couvert |= (df["ts"] >= e["ts_debut"] - pd.Timedelta(minutes=60)) & (df["ts"] <= fin)
    fort = (total - attendu > 2.5) & ~couvert
    if methode == "isolation_forest" and profil.foret is not None:
        score_if = -profil.foret.score_samples(_variables(df))  # plus c'est haut, plus c'est rare
        seuil = -profil.foret.offset_
        signal = pd.Series(score_if > seuil) & fort
        for a, b in [g for g in _evenements(signal, df["ts"], duree_min=5) if g[1] - g[0] < 45]:
            ajouter("pic", None, a, b, (score_if[a : b + 1].max() - seuil) * 5 + 0.5, (total - attendu)[a : b + 1])
    else:
        for a, b in [g for g in _evenements((z > 4) & fort, df["ts"], duree_min=5, trou_max=2) if g[1] - g[0] < 45]:
            ajouter("pic", None, a, b, z[a : b + 1].max() / 8, (total - attendu)[a : b + 1])

    return sorted(sortie, key=lambda e: e["ts_debut"])


def enregistrer(cx, evenements: list[dict], maintenant: pd.Timestamp) -> int:
    """Écrit les événements dans la table anomalies. Renvoie le nombre de nouvelles anomalies.

    Une anomalie déjà connue (même type, même zone, qui se chevauche) est mise à jour au lieu
    d'être dupliquée : sinon chaque passage de la détection recréerait la même alerte.
    """
    nouvelles = 0
    for e in evenements:
        existante = cx.execute(
            text(
                """SELECT id FROM anomalies
                   WHERE type = :type AND sous_compteur IS NOT DISTINCT FROM :sc
                     AND ts_debut <= COALESCE(:fin, :maintenant)
                     AND COALESCE(ts_fin, :maintenant) >= :debut - interval '10 minutes'
                   ORDER BY ts_debut DESC LIMIT 1"""
            ),
            {
                "type": e["type"],
                "sc": e["sous_compteur"],
                "debut": e["ts_debut"],
                "fin": e["ts_fin"],
                "maintenant": maintenant,
            },
        ).scalar()
        valeurs = {**e, "sc": e["sous_compteur"], "maintenant": maintenant}
        if existante:
            cx.execute(
                text(
                    """UPDATE anomalies SET ts_fin = :ts_fin, score = GREATEST(score, :score),
                       exces_kwh = GREATEST(exces_kwh, :exces_kwh) WHERE id = :id"""
                ),
                {**valeurs, "id": existante},
            )
        else:
            cx.execute(
                text(
                    """INSERT INTO anomalies
                         (type, sous_compteur, ts_debut, ts_fin, score, exces_kwh, methode, detectee_le)
                       VALUES (:type, :sc, :ts_debut, :ts_fin, :score, :exces_kwh, :methode, :maintenant)"""
                ),
                valeurs,
            )
            nouvelles += 1
    return nouvelles
