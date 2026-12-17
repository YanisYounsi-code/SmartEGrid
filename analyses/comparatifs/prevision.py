"""Comparatif des modèles de prévision (pourquoi HistGradientBoostingRegressor).

    uv run python -m analyses.comparatifs.prevision

Même problème pour tous : prévoir la puissance moyenne de chaque heure des 24 h à venir,
avec seulement des informations connues au moins 24 h avant (comme dans ia/prevision.py).

- Apprentissage : 2007-2008.  Test : toute l'année 2009, puis 2010 (jamais vues).
- Réglage des hyperparamètres : apprentissage 2007, validation 2008 (le test n'est pas touché).
- Mesures : MAE et RMSE en kW, gain par rapport à « même heure la veille », temps de calcul.
"""

import numpy as np
import pandas as pd
from sklearn.compose import make_column_transformer
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LinearRegression
from sklearn.neighbors import KNeighborsRegressor
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from analyses.comparatifs.commun import chrono, ecrire, minutes
from ia.prevision import _variables, horaire

CALENDRIER = ["heure", "jour_semaine", "weekend", "mois"]


def _mesures(vrai: pd.Series, prevu: np.ndarray) -> tuple[float, float]:
    prevu = pd.Series(prevu, index=vrai.index)
    ok = vrai.notna() & prevu.notna()
    err = vrai[ok] - prevu[ok]
    return round(float(err.abs().mean()), 3), round(float(np.sqrt((err**2).mean())), 3)


def _lineaire():
    """Régression linéaire : l'heure et le jour en catégories (sinon « 23 h » vaudrait 23 fois « 1 h »)."""
    prep = make_column_transformer(
        (OneHotEncoder(handle_unknown="ignore"), ["heure", "jour_semaine", "mois"]),
        remainder=make_pipeline(SimpleImputer(strategy="median"), StandardScaler()),
    )
    return make_pipeline(prep, LinearRegression())


def modeles() -> dict:
    """Les candidats. Seul HistGradientBoosting accepte les heures manquantes (NaN) tel quel."""
    return {
        "Régression linéaire": _lineaire(),
        "k plus proches voisins (k=20)": make_pipeline(
            SimpleImputer(strategy="median"), StandardScaler(), KNeighborsRegressor(n_neighbors=20)
        ),
        "Réseau de neurones (MLP 64-32)": make_pipeline(
            SimpleImputer(strategy="median"),
            StandardScaler(),
            MLPRegressor(hidden_layer_sizes=(64, 32), max_iter=300, early_stopping=True, random_state=42),
        ),
        "Random Forest (300 arbres)": make_pipeline(
            SimpleImputer(strategy="median"),
            RandomForestRegressor(n_estimators=300, min_samples_leaf=5, n_jobs=-1, random_state=42),
        ),
        "HistGradientBoosting (retenu)": HistGradientBoostingRegressor(
            max_iter=300, learning_rate=0.05, random_state=42
        ),
    }


def comparer(serie: pd.Series, train_fin: str, test: tuple[str, str]) -> pd.DataFrame:
    train = serie[serie.index <= train_fin].dropna()
    x_train = _variables(serie, train.index)
    cibles = serie[(serie.index >= test[0]) & (serie.index <= test[1])].index
    x_test = _variables(serie, cibles)
    vrai = serie.reindex(cibles)

    lignes = []
    # Références sans apprentissage
    for nom, prevu in [
        ("Même heure la veille (référence)", x_test["il_y_a_24h"].to_numpy()),
        ("Même heure la semaine passée", x_test["il_y_a_1_semaine"].to_numpy()),
    ]:
        lignes.append({"modele": nom, "mae_kw": _mesures(vrai, prevu)[0], "rmse_kw": _mesures(vrai, prevu)[1]})
    # Profil moyen : moyenne apprise par (heure, jour de semaine, mois)
    cle = ["heure", "jour_semaine", "mois"]
    profil = x_train[cle].assign(y=train.to_numpy()).groupby(cle)["y"].mean()
    prevu = profil.reindex(pd.MultiIndex.from_frame(x_test[cle])).to_numpy()
    mae, rmse = _mesures(vrai, prevu)
    lignes.append({"modele": "Profil moyen (heure × jour × mois)", "mae_kw": mae, "rmse_kw": rmse})

    for nom, m in modeles().items():
        r = {"modele": nom}
        with chrono(r, "apprentissage_s"):
            m.fit(x_train, train)
        with chrono(r, "prevision_s"):
            prevu = m.predict(x_test)
        r["mae_kw"], r["rmse_kw"] = _mesures(vrai, prevu)
        lignes.append(r)

    df = pd.DataFrame(lignes)
    ref = df.loc[0, "mae_kw"]
    df["gain_vs_veille_pct"] = ((ref - df["mae_kw"]) / ref * 100).round(1)
    return df[["modele", "mae_kw", "rmse_kw", "gain_vs_veille_pct", "apprentissage_s", "prevision_s"]]


