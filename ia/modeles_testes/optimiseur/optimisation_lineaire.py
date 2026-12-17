"""Optimisation linéaire sous un plafond de puissance (optimiseur) : ÉCARTÉE pour la V1, piste pour Spring.

Lancer :  uv run python -m ia.modeles_testes.optimiseur.optimisation_lineaire

Idée : chaque jour, on répartit l'énergie décalable sur les 8 heures creuses avec un programme
linéaire (scipy.optimize.linprog) : même coût que « tout à 22 h », mais en rendant la plus forte
heure la plus basse possible, sous un plafond (99e centile des heures de 2009, 3,7 kW).
Résultat sur 2009 : 1 738 € au lieu de 1 908 € (171 € de gain, 100 % du maximum), aucune heure
au-dessus de 5 kW, moins d'une seconde de calcul pour l'année.
Pourquoi pas en V1 : comme « tout décaler », il faut savoir à l'avance ce que la maison va consommer,
et ses décisions ne s'expliquent pas en une phrase. Avec la prévision des 24 h, c'est la meilleure
piste pour la suite : planifier la nuit à l'avance au lieu de réagir.
"""

import time

import numpy as np
import pandas as pd
from scipy.optimize import linprog

from ia.modeles_testes._commun import decalable, evaluer_strategie
from optimiseur.recommandations import Tarif


def lineaire(df: pd.DataFrame, tarif: Tarif, plafond_kw: float) -> tuple[pd.Series, dict]:
    """Même énergie que « tout décaler », mais répartie par un programme linéaire sous un plafond."""
    total = df.set_index("ts")["global_active_power"].copy()
    kw = decalable(df, tarif)
    total -= kw.fillna(0)
    heures = total.resample("h").mean()
    par_jour = (kw.fillna(0) / 60).groupby(kw.index.normalize()).sum()
    duree = 0.0
    for jour, kwh in par_jour.items():
        creuses = pd.date_range(jour + pd.Timedelta(hours=22), periods=8, freq="h")
        base = heures.reindex(creuses).fillna(0).to_numpy()
        marge = np.clip(plafond_kw - base, 0, None)
        if kwh <= 0 or marge.sum() < kwh:
            marge = marge + (kwh - marge.sum() + 0.01) / 8  # plafond impossible : on le relâche un peu
        t0 = time.perf_counter()
        # Variables : kWh mis dans chacune des 8 heures creuses. Coût identique (prix HC) :
        # on minimise la puissance de pointe en ajoutant une variable « pic » p, x_i + base_i ≤ p.
        c = np.r_[np.zeros(8), 1.0]
        a_ub = np.c_[np.eye(8), -np.ones(8)]
        b_ub = -base
        res = linprog(
            c,
            A_ub=a_ub,
            b_ub=b_ub,
            A_eq=[np.r_[np.ones(8), 0]],
            b_eq=[kwh],
            bounds=[(0, m) for m in marge] + [(0, None)],
            method="highs",
        )
        duree += time.perf_counter() - t0
        for h, x in zip(creuses, res.x[:8], strict=True):
            idx = pd.date_range(h, periods=60, freq="min")
            idx = idx[idx.isin(total.index)]
            total.loc[idx] += x  # x kWh sur 1 h = x kW de plus pendant l'heure
    return total, {
        "actions_demandees": int((par_jour > 0).sum()),
        "attente_moyenne_h": None,
        "calcul_s": round(duree, 2),
    }


if __name__ == "__main__":
    evaluer_strategie("Optimisation linéaire sous plafond", lineaire)
