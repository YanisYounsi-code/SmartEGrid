"""Mesurer la qualité de l'IA, pour le rapport (Melissa, Chahinaz).

Détection : on connaît les anomalies injectées, donc on compte
- précision = parmi les alertes levées, combien sont de vraies anomalies injectées ;
- rappel    = parmi les anomalies injectées, combien ont été retrouvées.
Une alerte « retrouve » une anomalie si leurs périodes se chevauchent.

Prévision : MAE (erreur moyenne absolue, en kW) du modèle contre la référence
« même heure la veille ». Le modèle n'est utile que s'il fait mieux.

Lancer : uv run python -m ia.evaluation   (lit la base, entraîne, évalue sur la période de démo)
"""

import pandas as pd


def anomalies_injectees(minutes: pd.DataFrame) -> list[dict]:
    """Retrouve les plages d'anomalies injectées à partir des étiquettes is_anomaly / type_anomalie.

    Une minute manquante au milieu d'une anomalie ne la coupe pas en deux (trou toléré : 10 min).
    """
    df = minutes[minutes["is_anomaly"]].sort_values("ts")
    sortie = []
    for ts, type_ in zip(df["ts"], df["type_anomalie"], strict=True):
        if sortie and sortie[-1]["type"] == type_ and ts - sortie[-1]["ts_fin"] <= pd.Timedelta(minutes=10):
            sortie[-1]["ts_fin"] = ts
        else:
            sortie.append({"type": type_, "ts_debut": ts, "ts_fin": ts})
    return sortie


def precision_rappel(vraies: list[dict], alertes: list[dict], fin_fenetre: pd.Timestamp) -> dict:
    def chevauche(a, b):
        fa = a["ts_fin"] if a["ts_fin"] is not None else fin_fenetre
        fb = b["ts_fin"] if b["ts_fin"] is not None else fin_fenetre
        return a["ts_debut"] <= fb and b["ts_debut"] <= fa

    justes = sum(any(chevauche(a, v) for v in vraies) for a in alertes)
    retrouvees = sum(any(chevauche(v, a) for a in alertes) for v in vraies)
    par_type = {}
    for t in sorted({v["type"] for v in vraies}):
        vt = [v for v in vraies if v["type"] == t]
        par_type[str(t)] = f"{sum(any(chevauche(v, a) for a in alertes if a['type'] == t) for v in vt)}/{len(vt)}"
    return {
        "alertes": len(alertes),
        "injectees": len(vraies),
        "precision": round(justes / len(alertes), 2) if alertes else None,
        "rappel": round(retrouvees / len(vraies), 2) if vraies else None,
        "retrouvees_par_type": par_type,
    }


def mae(vrai: pd.Series, prevu: pd.Series) -> float:
    ok = vrai.notna() & prevu.notna()
    return round(float((vrai[ok] - prevu[ok]).abs().mean()), 3)


def main() -> None:
    from sqlalchemy import text

    from db.connexion import engine
    from ia import detection, prevision
    from reglages import DEMO_DEBUT, DEMO_FIN, ENTRAINEMENT_DEBUT, ENTRAINEMENT_FIN, GRAINE
    from simulateur.anomalies import injecter

    with engine().connect() as cx:
        toutes = pd.read_sql(
            text("SELECT * FROM mesures WHERE ts BETWEEN :a AND :b ORDER BY ts"),
            cx,
            params={"a": ENTRAINEMENT_DEBUT, "b": DEMO_FIN},
        )
    train = toutes[toutes["ts"] <= ENTRAINEMENT_FIN]
    demo = injecter(toutes[(toutes["ts"] >= DEMO_DEBUT) & (toutes["ts"] <= DEMO_FIN)], GRAINE)
    vraies = anomalies_injectees(demo)

    print(f"Entraînement sur {len(train):_} minutes…".replace("_", " "))
    profil = detection.entrainer(train)
    for methode in ("zscore", "isolation_forest"):
        alertes = detection.detecter(demo, profil, methode=methode)
        print(f"Détection ({methode}) :", precision_rappel(vraies, alertes, DEMO_FIN))

    modele = prevision.entrainer(prevision.horaire(train))
    res = prevision.evaluer(modele, prevision.horaire(toutes[toutes["ts"] <= DEMO_FIN]), DEMO_DEBUT, DEMO_FIN)
    print(f"Prévision : MAE modèle {res['mae_modele']} kW, référence {res['mae_reference']} kW")


if __name__ == "__main__":
    main()
