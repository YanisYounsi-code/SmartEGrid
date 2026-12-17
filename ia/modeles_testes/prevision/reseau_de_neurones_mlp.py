"""Réseau de neurones MLP, 2 couches de 64 et 32 neurones (prévision) : ÉCARTÉ.

Lancer :  uv run python -m ia.modeles_testes.prevision.reseau_de_neurones_mlp

Idée : un petit réseau de neurones apprend une fonction quelconque des variables.
Résultat : MAE 0,475 kW en 2009, 0,469 kW en 2010, apprentissage 1,6 s.
Pourquoi : pas meilleur que HistGradientBoosting, plus lent, résultat qui dépend du tirage
aléatoire de départ, et beaucoup plus dur à expliquer. Avec 17 000 heures d'apprentissage,
un réseau de neurones n'a pas assez de données pour faire la différence.
"""

from sklearn.impute import SimpleImputer
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ia.modeles_testes._commun import evaluer_prevision


def modele():
    return make_pipeline(
        SimpleImputer(strategy="median"),
        StandardScaler(),
        MLPRegressor(hidden_layer_sizes=(64, 32), max_iter=300, early_stopping=True, random_state=42),
    )


if __name__ == "__main__":
    evaluer_prevision("Réseau de neurones (MLP 64-32)", modele())
