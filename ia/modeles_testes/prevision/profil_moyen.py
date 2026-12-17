"""Profil moyen heure × jour × mois (prévision) : ÉCARTÉ.

Lancer :  uv run python -m ia.modeles_testes.prevision.profil_moyen

Idée : la prévision d'un mardi de janvier à 19 h est la moyenne de tous les mardis de janvier
à 19 h vus en 2007-2008. Un simple tableau de moyennes, sans algorithme.
Résultat : MAE 0,485 kW en 2009 (20 % de mieux que la veille), 0,489 kW en 2010.
Pourquoi : il montre que l'essentiel vient du calendrier. Mais il ne s'adapte pas à ce qui se passe
cette semaine, et les modèles qui apprennent font un peu mieux.
"""

import pandas as pd

from ia.modeles_testes._commun import evaluer_prevision

CLE = ["heure", "jour_semaine", "mois"]


def regle(x, x_train, y_train):
    profil = x_train[CLE].assign(y=y_train.to_numpy()).groupby(CLE)["y"].mean()
    return profil.reindex(pd.MultiIndex.from_frame(x[CLE])).to_numpy()


if __name__ == "__main__":
    evaluer_prevision("Profil moyen heure × jour × mois", regle=regle)
