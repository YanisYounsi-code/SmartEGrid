"""Comparatif des choix de base de données (pourquoi ce schéma, ces index, PostgreSQL).

    DATABASE_URL=postgresql://…  uv run python -m analyses.comparatifs.base

À lancer sur une base REMPLIE (db/schema.sql + db/entrepot.sql + pipeline/nettoyage.py).
ATTENTION : le script crée et supprime des tables de test (préfixe bench_) ; il ne touche pas
aux tables de l'application, sauf mesures_live qu'il remplit avec la période de démo si elle est vide.
À lancer de préférence sur une base locale : sur Neon, le réseau ajoute ~30 ms à chaque mesure.

1. Remplissage : COPY contre INSERT ligne à ligne contre pandas.to_sql.
2. Index sur l'horodatage : aucun, B-tree (clé primaire, retenu), BRIN. Taille et temps.
3. Types des colonnes : REAL (retenu), DOUBLE PRECISION, NUMERIC. Taille de la table.
4. Analyse : étoile (dw) contre calcul direct sur les minutes, contre une table plate dénormalisée.
5. PostgreSQL contre SQLite pour les mêmes requêtes.
"""

import os
import sqlite3
import statistics
import time

import pandas as pd
import psycopg

from analyses.comparatifs.commun import ecrire, minutes

N_REP = 7


def _url() -> str:
    from dotenv import load_dotenv

    load_dotenv()
    return os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")


def _mediane_ms(cx, sql: str, params=None) -> float:
    temps = []
    for _ in range(N_REP):
        t0 = time.perf_counter()
        cx.execute(sql, params).fetchall()
        temps.append((time.perf_counter() - t0) * 1000)
    return round(statistics.median(temps[1:]), 2)  # la 1re sert à chauffer le cache


def _plan(cx, sql: str, params=None) -> tuple[str, float]:
    """Type de parcours choisi par PostgreSQL et temps d'exécution annoncé par EXPLAIN ANALYZE."""
    lignes = [r[0] for r in cx.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, params).fetchall()]
    noeuds = [s.strip().lstrip("-> ").split("  ")[0] for s in lignes if "Scan" in s]
    temps = next(float(s.split(":")[1].split("ms")[0]) for s in lignes if s.startswith("Execution Time"))
    return " / ".join(n.split(" on ")[0] for n in noeuds[:2]), round(temps, 2)


def _taille(cx, nom: str) -> float:
    return round(cx.execute("SELECT pg_total_relation_size(%s)", (nom,)).fetchone()[0] / 1e6, 1)


def remplissage(cx, df: pd.DataFrame) -> pd.DataFrame:
    echantillon = df.iloc[:50_000]
    lignes_py = list(echantillon.astype(object).where(echantillon.notna(), None).itertuples(index=False, name=None))
    cols = ", ".join(df.columns)
    res = []

    def table():
        cx.execute("DROP TABLE IF EXISTS bench_remplissage")
        cx.execute("CREATE TABLE bench_remplissage (LIKE mesures INCLUDING ALL)")

    table()
    t0 = time.perf_counter()
    with cx.cursor().copy(f"COPY bench_remplissage ({cols}) FROM STDIN") as copie:
        for ligne in lignes_py:
            copie.write_row(ligne)
    res.append(("COPY (retenu)", time.perf_counter() - t0))

    table()
    t0 = time.perf_counter()
    with cx.cursor() as cur:
        cur.executemany(f"INSERT INTO bench_remplissage ({cols}) VALUES ({', '.join(['%s'] * 8)})", lignes_py)
    res.append(("INSERT (executemany, par lots)", time.perf_counter() - t0))

    table()
    t0 = time.perf_counter()
    for ligne in lignes_py[:5_000]:  # trop lent pour 50 000 : on mesure 5 000 et on multiplie
        cx.execute(f"INSERT INTO bench_remplissage ({cols}) VALUES ({', '.join(['%s'] * 8)})", ligne)
    res.append(("INSERT une ligne à la fois", (time.perf_counter() - t0) * 10))
    cx.execute("DROP TABLE bench_remplissage")
    n = len(df)
    return pd.DataFrame(
        [
            {"methode": m, "lignes_par_seconde": int(50_000 / s), "estimation_2_millions_s": round(n / (50_000 / s))}
            for m, s in res
        ]
    )


