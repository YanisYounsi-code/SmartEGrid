"""Prévision de la consommation des 24 prochaines heures (Melissa, Chahinaz).

1. On passe des minutes aux HEURES : puissance moyenne de chaque heure (kW).
2. Référence naïve : « demain à 19 h ressemblera à aujourd'hui à 19 h » (même heure la veille).
3. Modèle : HistGradientBoostingRegressor (scikit-learn). Il apprend sur 2007-2008 à partir de
   variables connues à l'avance : l'heure, le jour de la semaine, le mois, et la consommation
   passée (24 h, 48 h et une semaine plus tôt). Il accepte les heures manquantes (NaN) tout seul.
4. Comme toutes les variables regardent au moins 24 h en arrière, un seul modèle sert pour
   chacune des 24 heures à venir : on n'a jamais besoin d'une valeur future.

Les fonctions de calcul sont PURES. Seule `enregistrer()` écrit dans la base.
"""

from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sqlalchemy import text

FICHIER = Path(__file__).resolve().parent.parent / "data" / "modele_prevision.joblib"


def horaire(minutes: pd.DataFrame) -> pd.Series:
    """Puissance moyenne par heure (kW). Une heure avec moins de 30 minutes mesurées vaut NaN."""
    s = minutes.set_index("ts")["global_active_power"].resample("h")
    moyenne, n = s.mean(), s.count()
    return moyenne.where(n >= 30).rename("kw")


def _variables(serie: pd.Series, cibles: pd.DatetimeIndex) -> pd.DataFrame:
    """Variables pour prévoir chaque heure de `cibles`. Toutes datent d'au moins 24 h avant."""

    def decale(heures):
        return serie.reindex(cibles - pd.Timedelta(hours=heures)).to_numpy()

    veille_jour = serie.rolling(24, min_periods=12).mean()  # moyenne des 24 h qui finissent à t-24 h
    return pd.DataFrame(
        {
            "heure": cibles.hour,
            "jour_semaine": cibles.day_of_week,
            "weekend": (cibles.day_of_week >= 5).astype(int),
            "mois": cibles.month,
            "il_y_a_24h": decale(24),
            "il_y_a_48h": decale(48),
            "il_y_a_1_semaine": decale(168),
            "moyenne_jour_precedent": veille_jour.reindex(cibles - pd.Timedelta(hours=24)).to_numpy(),
        },
        index=cibles,
    )


def entrainer(serie: pd.Series) -> HistGradientBoostingRegressor:
    """Apprend sur une série horaire (index = heures, valeurs = kW)."""
    cible = serie.dropna()
    x = _variables(serie, cible.index)
    return HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, random_state=42).fit(x, cible)


def prevoir(modele, serie: pd.Series, origine: pd.Timestamp) -> pd.DataFrame:
    """Prévoit les 24 heures qui suivent `origine`. `serie` doit contenir l'historique jusqu'à `origine`."""
    passe = serie[serie.index <= origine]
    cibles = pd.date_range(origine.floor("h") + pd.Timedelta(hours=1), periods=24, freq="h")
    x = _variables(passe, cibles)
    return pd.DataFrame(
        {"ts": cibles, "modele_kw": modele.predict(x).round(3), "reference_kw": x["il_y_a_24h"].round(3).to_numpy()}
    )


def evaluer(modele, serie: pd.Series, debut, fin) -> dict:
    """MAE du modèle et de la référence sur les heures entre debut et fin."""
    from ia.evaluation import mae

    cibles = serie[(serie.index >= debut) & (serie.index <= fin)].index
    x = _variables(serie, cibles)
    vrai = serie.reindex(cibles)
    return {
        "mae_modele": mae(vrai, pd.Series(modele.predict(x), index=cibles)),
        "mae_reference": mae(vrai, x["il_y_a_24h"]),
    }


def sauver(modele) -> None:
    FICHIER.parent.mkdir(exist_ok=True)
    joblib.dump(modele, FICHIER)


def charger():
    return joblib.load(FICHIER)


def enregistrer(cx, prevision: pd.DataFrame, cree_le: pd.Timestamp) -> None:
    """Écrit les 24 points, pour le modèle et pour la référence."""
    lignes = []
    for _, p in prevision.iterrows():
        lignes.append({"ts": p["ts"], "v": float(p["modele_kw"]), "m": "gradient_boosting", "c": cree_le})
        if pd.notna(p["reference_kw"]):
            lignes.append({"ts": p["ts"], "v": float(p["reference_kw"]), "m": "reference", "c": cree_le})
    cx.execute(
        text(
            """INSERT INTO previsions (ts_cible, valeur_kw, modele, cree_le) VALUES (:ts, :v, :m, :c)
               ON CONFLICT (ts_cible, modele, cree_le) DO UPDATE SET valeur_kw = EXCLUDED.valeur_kw"""
        ),
        lignes,
    )
