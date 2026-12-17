"""Référence « même heure la semaine passée » (prévision) : ÉCARTÉE.

Lancer :  uv run python -m ia.modeles_testes.prevision.reference_semaine_passee

Idée : mardi prochain à 19 h ressemblera à mardi dernier à 19 h (prend en compte le week-end).
Résultat : MAE 0,565 kW en 2009 (7 % de mieux que la veille), mais 0,574 kW en 2010 (moins bien).
Pourquoi : pas stable d'une année à l'autre, et loin derrière les modèles qui apprennent.
"""

from ia.modeles_testes._commun import evaluer_prevision


def regle(x, x_train, y_train):
    return x["il_y_a_1_semaine"]


if __name__ == "__main__":
    evaluer_prevision("Même heure la semaine passée", regle=regle)
