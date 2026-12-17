"""Comparatif des choix de nettoyage (format de fichier, types, minutes manquantes).

    uv run python -m analyses.comparatifs.nettoyage

1. Format de stockage : relire le CSV brut à chaque fois, ou le Parquet produit une fois ?
2. Lecture des dates : laisser pandas deviner le format, ou le donner ?
3. float32 ou float64 : combien de mémoire, quelle perte de précision ?
4. Minutes manquantes : à quoi ressemblent les trous, et faut-il les boucher ?
   On crée de faux trous dans des données complètes, on les bouche de plusieurs façons
   et on mesure l'erreur. Puis on regarde l'effet sur la prévision.
"""

import time

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from analyses.comparatifs.commun import RACINE, ecrire, minutes
from ia.prevision import _variables, horaire
from pipeline.nettoyage import COLONNES

CSV = RACINE / "data" / "household_power_consumption.txt"
PARQUET = RACINE / "data" / "mesures.parquet"


def _temps(f, repetitions=1) -> float:
    meilleurs = []
    for _ in range(repetitions):
        t0 = time.perf_counter()
        f()
        meilleurs.append(time.perf_counter() - t0)
    return round(min(meilleurs), 2)


def formats() -> pd.DataFrame:
    lignes = []
    if CSV.exists():
        lignes.append(
            {
                "option": "CSV brut (lecture + conversion des dates)",
                "taille_mo": round(CSV.stat().st_size / 1e6, 1),
                "lecture_s": _temps(
                    lambda: pd.to_datetime(
                        (lambda d: d["Date"] + " " + d["Time"])(
                            pd.read_csv(CSV, sep=";", na_values=["?"], dtype={c: "float32" for c in COLONNES})
                        ),
                        format="%d/%m/%Y %H:%M:%S",
                    )
                ),
            }
        )
    lignes.append(
        {
            "option": "Parquet nettoyé (retenu)",
            "taille_mo": round(PARQUET.stat().st_size / 1e6, 1),
            "lecture_s": _temps(lambda: pd.read_parquet(PARQUET), 3),
        }
    )
    return pd.DataFrame(lignes)


def dates() -> pd.DataFrame:
    if not CSV.exists():
        return pd.DataFrame()
    brut = pd.read_csv(CSV, sep=";", usecols=["Date", "Time"], nrows=500_000)
    texte = brut["Date"] + " " + brut["Time"]
    lignes = []
    t = _temps(lambda: pd.to_datetime(texte, format="%d/%m/%Y %H:%M:%S"), 3)
    lignes.append({"option": "Format donné %d/%m/%Y (retenu)", "secondes_pour_500k_lignes": t, "dates_justes": "oui"})
    t0 = time.perf_counter()
    try:
        devine = pd.to_datetime(texte, format="mixed")
        juste = (devine == pd.to_datetime(texte, format="%d/%m/%Y %H:%M:%S")).mean()
        verdict = f"{juste:.0%} justes (jour et mois inversés quand le jour ≤ 12)"
    except (ValueError, TypeError) as e:
        verdict = f"erreur : {type(e).__name__}"
    lignes.append(
        {
            "option": "pandas devine le format",
            "secondes_pour_500k_lignes": round(time.perf_counter() - t0, 2),
            "dates_justes": verdict,
        }
    )
    return pd.DataFrame(lignes)


def types(df: pd.DataFrame) -> pd.DataFrame:
    num = df.drop(columns="ts")
    m32 = num.astype("float32").memory_usage(deep=True).sum() / 1e6
    m64 = num.astype("float64").memory_usage(deep=True).sum() / 1e6
    # La mesure la plus fine du dataset est au millième (3 décimales) : float32 garde ~7 chiffres.
    ecart = (num.astype("float32").astype("float64") - num.astype("float64").round(3)).abs().max().max()
    return pd.DataFrame(
        [
            {"type": "float64", "memoire_mo": round(m64), "ecart_max": 0.0},
            {"type": "float32 (retenu)", "memoire_mo": round(m32), "ecart_max": float(f"{ecart:.1e}")},
        ]
    )


