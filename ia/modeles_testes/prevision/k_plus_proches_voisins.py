"""k plus proches voisins, k = 20 (prévision) : ÉCARTÉ.

Lancer :  uv run python -m ia.modeles_testes.prevision.k_plus_proches_voisins

Idée : pour prévoir une heure, on cherche les 20 heures du passé qui lui ressemblent le plus
(même heure, même saison, consommation récente proche) et on fait la moyenne de ce qu'elles ont donné.
Résultat : MAE 0,476 kW en 2009, 0,474 kW en 2010. Prévision 10 fois plus lente que les autres.
Pourquoi : moins précis que HistGradientBoosting, il garde tout l'historique en mémoire et il faut
boucher les trous avant.
"""

from sklearn.impute import SimpleImputer
from sklearn.neighbors import KNeighborsRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ia.modeles_testes._commun import evaluer_prevision


def modele():
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), KNeighborsRegressor(n_neighbors=20))


if __name__ == "__main__":
    evaluer_prevision("k plus proches voisins (k = 20)", modele())
