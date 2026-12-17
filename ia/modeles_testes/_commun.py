"""Ce qui est identique pour tous les modèles testés : les données, le découpage et la mesure.

Tous les modèles passent par les mêmes fonctions : seule la méthode change, la comparaison est juste.
- Prévision : apprentissage 2007-2008, test sur 2009 puis 2010 (années jamais vues).
- Détection des pics : 11 fenêtres de deux semaines en 2009-2010 avec des anomalies injectées.
"""

import time

import numpy as np
import pandas as pd

from analyses.comparatifs import detection as comparatif_detection
from analyses.comparatifs.commun import minutes
from ia import detection
from ia.evaluation import anomalies_injectees, precision_rappel
from ia.prevision import _variables, horaire

FIN_APPRENTISSAGE = "2008-12-31 23:00"
TESTS = {"2009": ("2009-01-01", "2009-12-31 23:00"), "2010": ("2010-01-01", "2010-11-26 23:00")}


# ─────────────── Prévision ───────────────


def donnees_prevision():
    """Série horaire (kW), variables d'apprentissage et cible 2007-2008."""
    serie = horaire(minutes())
    cible = serie[serie.index <= FIN_APPRENTISSAGE].dropna()
    return serie, _variables(serie, cible.index), cible


def _mae_rmse(vrai: pd.Series, prevu) -> tuple[float, float]:
    prevu = pd.Series(np.asarray(prevu, dtype=float), index=vrai.index)
    ok = vrai.notna() & prevu.notna()
    err = vrai[ok] - prevu[ok]
    return float(err.abs().mean()), float(np.sqrt((err**2).mean()))


def evaluer_prevision(nom: str, modele=None, regle=None) -> None:
    """Entraîne `modele` (scikit-learn) ou applique `regle(x)` (sans apprentissage), puis affiche les erreurs."""
    serie, x_train, y_train = donnees_prevision()
    print(f"\n{nom}")
    if modele is not None:
        t0 = time.perf_counter()
        modele.fit(x_train, y_train)
        print(f"  apprentissage sur {len(y_train)} heures (2007-2008) : {time.perf_counter() - t0:.2f} s")
    for annee, (a, b) in TESTS.items():
        cibles = serie[(serie.index >= a) & (serie.index <= b)].index
        x = _variables(serie, cibles)
        prevu = modele.predict(x) if modele is not None else regle(x, x_train, y_train)
        mae, rmse = _mae_rmse(serie.reindex(cibles), prevu)
        ref, _ = _mae_rmse(serie.reindex(cibles), x["il_y_a_24h"])
        print(f"  test {annee} : MAE {mae:.3f} kW, RMSE {rmse:.3f} kW, gain sur « la veille » {(ref - mae) / ref:+.0%}")


# ─────────────── Détection des pics ───────────────


def evaluer_pics(nom: str, apprendre, signaler) -> None:
    """`apprendre(train)` renvoie ce que la méthode a appris ; `signaler(df, appris)` renvoie un masque de minutes.

    Pour toutes les méthodes : on ne garde que les minutes au moins 2,5 kW au-dessus de la normale,
    hors des minutes déjà expliquées par les 3 autres règles, regroupées en événements de 5 à 45 min.
    """
    toutes = minutes("2007-01-01", "2010-12-31")
    train = toutes[toutes["ts"] <= "2008-12-31 23:59"]
    profil = detection.entrainer(train, avec_foret=False)
    t0 = time.perf_counter()
    appris = apprendre(train)
    duree = time.perf_counter() - t0
    alertes = justes = pics = retrouves = 0
    fenetres = comparatif_detection._fenetres(toutes)
    for df in fenetres:
        df = df.reset_index(drop=True)
        vraies = [v for v in anomalies_injectees(df) if v["type"] == "pic"]
        attendu = profil.moyenne_h[df["ts"].dt.hour.to_numpy()]
        fort = df["global_active_power"] - attendu > 2.5
        libre = ~comparatif_detection._deja_explique(df, profil)
        masque = pd.Series(np.asarray(signaler(df, appris)), index=df.index)
        evts = comparatif_detection._evenements(df, masque & fort & libre)
        r = precision_rappel(vraies, evts, df["ts"].max())
        alertes += r["alertes"]
        justes += round((r["precision"] or 0) * r["alertes"])
        pics += r["injectees"]
        retrouves += round((r["rappel"] or 0) * r["injectees"])
    prec = justes / alertes if alertes else 0
    rap = retrouves / pics if pics else 0
    f1 = 2 * prec * rap / (prec + rap) if prec + rap else 0
    print(f"\n{nom}  (apprentissage {duree:.1f} s)")
    print(f"  {pics} pics injectés dans {len(fenetres)} fenêtres de 2 semaines, {alertes} alertes levées")
    print(
        f"  précision {prec:.0%}, rappel {rap:.0%}, F1 {f1:.2f}, "
        f"fausses alertes {(alertes - justes) / (2 * len(fenetres)):.2f} par semaine"
    )