def trous(df: pd.DataFrame) -> pd.DataFrame:
    """Combien de trous, de quelle longueur, et quelle part des minutes manquantes ils représentent."""
    vide = df["global_active_power"].isna().to_numpy()
    bloc = np.flatnonzero(np.diff(np.r_[0, vide.astype(int), 0]))
    longueurs = bloc[1::2] - bloc[::2]
    classes = pd.cut(
        longueurs, [0, 1, 10, 60, 24 * 60, 10**7], labels=["1 min", "2-10 min", "11-60 min", "1-24 h", "plus d'un jour"]
    )
    t = pd.DataFrame({"classe": classes, "minutes": longueurs}).groupby("classe", observed=False)
    sortie = t.agg(nb_trous=("minutes", "size"), minutes_manquantes=("minutes", "sum")).reset_index()
    sortie["part_des_minutes_manquantes_pct"] = (sortie["minutes_manquantes"] / vide.sum() * 100).round(1)
    return sortie


def boucher(df: pd.DataFrame) -> pd.DataFrame:
    """Faux trous dans 2009 (minutes complètes), bouchés de 4 façons ; erreur moyenne en kW."""
    s = df.set_index("ts")["global_active_power"]["2009"]
    profil = s.groupby([s.index.day_of_week, s.index.hour]).transform("mean")  # moyenne même jour et heure
    rng = np.random.default_rng(0)
    lignes = []
    for nom, duree in [("10 min", 10), ("2 h", 120), ("1 jour", 1440)]:
        erreurs = {"Dernière valeur connue (ffill)": [], "Interpolation linéaire": [], "Profil moyen jour × heure": []}
        for _ in range(300):
            i = int(rng.integers(2000, len(s) - duree - 2000))
            vrai = s.iloc[i : i + duree]
            if vrai.isna().any() or s.iloc[i - 1 : i + duree + 1].isna().any():
                continue
            troue = s.iloc[i - 1500 : i + duree + 1500].copy()
            troue.iloc[1500 : 1500 + duree] = np.nan
            erreurs["Dernière valeur connue (ffill)"].append(
                (troue.ffill().iloc[1500 : 1500 + duree] - vrai).abs().mean()
            )
            erreurs["Interpolation linéaire"].append(
                (troue.interpolate().iloc[1500 : 1500 + duree] - vrai).abs().mean()
            )
            erreurs["Profil moyen jour × heure"].append((profil.iloc[i : i + duree] - vrai).abs().mean())
        for methode, e in erreurs.items():
            lignes.append(
                {"longueur_du_trou": nom, "methode": methode, "erreur_moyenne_kw": round(float(np.mean(e)), 3)}
            )
    t = pd.DataFrame(lignes).pivot(index="methode", columns="longueur_du_trou", values="erreur_moyenne_kw")
    return t[["10 min", "2 h", "1 jour"]].reset_index()


def effet_prevision(df: pd.DataFrame) -> pd.DataFrame:
    """Le modèle de prévision apprend-il mieux si on bouche les trous avant ?"""
    lignes = []
    vrai_serie = horaire(df)
    cibles = vrai_serie["2009-01-01":"2009-12-31 23:00"].index
    vrai = vrai_serie.reindex(cibles)
    for nom, d in [
        ("Trous laissés vides, le modèle gère les NaN (retenu)", df),
        (
            "Trous bouchés par interpolation linéaire",
            df.assign(global_active_power=df["global_active_power"].interpolate()),
        ),
    ]:
        serie = horaire(d)
        train = serie[:"2008-12-31 23:00"].dropna()
        m = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, random_state=42)
        m.fit(_variables(serie, train.index), train)
        prevu = pd.Series(m.predict(_variables(serie, cibles)), index=cibles)
        ok = vrai.notna()
        lignes.append(
            {
                "option": nom,
                "heures_apprises": len(train),
                "mae_2009_kw": round(float((vrai[ok] - prevu[ok]).abs().mean()), 3),
            }
        )
    return pd.DataFrame(lignes)


def main() -> None:
    ecrire(formats(), "nettoyage_formats")
    ecrire(dates(), "nettoyage_dates")
    df = minutes()
    ecrire(types(df), "nettoyage_types")
    ecrire(trous(df), "nettoyage_trous")
    ecrire(boucher(df), "nettoyage_boucher")
    ecrire(effet_prevision(df), "nettoyage_effet_prevision")


if __name__ == "__main__":
    main()
