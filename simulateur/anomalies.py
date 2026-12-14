"""Injection d'anomalies dans la période de démo (Kamel).

Le dataset réel n'a pas d'étiquettes « anomalie » : on en ajoute nous-mêmes, à des moments
connus. Ça sert deux fois : la démo montre des alertes, et on peut mesurer si l'IA les retrouve
(précision et rappel), puisqu'on sait exactement où elles sont.

Fonction PURE : elle reçoit les minutes et renvoie une copie modifiée, sans toucher à la base.
La graine fixe rend le résultat identique à chaque lancement.
"""

import numpy as np
import pandas as pd

KW_PAR_WH_MINUTE = 60 / 1000  # 1 Wh consommé en 1 minute = 0,06 kW de puissance moyenne


def _ajouter(df: pd.DataFrame, masque, kw: float | np.ndarray, sous_compteur: int | None, type_: str) -> None:
    """Ajoute une consommation (en kW) sur les minutes du masque, et l'étiquette."""
    df.loc[masque, "global_active_power"] += kw
    df.loc[masque, "global_intensity"] += np.asarray(kw) * 1000 / 230
    if sous_compteur:
        df.loc[masque, f"sub_metering_{sous_compteur}"] += np.asarray(kw) / KW_PAR_WH_MINUTE
    df.loc[masque, "is_anomaly"] = True
    df.loc[masque, "type_anomalie"] = type_


def injecter(minutes: pd.DataFrame, graine: int = 42, par_jour: float = 1.2) -> pd.DataFrame:
    """Renvoie une copie des minutes avec des anomalies ajoutées et étiquetées.

    En moyenne `par_jour` anomalies par jour, réparties entre 4 types :
    - pic             : +3 à +5 kW pendant 5 à 15 min, n'importe quand ;
    - veille_anormale : +0,8 à +1,2 kW toute la nuit (1 h - 5 h), comme un radiateur d'appoint oublié ;
    - appareil_oublie : four allumé (+2 kW sur la cuisine) pendant 70 à 150 min, après un repas ;
    - derive          : chauffe-eau qui consomme de plus en plus sur 6 h (résistance entartrée).
    Les minutes manquantes (NaN) restent manquantes : on n'invente pas de mesure.
    """
    rng = np.random.default_rng(graine)
    df = minutes.copy().reset_index(drop=True)
    df["is_anomaly"] = False
    df["type_anomalie"] = None
    jours = pd.to_datetime(pd.unique(df["ts"].dt.normalize()))
    nb = rng.poisson(par_jour * len(jours))
    types = rng.choice(["pic", "veille_anormale", "appareil_oublie", "derive"], nb, p=[0.4, 0.2, 0.25, 0.15])

    for type_ in types:
        jour = jours[rng.integers(len(jours))]
        if type_ == "pic":
            debut = jour + pd.Timedelta(minutes=int(rng.integers(6 * 60, 23 * 60)))
            fin = debut + pd.Timedelta(minutes=int(rng.integers(5, 16)))
            kw, sc = rng.uniform(3, 5), None
        elif type_ == "veille_anormale":
            debut, fin = jour + pd.Timedelta(hours=1), jour + pd.Timedelta(hours=5)
            kw, sc = rng.uniform(0.8, 1.2), None
        elif type_ == "appareil_oublie":
            debut = jour + pd.Timedelta(hours=float(rng.choice([13.5, 21.0])))
            fin = debut + pd.Timedelta(minutes=int(rng.integers(70, 151)))
            kw, sc = 2.0, 1
        else:  # derive : rampe de 0 à 1,2 kW sur 6 h
            debut = jour + pd.Timedelta(hours=int(rng.integers(8, 16)))
            fin = debut + pd.Timedelta(hours=6)
            kw, sc = None, 3

        masque = (df["ts"] >= debut) & (df["ts"] < fin) & df["global_active_power"].notna()
        if not masque.any() or df.loc[masque, "is_anomaly"].any():
            continue  # on ne superpose pas deux anomalies
        if kw is None:
            kw = np.linspace(0, 1.2, masque.sum())
        _ajouter(df, masque, kw, sc, type_)

    for col in ["global_active_power", "global_intensity", "sub_metering_1", "sub_metering_2", "sub_metering_3"]:
        df[col] = df[col].round(3)
    return df