REQUETES = {
    "Courbe minute d'une journée": (
        "SELECT ts, global_active_power FROM {t} WHERE ts BETWEEN %s AND %s ORDER BY ts",
        ("2009-01-14", "2009-01-14 23:59"),
    ),
    "Moyennes horaires sur 2 semaines": (
        "SELECT date_trunc('hour', ts), avg(global_active_power) FROM {t} WHERE ts BETWEEN %s AND %s GROUP BY 1",
        ("2009-01-12", "2009-01-25 23:59"),
    ),
    "Une minute précise": ("SELECT * FROM {t} WHERE ts = %s", ("2009-01-14 19:20",)),
}


def index_ts(cx) -> pd.DataFrame:
    cx.execute("DROP TABLE IF EXISTS bench_sans_index")
    cx.execute("CREATE TABLE bench_sans_index AS SELECT * FROM mesures ORDER BY ts")
    cx.execute("ANALYZE bench_sans_index")
    variantes = [("Aucun index", None), ("B-tree (clé primaire, retenu)", "btree"), ("BRIN", "brin")]
    lignes = []
    for nom, methode in variantes:
        cx.execute("DROP INDEX IF EXISTS bench_idx")
        taille_index = 0.0
        if methode:
            cx.execute(f"CREATE INDEX bench_idx ON bench_sans_index USING {methode} (ts)")
            cx.execute("ANALYZE bench_sans_index")
            taille_index = round(cx.execute("SELECT pg_relation_size('bench_idx')").fetchone()[0] / 1e6, 2)
        for q, (sql, p) in REQUETES.items():
            plan, t_exec = _plan(cx, sql.format(t="bench_sans_index"), p)
            lignes.append(
                {
                    "index": nom,
                    "taille_index_mo": taille_index,
                    "requete": q,
                    "plan": plan,
                    "execution_ms": t_exec,
                    "mediane_client_ms": _mediane_ms(cx, sql.format(t="bench_sans_index"), p),
                }
            )
    cx.execute("DROP TABLE bench_sans_index")
    return pd.DataFrame(lignes)


def types_colonnes(cx) -> pd.DataFrame:
    lignes = []
    for i, (nom, type_) in enumerate(
        [
            ("REAL, 4 octets (retenu)", "real"),
            ("DOUBLE PRECISION, 8 octets", "double precision"),
            ("NUMERIC(8,3)", "numeric(8,3)"),
        ]
    ):
        t = f"bench_types_{i}"  # un nom par essai : psycopg garde les plans préparés par texte de requête
        cols = ", ".join(
            f"{c}::{type_} AS {c}"
            for c in [
                "global_active_power",
                "global_reactive_power",
                "voltage",
                "global_intensity",
                "sub_metering_1",
                "sub_metering_2",
                "sub_metering_3",
            ]
        )
        cx.execute(f"DROP TABLE IF EXISTS {t}")
        cx.execute(f"CREATE TABLE {t} AS SELECT ts, {cols} FROM mesures")
        sql = f"SELECT date_trunc('month', ts), avg(global_active_power) FROM {t} GROUP BY 1"
        lignes.append(
            {"type": nom, "taille_table_mo": _taille(cx, t), "moyenne_mensuelle_4_ans_ms": _mediane_ms(cx, sql)}
        )
        cx.execute(f"DROP TABLE {t}")
    return pd.DataFrame(lignes)


