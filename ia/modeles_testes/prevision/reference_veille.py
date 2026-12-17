"""Référence « même heure la veille » (prévision) : ÉCARTÉE, sert de base de comparaison.

Lancer :  uv run python -m ia.modeles_testes.prevision.reference_veille

Idée : demain à 19 h ressemblera à aujourd'hui à 19 h. Aucun apprentissage.
Résultat : MAE 0,609 kW en 2009, 0,558 kW en 2010.
Pourquoi : c'est la règle la plus simple possible. Un modèle n'a d'intérêt que s'il fait mieux
qu'elle ; on garde donc ses prévisions dans le dashboard (courbe en pointillés) pour comparer.
"""

from ia.modeles_testes._commun import evaluer_prevision


def regle(x, x_train, y_train):
    return x["il_y_a_24h"]


if __name__ == "__main__":
    evaluer_prevision("Même heure la veille", regle=regle)
