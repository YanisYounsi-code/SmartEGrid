"""Optimiseur (Chahinaz, Mahdi), appelé à la volée par la page « Optimiseur » du dashboard.

Décision du 10/12 : pas de tâche de fond. La page envoie ses réglages (heures creuses,
zones qu'on accepte de décaler, mode), l'API appelle `recommander()` et renvoie le résultat.

Trois règles, solides plutôt que nombreuses :
- decaler_lavage   : un cycle de lave-linge / sèche-linge (buanderie) démarré en heures pleines
                     → le relancer au début des heures creuses ;
- chauffe_eau_nuit : le chauffe-eau a chauffé en heures pleines → le programmer la nuit ;
- couper_oubli     : un appareil de cuisine est oublié (anomalie en cours) → le couper.

Chaque recommandation dit quoi faire, pourquoi, l'effet sur le confort, et le gain en kWh et en €.
Toutes les fonctions sont PURES : elles reçoivent des DataFrames, renvoient des dictionnaires.
"""

from dataclasses import dataclass

import pandas as pd

WH_EN_KWH = 1 / 1000


@dataclass
class Tarif:
    hc_debut: int = 22  # heure de début des heures creuses
    hc_fin: int = 6  # heure de fin (la plage peut passer minuit)
    prix_hp: float = 0.2142  # €/kWh, Tarif Bleu EDF option HC, grille du 01/08/2026
    prix_hc: float = 0.1589

    def est_creuse(self, ts: pd.Timestamp) -> bool:
        h = ts.hour
        if self.hc_debut < self.hc_fin:
            return self.hc_debut <= h < self.hc_fin
        return h >= self.hc_debut or h < self.hc_fin

    def prix(self, ts: pd.Timestamp) -> float:
        return self.prix_hc if self.est_creuse(ts) else self.prix_hp

    def prochaine_creuse(self, ts: pd.Timestamp) -> pd.Timestamp:
        """Premier instant en heures creuses à partir de ts (début de la prochaine plage)."""
        t = ts.ceil("h")
        while not self.est_creuse(t):
            t += pd.Timedelta(hours=1)
        return t


def _cycles(serie: pd.Series, ts: pd.Series, seuil: float, duree_min: int) -> list[tuple[int, int]]:
    """Plages (début, fin) où la moyenne glissante sur 5 min dépasse `seuil` Wh/min."""
    actif = serie.rolling(5, min_periods=3, center=True).mean() > seuil
    bloc = (actif != actif.shift()).cumsum()
    sortie = []
    for _, g in actif[actif].groupby(bloc[actif]):
        if len(g) >= duree_min:
            sortie.append((g.index[0], g.index[-1]))
    return sortie


def _heure(ts: pd.Timestamp) -> str:
    return f"{ts.hour} h" if ts.minute == 0 else f"{ts.hour} h {ts.minute:02d}"


def decaler_lavage(minutes: pd.DataFrame, tarif: Tarif, maintenant: pd.Timestamp, mode: str = "conseil") -> list[dict]:
    """Cycles de la buanderie démarrés en heures pleines dans les 3 dernières heures."""
    df = minutes[(minutes["ts"] > maintenant - pd.Timedelta(hours=3)) & (minutes["ts"] <= maintenant)].reset_index(
        drop=True
    )
    sortie = []
    for a, b in _cycles(df["sub_metering_2"].fillna(0), df["ts"], seuil=8, duree_min=15):
        debut, fin = df.at[a, "ts"], df.at[b, "ts"] + pd.Timedelta(minutes=1)
        if tarif.est_creuse(debut):
            continue
        energie = float((df.loc[a:b, "sub_metering_2"] - 1).clip(lower=0).sum() * WH_EN_KWH)
        nouveau = tarif.prochaine_creuse(debut)
        attente = (nouveau - debut).total_seconds() / 3600
        gain = energie * (tarif.prix_hp - tarif.prix_hc)
        sortie.append(
            {
                "code": "decaler_lavage",
                "titre": f"Décaler le lave-linge à {_heure(nouveau)}",
                "explication": (
                    f"Un cycle a démarré à {_heure(debut)}, en heures pleines ({energie:.1f} kWh). "
                    f"Le relancer à {_heure(nouveau)}, en heures creuses, coûte moins cher."
                ),
                "effet_confort": f"Linge prêt environ {attente:.0f} h plus tard.",
                "sous_compteur": 2,
                "ts_debut": debut,
                "ts_fin": fin,
                "nouveau_debut": nouveau,
                "energie_kwh": round(energie, 2),
                "gain_kwh": 0.0,  # l'énergie est déplacée, pas économisée
                "gain_eur": round(gain, 2),
                "mode": mode,
                "anomalie_id": None,
            }
        )
    return sortie


