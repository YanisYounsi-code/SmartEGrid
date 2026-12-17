"""Random Forest, 300 arbres (prévision) : ÉCARTÉE de peu.

Lancer :  uv run python -m ia.modeles_testes.prevision.random_forest

Idée : 300 arbres de décision, chacun appris sur un tirage des données ; la prévision est leur moyenne.
Résultat : MAE 0,472 kW en 2009, 0,470 kW en 2010, apprentissage 3,2 s.
Pourquoi : c'est le deuxième meilleur, à 0,008 kW de HistGradientBoosting. Nous avons gardé
HistGradientBoosting parce qu'il est un peu meilleur sur les deux années, 5 fois plus rapide à
entraîner, et qu'il accepte les heures manquantes sans qu'on les bouche.
"""

from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline

from ia.modeles_testes._commun import evaluer_prevision


def modele():
    return make_pipeline(
        SimpleImputer(strategy="median"),
        RandomForestRegressor(n_estimators=300, min_samples_leaf=5, n_jobs=-1, random_state=42),
    )


if __name__ == "__main__":
    evaluer_prevision("Random Forest (300 arbres)", modele())