ANALYSES = {
    "Coût par zone, HP/HC, l'hiver": {
        "etoile": """SELECT a.zone, t.periode, sum(f.cout_eur) FROM dw.fait_consommation f
                     JOIN dw.dim_appareil a USING (appareil_id) JOIN dw.dim_tarif t USING (tarif_id)
                     JOIN dw.dim_date d USING (date_id)
                     WHERE f.scenario_id = 1 AND d.saison = 'hiver' GROUP BY 1, 2""",
        "plate": """SELECT zone, periode, sum(cout_eur) FROM bench_plate
                    WHERE scenario = 'historique' AND saison = 'hiver' GROUP BY 1, 2""",
        "minutes": """SELECT z.zone, CASE WHEN extract(hour FROM m.ts) >= 22 OR extract(hour FROM m.ts) < 6
                             THEN 'HC' ELSE 'HP' END AS periode,
                             sum(z.wh) / 1000 * min(CASE WHEN extract(hour FROM m.ts) >= 22
                             OR extract(hour FROM m.ts) < 6 THEN 0.1589 ELSE 0.2142 END)
                      FROM mesures m CROSS JOIN LATERAL (VALUES ('Cuisine', m.sub_metering_1),
                           ('Buanderie', m.sub_metering_2), ('Chauffe-eau', m.sub_metering_3),
                           ('Reste', greatest(m.global_active_power * 1000 / 60 - m.sub_metering_1
                                              - m.sub_metering_2 - m.sub_metering_3, 0))) z (zone, wh)
                      WHERE extract(month FROM m.ts) IN (12, 1, 2) AND z.wh IS NOT NULL GROUP BY 1, 2""",
    },
    "Profil horaire semaine / week-end": {
        "etoile": """SELECT h.heure_id, d.est_weekend, avg(h.kwh) FROM (
                       SELECT date_id, heure_id, sum(energie_kwh) AS kwh FROM dw.fait_consommation
                       WHERE scenario_id = 1 GROUP BY 1, 2) h
                     JOIN dw.dim_date d USING (date_id) GROUP BY 1, 2""",
        "plate": """SELECT heure, est_weekend, avg(kwh) FROM (
                      SELECT jour, heure, est_weekend, sum(energie_kwh) AS kwh FROM bench_plate
                      WHERE scenario = 'historique' GROUP BY 1, 2, 3) h GROUP BY 1, 2""",
        "minutes": """SELECT extract(hour FROM ts), extract(isodow FROM ts) >= 6, avg(global_active_power)
                      FROM mesures GROUP BY 1, 2""",
    },
}


def etoile(cx) -> pd.DataFrame:
    cx.execute("DROP TABLE IF EXISTS bench_plate")
    cx.execute(
        """CREATE TABLE bench_plate AS
           SELECT d.jour, d.annee, d.mois, d.nom_mois, d.jour_semaine, d.nom_jour, d.est_weekend, d.saison,
                  h.heure_id AS heure, h.libelle, h.tranche, a.zone, a.appareils, t.periode, t.prix_kwh,
                  t.source, s.code AS scenario, s.description, f.energie_kwh, f.puissance_max_kw,
                  f.minutes_mesurees, f.cout_eur
           FROM dw.fait_consommation f JOIN dw.dim_date d USING (date_id) JOIN dw.dim_heure h USING (heure_id)
           JOIN dw.dim_appareil a USING (appareil_id) JOIN dw.dim_tarif t USING (tarif_id)
           JOIN dw.dim_scenario s USING (scenario_id)"""
    )
    cx.execute("ANALYZE bench_plate")
    taille_etoile = (
        float(
            cx.execute(
                "SELECT sum(pg_total_relation_size(c.oid)) FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'dw' AND c.relkind = 'r'"
            ).fetchone()[0]
        )
        / 1e6
    )
    lignes = [
        {
            "modele": "Taille sur disque (Mo)",
            "etoile": round(taille_etoile, 1),
            "plate": _taille(cx, "bench_plate"),
            "minutes": _taille(cx, "mesures"),
        }
    ]
    for nom, sqls in ANALYSES.items():
        lignes.append({"modele": nom + " (ms)", **{k: _mediane_ms(cx, v) for k, v in sqls.items()}})
    cx.execute("DROP TABLE bench_plate")
    return pd.DataFrame(lignes).rename(
        columns={
            "modele": "mesure",
            "etoile": "etoile_dw_(retenu)",
            "plate": "table_plate_denormalisee",
            "minutes": "calcul_direct_sur_les_minutes",
        }
    )


