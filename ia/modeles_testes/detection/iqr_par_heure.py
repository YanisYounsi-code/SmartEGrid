"""IQR par heure, au-delà de Q3 + 3 × IQR (détection des pics) : ÉCARTÉ de peu.

Lancer :  uv run python -m ia.modeles_testes.detection.iqr_par_heure

Idée : pour chaque heure, on regarde l'écart entre le 1er et le 3e quartile (IQR) ; au-delà de
Q3 + 3 × IQR, la minute est anormale. Méthode classique des « boîtes à moustaches ».
Résultat : précision 34 %, rappel 35 %, F1 0,35, 1,95 fausse alerte par semaine.
Pourquoi : même F1 que le z-score par heure, mais 30 % de fausses alertes en plus. Sans le
filtre « 2,5 kW au-dessus de la normale », il tombe à 13 % de précision.
"""

from ia.modeles_testes._commun import evaluer_pics


def apprendre(train):
    p = train["global_active_power"]
    q = p.groupby(train["ts"].dt.hour).quantile([0.25, 0.75]).unstack()
    return q[0.75].to_numpy(), (q[0.75] - q[0.25]).to_numpy()


def signaler(df, appris):
    q3, iqr = appris
    h = df["ts"].dt.hour.to_numpy()
    return df["global_active_power"].to_numpy() > q3[h] + 3 * iqr[h]


if __name__ == "__main__":
    evaluer_pics("IQR par heure (> Q3 + 3 × IQR)", apprendre, signaler)
