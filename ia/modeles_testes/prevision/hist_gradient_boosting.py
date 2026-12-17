"""HistGradientBoostingRegressor (prévision) : RETENU, c'est le modèle de ia/prevision.py.

Lancer :  uv run python -m ia.modeles_testes.prevision.hist_gradient_boosting

Idée : 300 petits arbres appris l'un après l'autre, chacun corrigeant les erreurs des précédents.
Résultat : MAE 0,464 kW en 2009 (24 % de mieux que la veille), 0,463 kW en 2010, apprentissage 0,6 s.
Pourquoi : le meilleur sur les deux années de test, rapide, et le seul qui accepte les heures
manquantes (NaN) tel quel. Réglages : 300 itérations, taux 0,05 ; les 18 réglages essayés sur
2008 donnent tous entre 0,536 et 0,552 kW, le réglage compte donc peu.
"""

from sklearn.ensemble import HistGradientBoostingRegressor

from ia.modeles_testes._commun import evaluer_prevision


def modele():
    return HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, random_state=42)


if __name__ == "__main__":
    evaluer_prevision("HistGradientBoosting (retenu)", modele())
