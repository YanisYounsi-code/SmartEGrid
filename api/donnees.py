"""Lecture et écriture dans PostgreSQL pour l'API (Yanis).

Chaque fonction ouvre une connexion, fait sa requête SQL et renvoie des dictionnaires
au format décidé dans la conception (api/exemples.json). api/main.py ne fait que les appeler.
Les valeurs sont toujours passées à part (:nom), jamais collées dans le SQL : pas d'injection possible.
"""

import time
from functools import lru_cache, wraps

import pandas as pd
from sqlalchemy import text

from db.connexion import engine
from optimiseur.recommandations import Tarif, recommander
from reglages import DEMO_DEBUT, DEMO_FIN

MESSAGES = {
    "pic": "Pic de {kw:.1f} kW pendant {duree} min.",
    "veille_anormale": "Consommation de veille anormale cette nuit ({kwh:.1f} kWh en trop).",
    "appareil_oublie": "Un appareil de cuisine semble allumé depuis {duree} min.",
    "derive": "Le chauffe-eau consomme de plus en plus ({kwh:.1f} kWh en trop).",
}


# Petit cache en mémoire : la base Neon est à Francfort, chaque requête coûte un aller-retour.
# Quand on change de page dans le dashboard, les mêmes questions reviennent en quelques secondes :
# on garde la réponse quelques secondes au lieu de redemander à la base.
_CACHE: dict = {}


def memo(secondes: float):
    """Garde le résultat d'une fonction `secondes` secondes, pour les mêmes arguments."""

    def decorateur(f):
        @wraps(f)
        def enveloppe(*args, **kwargs):
            def figer(v):  # une liste ne peut pas servir de clé : on la change en tuple
                return tuple(v) if isinstance(v, list) else v

            cle = (f.__name__, tuple(map(figer, args)), tuple(sorted((k, figer(v)) for k, v in kwargs.items())))
            trouve = _CACHE.get(cle)
            if trouve and time.monotonic() - trouve[0] < secondes:
                return trouve[1]
            resultat = f(*args, **kwargs)
            _CACHE[cle] = (time.monotonic(), resultat)
            return resultat

        return enveloppe

    return decorateur


def vider_cache() -> None:
    """Après une écriture (Appliquer, Refuser, Vue), les réponses gardées ne sont plus à jour."""
    _CACHE.clear()


def _iso(v):
    return None if v is None or pd.isna(v) else pd.Timestamp(v).isoformat()


def _maintenant(cx) -> pd.Timestamp:
    return pd.Timestamp(cx.execute(text("SELECT ts_simule FROM etat_simulation WHERE id = 1")).scalar())


@memo(2)
def etat() -> dict:
    with engine().connect() as cx:
        e = cx.execute(text("SELECT * FROM etat_simulation WHERE id = 1")).mappings().one()
    return {
        "ts_simule": _iso(e["ts_simule"]),
        "vitesse": e["vitesse"],
        "en_cours": e["en_cours"],
        "periode_demo": {"debut": _iso(DEMO_DEBUT), "fin": _iso(DEMO_FIN)},
    }