def chauffe_eau_nuit(
    minutes: pd.DataFrame, tarif: Tarif, maintenant: pd.Timestamp, mode: str = "conseil"
) -> list[dict]:
    """Chauffes du chauffe-eau en heures pleines sur les 24 dernières heures (au moins 0,3 kWh)."""
    df = minutes[(minutes["ts"] > maintenant - pd.Timedelta(hours=24)) & (minutes["ts"] <= maintenant)].reset_index(
        drop=True
    )
    sortie = []
    for a, b in _cycles(df["sub_metering_3"].fillna(0), df["ts"], seuil=10, duree_min=20):
        debut, fin = df.at[a, "ts"], df.at[b, "ts"] + pd.Timedelta(minutes=1)
        if tarif.est_creuse(debut):
            continue
        energie = float((df.loc[a:b, "sub_metering_3"] - 1).clip(lower=0).sum() * WH_EN_KWH)
        if energie < 0.3:
            continue
        nouveau = tarif.prochaine_creuse(debut)  # début des heures creuses qui suivent cette chauffe
        sortie.append(
            {
                "code": "chauffe_eau_nuit",
                "titre": f"Programmer le chauffe-eau en heures creuses ({_heure(nouveau)})",
                "explication": (
                    f"Le chauffe-eau a chauffé de {_heure(debut)} à {_heure(fin)} en heures pleines "
                    f"({energie:.1f} kWh). En le programmant sur les heures creuses, l'eau chauffe la nuit."
                ),
                "effet_confort": "Aucun : le ballon garde l'eau chaude pour la journée.",
                "sous_compteur": 3,
                "ts_debut": debut,
                "ts_fin": fin,
                "nouveau_debut": nouveau,
                "energie_kwh": round(energie, 2),
                "gain_kwh": 0.0,
                "gain_eur": round(energie * (tarif.prix_hp - tarif.prix_hc), 2),
                "mode": mode,
                "anomalie_id": None,
            }
        )
    return sortie[-1:]  # la plus récente suffit : programmer le chauffe-eau une fois règle tout


def couper_oubli(anomalies: list[dict], minutes: pd.DataFrame, tarif: Tarif, maintenant: pd.Timestamp) -> list[dict]:
    """Appareils oubliés encore en marche : on propose de les couper (mode auto, règle simple)."""
    sortie = []
    for an in anomalies:
        if an["type"] != "appareil_oublie" or an.get("ts_fin") is not None:
            continue
        sc = an["sous_compteur"] or 1
        recent = minutes[(minutes["ts"] > maintenant - pd.Timedelta(minutes=15)) & (minutes["ts"] <= maintenant)]
        niveau = float(recent[f"sub_metering_{sc}"].mean()) if not recent.empty else 30.0
        energie = niveau * 60 * WH_EN_KWH  # ce qu'il consommerait encore pendant 1 h
        duree = int((maintenant - pd.Timestamp(an["ts_debut"])).total_seconds() // 60)
        sortie.append(
            {
                "code": "couper_oubli",
                "titre": "Couper l'appareil de cuisine oublié",
                "explication": (
                    f"La cuisine consomme fort sans arrêt depuis {duree} min (environ {niveau * 0.06:.1f} kW)."
                ),
                "effet_confort": "Aucun si l'appareil a bien été oublié.",
                "sous_compteur": sc,
                "ts_debut": maintenant,
                "ts_fin": maintenant + pd.Timedelta(hours=2),
                "nouveau_debut": None,
                "energie_kwh": round(energie, 2),
                "gain_kwh": round(energie, 2),
                "gain_eur": round(energie * tarif.prix(maintenant), 2),
                "mode": "auto",
                "anomalie_id": an.get("id"),
            }
        )
    return sortie


def recommander(
    minutes: pd.DataFrame,
    anomalies: list[dict],
    tarif: Tarif,
    maintenant: pd.Timestamp,
    zones: tuple[int, ...] = (1, 2, 3),
    mode: str = "conseil",
) -> list[dict]:
    """Toutes les recommandations pour les zones autorisées, la plus rentable d'abord."""
    recos = []
    if 2 in zones:
        recos += decaler_lavage(minutes, tarif, maintenant, mode)
    if 3 in zones:
        recos += chauffe_eau_nuit(minutes, tarif, maintenant, mode)
    # Couper un appareil oublié n'est pas un décalage : on le propose toujours, quelles que soient
    # les zones cochées (elles ne disent que ce qu'on accepte de DÉCALER).
    recos += couper_oubli(anomalies, minutes, tarif, maintenant)
    return sorted(recos, key=lambda r: r["gain_eur"], reverse=True)
