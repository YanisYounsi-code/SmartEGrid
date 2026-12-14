"""Effet d'une action « Appliquer » sur la courbe du scénario optimisé (Kamel).

Deux types d'action, venues de la table actions :
- decalage : l'énergie d'une zone entre `debut` et `fin` est retirée, puis rejouée à partir
  de `nouveau_debut` (ex. le lave-linge relancé à 22 h, en heures creuses) ;
- coupure  : la zone est ramenée à son niveau de veille entre `debut` et `fin`
  (ex. le four oublié est éteint).

Fonction PURE : courbe en entrée, courbe modifiée en sortie. On la teste sans base.
"""

import pandas as pd

KW_PAR_WH_MINUTE = 60 / 1000


def appliquer_action(minutes: pd.DataFrame, action: dict) -> pd.DataFrame:
    """Renvoie une copie de la courbe (colonnes de mesures, index quelconque) avec l'action appliquée."""
    df = minutes.copy()
    col = f"sub_metering_{action['sous_compteur']}"
    debut, fin = pd.Timestamp(action["debut"]), pd.Timestamp(action["fin"])
    fenetre = (df["ts"] >= debut) & (df["ts"] < fin)
    if not fenetre.any():
        return df

    # Niveau de fond de la zone (frigo, veilles…), mesuré sur les 24 h autour de l'action :
    # on ne déplace que ce qui dépasse ce fond.
    autour = (df["ts"] >= debut - pd.Timedelta(hours=12)) & (df["ts"] < debut + pd.Timedelta(hours=12))
    veille = df.loc[autour, col].quantile(0.1)
    surplus = (df.loc[fenetre, col] - veille).clip(lower=0).fillna(0)

    # 1. On retire le surplus de la zone sur la plage d'origine (et du total en kW)
    df.loc[fenetre, col] -= surplus
    df.loc[fenetre, "global_active_power"] -= surplus * KW_PAR_WH_MINUTE

    # 2. Pour un décalage, on rejoue ce même surplus, minute par minute, à la nouvelle heure
    if action["type"] == "decalage":
        decalage = pd.Timestamp(action["nouveau_debut"]) - debut
        cible = df["ts"].isin(df.loc[fenetre, "ts"] + decalage)
        valeurs = surplus.to_numpy()[: cible.sum()]
        df.loc[cible, col] += valeurs
        df.loc[cible, "global_active_power"] += valeurs * KW_PAR_WH_MINUTE

    df["global_active_power"] = df["global_active_power"].round(3)
    return df
