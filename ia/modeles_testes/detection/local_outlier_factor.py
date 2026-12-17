"""Local Outlier Factor (détection des pics) : ÉCARTÉ.

Lancer :  uv run python -m ia.modeles_testes.detection.local_outlier_factor

Idée : une minute est anormale si ses 35 voisines les plus proches (dans l'espace des variables)
sont bien plus serrées entre elles qu'autour d'elle. Appris sur 50 000 minutes tirées au hasard.
Résultat : 0 pic retrouvé sur 62, 0,45 fausse alerte par semaine.
Pourquoi : même défaut qu'IsolationForest (cherche le rare, pas nos anomalies), et plus lent.
"""

from sklearn.neighbors import LocalOutlierFactor

from ia.modeles_testes._commun import evaluer_pics, variables_minute


def apprendre(train):
    x = variables_minute(train.dropna(subset=["global_active_power"])).sample(50_000, random_state=0)
    return LocalOutlierFactor(n_neighbors=35, novelty=True, contamination=0.002).fit(x.to_numpy())


def signaler(df, lof):
    return lof.predict(variables_minute(df).to_numpy()) == -1


if __name__ == "__main__":
    evaluer_pics("Local Outlier Factor", apprendre, signaler)