def ablation(serie: pd.Series) -> pd.DataFrame:
    """Quelles variables comptent ? On retire des groupes de variables et on regarde la MAE 2009."""
    train = serie[serie.index <= "2008-12-31 23:00"].dropna()
    cibles = serie["2009-01-01":"2009-12-31 23:00"].index
    x_tr, x_te, vrai = _variables(serie, train.index), _variables(serie, cibles), serie.reindex(cibles)
    groupes = {
        "Toutes les variables (retenu)": [],
        "Sans le calendrier (heure, jour, mois)": CALENDRIER,
        "Sans la consommation passée": ["il_y_a_24h", "il_y_a_48h", "il_y_a_1_semaine", "moyenne_jour_precedent"],
        "Sans il y a 1 semaine": ["il_y_a_1_semaine"],
        "Sans moyenne du jour précédent": ["moyenne_jour_precedent"],
    }
    lignes = []
    for nom, retirer in groupes.items():
        m = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, random_state=42)
        m.fit(x_tr.drop(columns=retirer), train)
        lignes.append({"variante": nom, "mae_kw": _mesures(vrai, m.predict(x_te.drop(columns=retirer)))[0]})
    m = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, random_state=42).fit(x_tr, train)
    ok = vrai.notna()
    imp = permutation_importance(m, x_te[ok], vrai[ok], scoring="neg_mean_absolute_error", n_repeats=5, random_state=0)
    importance = pd.DataFrame(
        {"variable": x_te.columns, "hausse_mae_si_melangee_kw": imp.importances_mean.round(3)}
    ).sort_values("hausse_mae_si_melangee_kw", ascending=False)
    return pd.DataFrame(lignes), importance


def reglage(serie: pd.Series) -> pd.DataFrame:
    """Choix des hyperparamètres : apprentissage 2007, validation 2008 (sans regarder 2009)."""
    train = serie["2007-01-01":"2007-12-31 23:00"].dropna()
    cibles = serie["2008-01-01":"2008-12-31 23:00"].index
    x_tr, x_va, vrai = _variables(serie, train.index), _variables(serie, cibles), serie.reindex(cibles)
    lignes = []
    for it in (100, 300, 600):
        for lr in (0.03, 0.05, 0.1):
            for feuilles in (15, 31):
                m = HistGradientBoostingRegressor(
                    max_iter=it, learning_rate=lr, max_leaf_nodes=feuilles, random_state=42
                ).fit(x_tr, train)
                lignes.append(
                    {
                        "max_iter": it,
                        "learning_rate": lr,
                        "max_leaf_nodes": feuilles,
                        "mae_validation_2008_kw": _mesures(vrai, m.predict(x_va))[0],
                    }
                )
    return pd.DataFrame(lignes).sort_values("mae_validation_2008_kw")


def main() -> None:
    serie = horaire(minutes())
    ecrire(comparer(serie, "2008-12-31 23:00", ("2009-01-01", "2009-12-31 23:00")), "prevision_test_2009")
    ecrire(comparer(serie, "2008-12-31 23:00", ("2010-01-01", "2010-11-26 23:00")), "prevision_test_2010")
    abl, imp = ablation(serie)
    ecrire(abl, "prevision_ablation")
    ecrire(imp, "prevision_importance")
    ecrire(reglage(serie).head(8), "prevision_reglage")


if __name__ == "__main__":
    main()
