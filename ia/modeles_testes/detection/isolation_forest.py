"""IsolationForest (détection des pics) : ÉCARTÉE, gardée en option dans ia/detection.py.

Lancer :  uv run python -m ia.modeles_testes.detection.isolation_forest

Idée : des arbres coupent les données au hasard ; une minute « rare » est isolée en peu de coupes.
Elle apprend seule ce qui est normal, sans qu'on écrive de règle. Variables : l'heure (en cercle),
la puissance, sa moyenne sur 15 min et les 3 sous-compteurs.
Résultat : 0 pic retrouvé sur 62 (précision 0 %, rappel 0 %), 1,18 fausse alerte par semaine.
Utilisée seule pour TOUS les types d'anomalies : rappel 6 % contre 75 % pour nos 4 règles.
Pourquoi : elle cherche ce qui est rare en général. Un pic de +3 à +5 kW pendant 10 minutes
ressemble à une soirée chargée, qu'elle juge normale. Elle ne sait pas ce que nous cherchons.
"""

from sklearn.ensemble import IsolationForest

from ia.modeles_testes._commun import evaluer_pics, variables_minute


def apprendre(train):
    x = variables_minute(train.dropna(subset=["global_active_power"]))
    return IsolationForest(n_estimators=100, contamination=0.002, random_state=42).fit(
        x.sample(min(len(x), 200_000), random_state=42)
    )


def signaler(df, foret):
    return -foret.score_samples(variables_minute(df)) > -foret.offset_


if __name__ == "__main__":
    evaluer_pics("IsolationForest", apprendre, signaler)
