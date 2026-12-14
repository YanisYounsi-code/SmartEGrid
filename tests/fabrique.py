"""Fabrique de fausses données au format de la table mesures, pour les tests.

Le vrai CSV (127 Mo) n'est pas dans Git. Ces données imitent sa forme : une veille la nuit,
des pics matin et soir, la cuisine aux repas, un lave-linge certains soirs, le chauffe-eau la nuit.
"""

import numpy as np
import pandas as pd


def fabriquer(debut: str, fin: str, graine: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(graine)
    ts = pd.date_range(debut, fin, freq="min")
    n = len(ts)
    h = ts.hour + ts.minute / 60
    # Wh par minute pour chaque sous-compteur
    s1 = np.where(((h > 12) & (h < 13)) | ((h > 19.5) & (h < 20.5)), rng.uniform(15, 38, n), 0.0)
    s2 = rng.choice([0.0, 1.0, 2.0], n, p=[0.6, 0.3, 0.1])
    jours_lavage = rng.random(len(pd.unique(ts.date))) < 0.4
    lavage = np.isin(ts.normalize(), pd.to_datetime(pd.unique(ts.date))[jours_lavage]) & (h >= 19) & (h < 20.25)
    s2 = np.where(lavage, rng.uniform(20, 36, n), s2)
    s3 = np.where((h >= 22) | (h < 2) | ((h > 7) & (h < 8)), rng.uniform(15, 18, n), rng.choice([0.0, 1.0], n))
    reste_kw = 0.25 + 0.9 * np.exp(-((h - 8) ** 2) / 2) + 1.3 * np.exp(-((h - 20) ** 2) / 3) + rng.normal(0, 0.05, n)
    total_kw = np.clip(reste_kw, 0.08, None) + (s1 + s2 + s3) * 60 / 1000
    df = pd.DataFrame(
        {
            "ts": ts,
            "global_active_power": total_kw.round(3),
            "global_reactive_power": 0.1,
            "voltage": rng.normal(240, 2, n).round(2),
            "global_intensity": (total_kw * 4.2).round(1),
            "sub_metering_1": s1.round(0),
            "sub_metering_2": s2.round(0),
            "sub_metering_3": s3.round(0),
        }
    )
    trous = rng.random(n) < 0.01
    df.loc[trous, df.columns[1:]] = np.nan
    return df
