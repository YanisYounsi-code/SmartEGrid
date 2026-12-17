"""Tout décaler à 22 h (optimiseur) : ÉCARTÉ, sert de borne maximale.

Lancer :  uv run python -m ia.modeles_testes.optimiseur.tout_decaler_22h

Idée : chaque jour, tous les cycles de lavage et de chauffe-eau faits en heures pleines sont
relancés à 22 h, au début des heures creuses. Suppose qu'on sait le matin tout ce que la journée fera.
Résultat sur 2009 : 1 741 € au lieu de 1 908 € (168 € de gain, 98 % du maximum), 17 heures au-dessus de 5 kW.
Pourquoi : impossible en direct (il faut connaître l'avenir) et tout repart en même temps à 22 h,
ce qui crée des pointes. Il sert à mesurer quelle part du gain possible nos règles atteignent.
"""

import pandas as pd

from ia.modeles_testes._commun import decalable, evaluer_strategie
from optimiseur.recommandations import Tarif


def tout_decaler(df: pd.DataFrame, tarif: Tarif) -> tuple[pd.Series, dict]:
    total = df.set_index("ts")["global_active_power"].copy()
    kw = decalable(df, tarif)
    total -= kw.fillna(0)
    par_jour = (kw.fillna(0) / 60).groupby(kw.index.normalize()).sum()  # kWh
    for jour, kwh in par_jour.items():
        # toute l'énergie est relancée à 22 h, à 2 kW (puissance d'un chauffe-eau), jusqu'à épuisement
        n = int(round(kwh / 2 * 60))
        idx = pd.date_range(jour + pd.Timedelta(hours=22), periods=n, freq="min")
        idx = idx[idx.isin(total.index)]
        total.loc[idx] += 2.0
    return total, {"actions_demandees": int((par_jour > 0).sum()), "attente_moyenne_h": None}


if __name__ == "__main__":
    evaluer_strategie("Tout décaler à 22 h", lambda df, tarif, plafond: tout_decaler(df, tarif))
