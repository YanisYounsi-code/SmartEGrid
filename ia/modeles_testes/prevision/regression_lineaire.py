"""Régression linéaire (prévision) : ÉCARTÉE.

Lancer :  uv run python -m ia.modeles_testes.prevision.regression_lineaire

Idée : la consommation est une somme pondérée des variables. L'heure, le jour et le mois sont
découpés en catégories (sinon « 23 h » compterait 23 fois plus que « 1 h »).
Résultat : MAE 0,481 kW en 2009, 0,470 kW en 2010, apprentissage 0,04 s.
Pourquoi : très rapide et facile à expliquer, mais moins précis que HistGradientBoosting, et il
faut boucher les heures manquantes avant (ici avec la médiane).
"""

from sklearn.compose import make_column_transformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from ia.modeles_testes._commun import evaluer_prevision


def modele():
    prep = make_column_transformer(
        (OneHotEncoder(handle_unknown="ignore"), ["heure", "jour_semaine", "mois"]),
        remainder=make_pipeline(SimpleImputer(strategy="median"), StandardScaler()),
    )
    return make_pipeline(prep, LinearRegression())


if __name__ == "__main__":
    evaluer_prevision("Régression linéaire", modele())