def vue_horaire(cx) -> pd.DataFrame:
    """La vue v_conso_horaire appelle prix_a() une fois par heure : est-ce un problème ?"""
    if cx.execute("SELECT count(*) FROM mesures_live").fetchone()[0] == 0:
        cx.execute(
            """INSERT INTO mesures_live (scenario, ts, global_active_power, global_reactive_power, voltage,
                                         global_intensity, sub_metering_1, sub_metering_2, sub_metering_3)
               SELECT s, ts, global_active_power, global_reactive_power, voltage, global_intensity,
                      sub_metering_1, sub_metering_2, sub_metering_3
               FROM mesures, unnest(ARRAY['reference', 'optimise']) s
               WHERE ts BETWEEN '2009-01-12' AND '2009-01-25 23:59'"""
        )
        cx.execute("ANALYZE mesures_live")
    sql = "SELECT * FROM v_conso_horaire WHERE scenario = ANY(%s) AND heure BETWEEN %s AND %s ORDER BY heure"
    p = (["reference", "optimise"], "2009-01-12", "2009-01-25 23:00")
    minute = """SELECT scenario, ts, global_active_power, global_active_power / 60 * prix_a(ts)
                FROM mesures_live WHERE scenario = ANY(%s) AND ts BETWEEN %s AND %s ORDER BY ts"""
    pm = (["reference", "optimise"], "2009-01-14", "2009-01-14 23:59")
    # Piste : filtrer sur ts (et non sur date_trunc(ts), qui empêche l'index) et calculer le prix
    # par un CASE au lieu d'appeler prix_a() pour chaque heure.
    direct = """SELECT scenario, date_trunc('hour', ts) AS heure, avg(global_active_power),
                       sum(global_active_power) / 60,
                       sum(global_active_power) / 60 * CASE WHEN extract(hour FROM date_trunc('hour', ts)) >= 22
                         OR extract(hour FROM date_trunc('hour', ts)) < 6 THEN 0.1589 ELSE 0.2142 END,
                       count(global_active_power)
                FROM mesures_live WHERE scenario = ANY(%s) AND ts >= %s AND ts < %s GROUP BY 1, 2 ORDER BY 2"""
    pd_ = (["reference", "optimise"], "2009-01-12", "2009-01-26")
    return pd.DataFrame(
        [
            {
                "requete_api": "GET /consommation pas=heure, 2 semaines, 2 scénarios (vue actuelle)",
                "lignes": 672,
                "mediane_ms": _mediane_ms(cx, sql, p),
            },
            {
                "requete_api": "Même résultat, filtre sur ts + prix en CASE (piste)",
                "lignes": 672,
                "mediane_ms": _mediane_ms(cx, direct, pd_),
            },
            {
                "requete_api": "GET /consommation pas=minute, 24 h, 2 scénarios",
                "lignes": 2880,
                "mediane_ms": _mediane_ms(cx, minute, pm),
            },
        ]
    )


def sqlite(cx) -> pd.DataFrame:
    df = minutes()
    df["ts"] = df["ts"].dt.strftime("%Y-%m-%d %H:%M:%S")
    lite = sqlite3.connect(":memory:")
    df.to_sql("mesures", lite, index=False)
    lite.execute("CREATE UNIQUE INDEX i ON mesures (ts)")
    lignes = []
    for q, (sql, p) in REQUETES.items():
        sql_lite = sql.format(t="mesures").replace("%s", "?").replace("date_trunc('hour', ts)", "substr(ts, 1, 13)")
        t = []
        for _ in range(N_REP):
            t0 = time.perf_counter()
            lite.execute(sql_lite, p).fetchall()
            t.append((time.perf_counter() - t0) * 1000)
        lignes.append(
            {
                "requete": q,
                "postgresql_ms": _mediane_ms(cx, sql.format(t="mesures"), p),
                "sqlite_memoire_ms": round(statistics.median(t[1:]), 2),
            }
        )
    return pd.DataFrame(lignes)


def main() -> None:
    with psycopg.connect(_url(), autocommit=True) as cx:
        print(cx.execute("SELECT version()").fetchone()[0])
        if os.getenv("BENCH_PARTIES") != "suite":
            ecrire(index_ts(cx), "base_index_ts")
            ecrire(types_colonnes(cx), "base_types")
        ecrire(etoile(cx), "base_etoile")
        ecrire(vue_horaire(cx), "base_vue_horaire")
        ecrire(sqlite(cx), "base_sqlite")
        ecrire(remplissage(cx, minutes()), "base_remplissage")


if __name__ == "__main__":
    main()