@memo(4)
def consommation(debut: str | None, fin: str | None, pas: str, scenario: str) -> dict:
    scenarios = ["reference", "optimise"] if scenario == "les_deux" else [scenario]
    with engine().connect() as cx:
        fin_ts = pd.Timestamp(fin) if fin else _maintenant(cx)
        debut_ts = pd.Timestamp(debut) if debut else fin_ts - pd.Timedelta(hours=24)
        if pas == "minute":
            sql = """SELECT scenario, ts, global_active_power AS puissance_kw,
                            global_active_power / 60 AS energie_kwh,
                            global_active_power / 60 * prix_a(ts) AS cout_eur
                     FROM mesures_live WHERE scenario = ANY(:sc) AND ts BETWEEN :a AND :b ORDER BY ts"""
        else:
            sql = """SELECT scenario, heure AS ts, puissance_moy_kw AS puissance_kw, energie_kwh, cout_eur
                     FROM v_conso_horaire WHERE scenario = ANY(:sc) AND heure BETWEEN :a AND :b ORDER BY heure"""
        lignes = cx.execute(text(sql), {"sc": scenarios, "a": debut_ts, "b": fin_ts}).mappings().all()
        hc = cx.execute(text("SELECT heure_debut, heure_fin FROM tarifs WHERE periode = 'HC'")).one()

    def periode(ts):
        h = ts.time()
        creuse = (hc[0] <= h < hc[1]) if hc[0] < hc[1] else (h >= hc[0] or h < hc[1])
        return "HC" if creuse else "HP"

    series = {s: [] for s in scenarios}
    for r in lignes:
        point = {
            "ts": _iso(r["ts"]),
            "puissance_kw": None if r["puissance_kw"] is None else round(float(r["puissance_kw"]), 3),
            "energie_kwh": None if r["energie_kwh"] is None else round(float(r["energie_kwh"]), 3),
            "cout_eur": None if r["cout_eur"] is None else round(float(r["cout_eur"]), 3),
            "periode": periode(r["ts"]),
        }
        if r["puissance_kw"] is None:
            point["manquant"] = True
        series[r["scenario"]].append(point)

    totaux = {
        s: {
            "energie_kwh": round(sum(p["energie_kwh"] or 0 for p in pts), 2),
            "cout_eur": round(sum(p["cout_eur"] or 0 for p in pts), 2),
        }
        for s, pts in series.items()
    }
    if len(scenarios) == 2:
        totaux["economie_eur"] = round(totaux["reference"]["cout_eur"] - totaux["optimise"]["cout_eur"], 2)
    return {"pas": pas, "unite": "kW", "series": series, "totaux": totaux}


@lru_cache
def seuil_pic_kw() -> float:
    """Seuil de « pic » : 95e centile des puissances horaires de l'historique (calculé une fois)."""
    with engine().connect() as cx:
        v = cx.execute(
            text("""SELECT percentile_cont(0.95) WITHIN GROUP (ORDER BY kw) FROM (
                      SELECT sum(energie_kwh) AS kw FROM dw.fait_consommation
                      WHERE scenario_id = 1 GROUP BY date_id, heure_id) h""")
        ).scalar()
    return round(float(v), 1) if v else 4.0


