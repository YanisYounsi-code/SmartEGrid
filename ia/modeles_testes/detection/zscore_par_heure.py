"""z-score par heure (détection des pics) : RETENU, c'est la règle « pic » de ia/detection.py.

Lancer :  uv run python -m ia.modeles_testes.detection.zscore_par_heure
          uv run python -m ia.modeles_testes.detection.zscore_par_heure 3     (autre seuil)

Idée : pour chaque heure de la journée, on apprend la moyenne et l'écart-type de la puissance.
Une minute à plus de 4 écarts-types de la normale de SON heure est anormale.
Résultat (seuil 4) : précision 38 %, rappel 32 %, F1 0,35, 1,50 fausse alerte par semaine.
Pourquoi : la meilleure précision et le moins de fausses alertes des méthodes testées, et elle
s'explique en une phrase. Le seuil 4 est prudent : avec 3, rappel 74 % et F1 0,45, mais 4,5 fausses
alertes par semaine. C'est un réglage à décider avec les utilisateurs.
"""

import sys

from ia.modeles_testes._commun import evaluer_pics

SEUIL = float(sys.argv[1]) if len(sys.argv) > 1 else 4.0


def apprendre(train):
    p = train.dropna(subset=["global_active_power"])
    par_heure = p.groupby(p["ts"].dt.hour)["global_active_power"]
    return par_heure.mean().to_numpy(), par_heure.std().to_numpy()


def signaler(df, appris):
    moyenne, ecart = appris
    h = df["ts"].dt.hour.to_numpy()
    return (df["global_active_power"].to_numpy() - moyenne[h]) / ecart[h] > SEUIL


if __name__ == "__main__":
    evaluer_pics(f"z-score par heure > {SEUIL:g} (retenu)", apprendre, signaler)