def variables_minute(df: pd.DataFrame) -> pd.DataFrame:
    """Les 7 variables par minute utilisées par IsolationForest et LOF (heure en cercle + mesures)."""
    return detection._variables(df)


# ─────────────── Optimiseur ───────────────

KW = 60 / 1000  # Wh/min → kW


def decalable(df: pd.DataFrame, tarif) -> pd.Series:
    """Puissance (kW) décalable consommée en HP : les cycles de lavage et de chauffe-eau.

    Même définition que les règles de l'optimiseur (cycles repérés par _cycles, moins 1 Wh/min de fond),
    pour que toutes les stratégies décalent la même énergie : seul le « comment » change.
    """
    from optimiseur.recommandations import _cycles

    d = df.reset_index(drop=True)
    hp = ~((d["ts"].dt.hour >= tarif.hc_debut) | (d["ts"].dt.hour < tarif.hc_fin))
    kw = pd.Series(0.0, index=d.index)
    for col, seuil, duree in [("sub_metering_2", 8, 15), ("sub_metering_3", 10, 20)]:
        for a, b in _cycles(d[col], d["ts"], seuil=seuil, duree_min=duree):
            kw.loc[a:b] += ((d.loc[a:b, col] - 1).clip(lower=0) * KW).to_numpy()
    return kw.where(hp, 0).set_axis(d["ts"])


def evaluer_strategie(nom: str, strategie) -> None:
    """Rejoue 2009 avec `strategie(df, tarif, plafond_kw)` et compare au coût sans rien faire."""
    from analyses.comparatifs.optimiseur import _cout_et_pics
    from optimiseur.recommandations import Tarif

    tarif = Tarif()
    df = minutes("2009-01-01", "2009-12-31 23:59")
    df[["sub_metering_2", "sub_metering_3"]] = df[["sub_metering_2", "sub_metering_3"]].fillna(0)
    ref = df.set_index("ts")["global_active_power"]
    plafond = float(ref.resample("h").mean().quantile(0.99))
    avant = _cout_et_pics(ref, tarif)
    t0 = time.perf_counter()
    total, infos = strategie(df, tarif, plafond)
    apres = _cout_et_pics(total, tarif)
    print(f"\n{nom}  (calcul {time.perf_counter() - t0:.1f} s, année 2009, HP 0,2142 € / HC 0,1589 €)")
    avant_eur, apres_eur = avant["cout_eur"], apres["cout_eur"]
    print(f"  coût {avant_eur:.0f} € → {apres_eur:.0f} € (gain {avant_eur - apres_eur:.0f} €)")
    print(f"  part en heures pleines {avant['part_hp_pct']} % → {apres['part_hp_pct']} %")
    print(
        f"  heures au-dessus de 5 kW {avant['heures_au_dessus_de_5kw']} → {apres['heures_au_dessus_de_5kw']}, "
        f"pic horaire {avant['pic_horaire_kw']} → {apres['pic_horaire_kw']} kW"
    )