def _message(a, maintenant: pd.Timestamp) -> str:
    fin = pd.Timestamp(a["ts_fin"]) if a["ts_fin"] else maintenant  # en cours : jusqu'à maintenant
    duree = int((fin - pd.Timestamp(a["ts_debut"])).total_seconds() // 60)
    kwh = a["exces_kwh"] or 0
    return MESSAGES[a["type"]].format(duree=max(duree, 1), kwh=kwh, kw=kwh * 60 / max(duree, 1))


@memo(4)
def anomalies(depuis: str | None) -> dict:
    with engine().connect() as cx:
        maintenant = _maintenant(cx)
        depuis_ts = pd.Timestamp(depuis) if depuis else maintenant - pd.Timedelta(hours=24)
        lignes = (
            cx.execute(
                text("SELECT * FROM anomalies WHERE COALESCE(ts_fin, ts_debut) >= :d ORDER BY ts_debut DESC"),
                {"d": depuis_ts},
            )
            .mappings()
            .all()
        )
        seuil = seuil_pic_kw()
        pics = cx.execute(
            text("""SELECT ts_cible, valeur_kw FROM previsions
                    WHERE modele = 'gradient_boosting' AND valeur_kw > :s
                      AND cree_le = (SELECT max(cree_le) FROM previsions) ORDER BY ts_cible"""),
            {"s": seuil},
        ).all()
    return {
        "anomalies": [
            {
                "id": a["id"],
                "type": a["type"],
                "sous_compteur": a["sous_compteur"],
                "ts_debut": _iso(a["ts_debut"]),
                "ts_fin": _iso(a["ts_fin"]),
                "score": a["score"],
                "exces_kwh": a["exces_kwh"],
                "methode": a["methode"],
                "statut": a["statut"],
                "message": _message(a, maintenant),
            }
            for a in lignes
        ],
        "pics_prevus": [{"ts": _iso(t), "valeur_kw": round(v, 2), "seuil_kw": seuil} for t, v in pics],
    }


@memo(10)
def prevision() -> dict:
    with engine().connect() as cx:
        lignes = (
            cx.execute(
                text("""SELECT ts_cible, modele, valeur_kw, cree_le FROM previsions
                    WHERE cree_le = (SELECT max(cree_le) FROM previsions) ORDER BY ts_cible""")
            )
            .mappings()
            .all()
        )
    points: dict[str, dict] = {}
    for r in lignes:
        p = points.setdefault(_iso(r["ts_cible"]), {"ts": _iso(r["ts_cible"]), "modele_kw": None, "reference_kw": None})
        p["modele_kw" if r["modele"] == "gradient_boosting" else "reference_kw"] = round(r["valeur_kw"], 2)
    return {
        "cree_le": _iso(lignes[0]["cree_le"]) if lignes else None,
        "seuil_pic_kw": seuil_pic_kw(),
        "points": list(points.values()),
    }


def _tarif(cx, hc_debut: int | None, hc_fin: int | None) -> Tarif:
    lignes = {r["periode"]: r for r in cx.execute(text("SELECT * FROM tarifs")).mappings()}  # 1 seule requête
    prix = {p: r["prix_kwh"] for p, r in lignes.items()}
    hc = lignes["HC"]
    return Tarif(
        hc_debut=hc["heure_debut"].hour if hc_debut is None else hc_debut,
        hc_fin=hc["heure_fin"].hour if hc_fin is None else hc_fin,
        prix_hp=float(prix["HP"]),
        prix_hc=float(prix["HC"]),
    )


COLS_RECO = [
    "code", "titre", "explication", "effet_confort", "sous_compteur", "ts_debut", "ts_fin",
    "nouveau_debut", "energie_kwh", "gain_kwh", "gain_eur", "mode", "anomalie_id",
]  # fmt: skip


def _reco_json(r) -> dict:
    d = {k: r[k] for k in ["id", *COLS_RECO, "statut"]}
    for k in ("ts_debut", "ts_fin", "nouveau_debut"):
        d[k] = _iso(d[k])
    d["gain_eur"] = float(d["gain_eur"])
    return d


@memo(4)
def recommandations(statut: str | None, hc_debut: int | None, hc_fin: int | None, zones: list[int], mode: str) -> dict:
    """Pour statut=proposee : l'optimiseur recalcule tout de suite avec les réglages de la page.

    Les nouvelles recommandations sont enregistrées (elles ont alors un id, nécessaire pour
    Appliquer) ; une proposition qui n'est plus d'actualité passe en « expiree ».
    """
    with engine().begin() as cx:
        if statut in (None, "proposee"):
            maintenant = _maintenant(cx)
            minutes = pd.read_sql(
                text("""SELECT * FROM mesures_live WHERE scenario = 'reference'
                        AND ts > :a AND ts <= :b ORDER BY ts"""),
                cx,
                params={"a": maintenant - pd.Timedelta(hours=24), "b": maintenant},
            )
            ouvertes = [dict(a) for a in cx.execute(text("SELECT * FROM anomalies WHERE ts_fin IS NULL")).mappings()]
            tarif = _tarif(cx, hc_debut, hc_fin)
            calculees = recommander(minutes, ouvertes, tarif, maintenant, tuple(zones), mode)
            gardees = []
            for r in calculees:
                existante = cx.execute(
                    text("""SELECT id FROM recommandations WHERE code = :code
                            AND sous_compteur IS NOT DISTINCT FROM :sous_compteur
                            AND ts_debut BETWEEN :ts_debut - interval '30 minutes'
                                             AND :ts_debut + interval '30 minutes'"""),
                    r,
                ).scalar()
                if existante is None:
                    existante = cx.execute(
                        text(f"""INSERT INTO recommandations ({", ".join(COLS_RECO)}, creee_le)
                                 VALUES ({", ".join(":" + c for c in COLS_RECO)}, :maintenant) RETURNING id"""),
                        {**r, "maintenant": maintenant},
                    ).scalar()
                else:  # déjà connue : si elle avait expiré (zone décochée puis recochée), elle revient
                    cx.execute(
                        text("UPDATE recommandations SET statut = 'proposee' WHERE id = :id AND statut = 'expiree'"),
                        {"id": existante},
                    )
                gardees.append(existante)
            cx.execute(
                text(
                    "UPDATE recommandations SET statut = 'expiree' WHERE statut = 'proposee' AND NOT (id = ANY(:ids))"
                ),
                {"ids": gardees},
            )
            statut = "proposee"
        lignes = (
            cx.execute(
                text("SELECT * FROM recommandations WHERE statut = ANY(:s) ORDER BY gain_eur DESC, id"),
                {"s": ["appliquee", "refusee"] if statut == "traitees" else [statut]},
            )
            .mappings()
            .all()
        )
    return {"recommandations": [_reco_json(r) for r in lignes]}


class Introuvable(Exception):
    pass


class DejaTraitee(Exception):
    pass


def traiter(reco_id: int, decision: str) -> dict:
    """decision = 'appliquee' ou 'refusee'. Appliquer crée aussi l'action lue par le simulateur."""
    vider_cache()
    with engine().begin() as cx:  # begin() : tout ou rien, dans une seule transaction
        r = (
            cx.execute(text("SELECT * FROM recommandations WHERE id = :id FOR UPDATE"), {"id": reco_id})
            .mappings()
            .first()
        )
        if r is None:
            raise Introuvable(reco_id)
        if r["statut"] != "proposee":
            raise DejaTraitee(r["statut"])
        cx.execute(text("UPDATE recommandations SET statut = :s WHERE id = :id"), {"s": decision, "id": reco_id})
        reponse = {"recommandation": {"id": reco_id, "code": r["code"], "statut": decision}}
        if decision == "appliquee":
            type_ = "coupure" if r["code"] == "couper_oubli" else "decalage"
            action = (
                cx.execute(
                    text("""INSERT INTO actions
                          (recommandation_id, type, sous_compteur, debut, fin, nouveau_debut, origine)
                        VALUES (:rid, :type, :sc, :debut, :fin, :nouveau, :origine) RETURNING *"""),
                    {
                        "rid": reco_id,
                        "type": type_,
                        "sc": r["sous_compteur"],
                        "debut": r["ts_debut"],
                        "fin": r["ts_fin"],
                        "nouveau": r["nouveau_debut"] if type_ == "decalage" else None,
                        "origine": "auto" if r["mode"] == "auto" else "utilisateur",
                    },
                )
                .mappings()
                .one()
            )
            if r["anomalie_id"]:
                cx.execute(text("UPDATE anomalies SET statut = 'traitee' WHERE id = :id"), {"id": r["anomalie_id"]})
            reponse |= {
                "action": {
                    k: _iso(action[k]) if k in ("debut", "fin", "nouveau_debut") else action[k]
                    for k in ("id", "type", "sous_compteur", "debut", "fin", "nouveau_debut", "origine")
                },
                "gain_kwh": r["gain_kwh"],
                "gain_eur": float(r["gain_eur"]),
                "energie_decalee_kwh": r["energie_kwh"] if type_ == "decalage" else 0.0,
            }
    return reponse


def marquer_anomalie(anomalie_id: int, statut: str) -> None:
    vider_cache()
    with engine().begin() as cx:
        cx.execute(text("UPDATE anomalies SET statut = :s WHERE id = :id"), {"s": statut, "id": anomalie_id})
