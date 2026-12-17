"""z-score global, sans tenir compte de l'heure (détection des pics) : ÉCARTÉ.

Lancer :  uv run python -m ia.modeles_testes.detection.zscore_global

Idée : alerte quand la puissance est à plus de 4 écarts-types de la moyenne de toute l'année.
Résultat : précision 33 %, rappel 35 %, F1 0,34, 2,05 fausses alertes par semaine.
Pourquoi : la nuit et le soir n'ont pas la même « normale » ; une seule moyenne lève plus de
fausses alertes le soir que le z-score calculé heure par heure.
"""

from ia.modeles_testes._commun import evaluer_pics


def apprendre(train):
    p = train["global_active_power"]
    return float(p.mean()), float(p.std())


def signaler(df, appris):
    moyenne, ecart = appris
    return (df["global_active_power"] - moyenne) / ecart > 4


if __name__ == "__main__":
    evaluer_pics("z-score global (sans l'heure) > 4", apprendre, signaler)
