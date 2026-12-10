-- SmartEGrid · entrepôt de données (data warehouse) en étoile · PostgreSQL 16
-- À exécuter APRÈS db/schema.sql :  psql "$DATABASE_URL" -f db/entrepot.sql
-- Relançable : le schéma dw est recréé à chaque fois.
--
-- Idée : les tables de db/schema.sql servent à FAIRE TOURNER l'application (une ligne
-- par minute, écrite en direct). L'entrepôt sert à ANALYSER : une table de faits au
-- centre (les kWh consommés), entourée de dimensions qui disent QUAND, OÙ, À QUEL PRIX
-- et DANS QUEL SCÉNARIO. On le remplit avec : SELECT dw.charger();
--
-- Grain de la table de faits : 1 ligne = 1 heure × 1 zone de la maison × 1 scénario.
-- (≈ 34 000 heures × 4 zones ≈ 140 000 lignes pour tout l'historique : léger pour Neon.)

DROP SCHEMA IF EXISTS dw CASCADE;
CREATE SCHEMA dw;

-- ───────────── Dimensions ─────────────

-- QUAND (le jour) : une ligne par jour du dataset
CREATE TABLE dw.dim_date (
    date_id        INTEGER PRIMARY KEY,          -- 20090114 : lisible et triable
    jour           DATE NOT NULL UNIQUE,
    annee          SMALLINT NOT NULL,
    mois           SMALLINT NOT NULL,
    nom_mois       TEXT NOT NULL,
    jour_semaine   SMALLINT NOT NULL,            -- 1 = lundi … 7 = dimanche
    nom_jour       TEXT NOT NULL,
    est_weekend    BOOLEAN NOT NULL,
    saison         TEXT NOT NULL CHECK (saison IN ('hiver', 'printemps', 'été', 'automne'))
);

-- QUAND (l'heure) : 24 lignes
CREATE TABLE dw.dim_heure (
    heure_id       SMALLINT PRIMARY KEY CHECK (heure_id BETWEEN 0 AND 23),
    libelle        TEXT NOT NULL,                -- '19 h'
    tranche        TEXT NOT NULL CHECK (tranche IN ('nuit', 'matin', 'après-midi', 'soirée'))
);

-- OÙ : les zones mesurées de la maison (les 3 sous-compteurs + le reste)
CREATE TABLE dw.dim_appareil (
    appareil_id    SMALLINT PRIMARY KEY,         -- = numéro du sous-compteur, 4 = reste
    zone           TEXT NOT NULL,
    appareils      TEXT NOT NULL
);

-- À QUEL PRIX : une ligne par période tarifaire et par grille (historisée)
CREATE TABLE dw.dim_tarif (
    tarif_id       SERIAL PRIMARY KEY,
    periode        TEXT NOT NULL CHECK (periode IN ('HP', 'HC')),
    heure_debut    TIME NOT NULL,
    heure_fin      TIME NOT NULL,
    prix_kwh       NUMERIC(6, 4) NOT NULL,
    source         TEXT
);

-- DANS QUEL SCÉNARIO : l'historique réel, ou la démo avant / après recommandations
CREATE TABLE dw.dim_scenario (
    scenario_id    SMALLINT PRIMARY KEY,
    code           TEXT NOT NULL UNIQUE CHECK (code IN ('historique', 'reference', 'optimise')),
    description    TEXT NOT NULL
);

-- ───────────── Table de faits ─────────────

CREATE TABLE dw.fait_consommation (
    date_id           INTEGER  NOT NULL REFERENCES dw.dim_date,
    heure_id          SMALLINT NOT NULL REFERENCES dw.dim_heure,
    appareil_id       SMALLINT NOT NULL REFERENCES dw.dim_appareil,
    scenario_id       SMALLINT NOT NULL REFERENCES dw.dim_scenario,
    tarif_id          INTEGER  NOT NULL REFERENCES dw.dim_tarif,
    energie_kwh       REAL NOT NULL,             -- mesure additive : on peut la sommer
    puissance_max_kw  REAL,                      -- pic de la minute la plus forte
    minutes_mesurees  SMALLINT NOT NULL,         -- < 60 si des minutes manquent
    cout_eur          NUMERIC(10, 4) NOT NULL,   -- energie_kwh × prix de la période
    PRIMARY KEY (date_id, heure_id, appareil_id, scenario_id)
);
CREATE INDEX idx_fait_appareil ON dw.fait_consommation (appareil_id, scenario_id);

-- ───────────── Contenu fixe des petites dimensions ─────────────

INSERT INTO dw.dim_heure
SELECT h, h || ' h',
       CASE WHEN h < 6 THEN 'nuit' WHEN h < 12 THEN 'matin' WHEN h < 18 THEN 'après-midi' ELSE 'soirée' END
FROM generate_series(0, 23) AS h;

INSERT INTO dw.dim_appareil VALUES
    (1, 'Cuisine',                 'lave-vaisselle, four, micro-ondes'),
    (2, 'Buanderie',               'lave-linge, sèche-linge, réfrigérateur, éclairage'),
    (3, 'Chauffe-eau et clim',     'chauffe-eau électrique, climatisation'),
    (4, 'Reste de la maison',      'tout ce qui n''est pas sur un sous-compteur');

INSERT INTO dw.dim_scenario VALUES
    (1, 'historique', 'Mesures réelles de Sceaux, 2006-2010'),
    (2, 'reference',  'Démo rejouée par le simulateur, sans action'),
    (3, 'optimise',   'Démo rejouée avec les recommandations appliquées');

-- ───────────── Chargement (ELT : la base transforme elle-même) ─────────────

CREATE OR REPLACE FUNCTION dw.charger() RETURNS TEXT AS $$
DECLARE n_faits BIGINT;
BEGIN
    TRUNCATE dw.fait_consommation, dw.dim_date, dw.dim_tarif RESTART IDENTITY;

    -- 1. Tarifs : copie de la table opérationnelle
    INSERT INTO dw.dim_tarif (periode, heure_debut, heure_fin, prix_kwh, source)
    SELECT periode, heure_debut, heure_fin, prix_kwh, source FROM public.tarifs;

    -- 2. Calendrier : un jour par jour présent dans les mesures (historique + démo)
    INSERT INTO dw.dim_date
    SELECT to_char(j, 'YYYYMMDD')::int, j,
           extract(year FROM j), extract(month FROM j),
           (ARRAY['janvier','février','mars','avril','mai','juin','juillet','août',
                  'septembre','octobre','novembre','décembre'])[extract(month FROM j)],
           extract(isodow FROM j),
           (ARRAY['lundi','mardi','mercredi','jeudi','vendredi','samedi','dimanche'])[extract(isodow FROM j)],
           extract(isodow FROM j) >= 6,
           CASE WHEN extract(month FROM j) IN (12, 1, 2) THEN 'hiver'
                WHEN extract(month FROM j) IN (3, 4, 5)  THEN 'printemps'
                WHEN extract(month FROM j) IN (6, 7, 8)  THEN 'été' ELSE 'automne' END
    FROM (SELECT DISTINCT ts::date AS j FROM public.mesures
          UNION SELECT DISTINCT ts::date FROM public.mesures_live) AS jours;

    -- 3. Faits : on « dépivote » chaque minute en 4 zones (Wh sur la minute),
    --    puis on agrège par heure. Le reste = total − les 3 sous-compteurs.
    WITH minutes AS (
        SELECT 'historique'::text AS scenario, ts, global_active_power, sub_metering_1,
               sub_metering_2, sub_metering_3 FROM public.mesures
        UNION ALL
        SELECT scenario, ts, global_active_power, sub_metering_1,
               sub_metering_2, sub_metering_3 FROM public.mesures_live
    ),
    zones AS (
        SELECT m.scenario, m.ts, z.appareil_id, z.wh
        FROM minutes m
        CROSS JOIN LATERAL (VALUES
            (1::smallint, m.sub_metering_1),
            (2::smallint, m.sub_metering_2),
            (3::smallint, m.sub_metering_3),
            (4::smallint, greatest(m.global_active_power * 1000 / 60
                                   - m.sub_metering_1 - m.sub_metering_2 - m.sub_metering_3, 0))
        ) AS z (appareil_id, wh)
        WHERE z.wh IS NOT NULL                       -- minute manquante : on n'invente rien
    )
    INSERT INTO dw.fait_consommation
    SELECT to_char(z.ts, 'YYYYMMDD')::int,
           extract(hour FROM z.ts),
           z.appareil_id,
           s.scenario_id,
           t.tarif_id,
           sum(z.wh) / 1000,
           max(z.wh) * 60 / 1000,
           count(*),
           sum(z.wh) / 1000 * t.prix_kwh
    FROM zones z
    JOIN dw.dim_scenario s ON s.code = z.scenario
    JOIN dw.dim_tarif t
      ON (t.heure_debut < t.heure_fin AND date_trunc('hour', z.ts)::time >= t.heure_debut
                                      AND date_trunc('hour', z.ts)::time <  t.heure_fin)
      OR (t.heure_debut > t.heure_fin AND (date_trunc('hour', z.ts)::time >= t.heure_debut
                                       OR date_trunc('hour', z.ts)::time <  t.heure_fin))
    GROUP BY 1, 2, 3, 4, 5, t.prix_kwh;

    GET DIAGNOSTICS n_faits = ROW_COUNT;
    RETURN n_faits || ' lignes de faits chargées';
END;
$$ LANGUAGE plpgsql;

-- ───────────── Exemples de questions que l'étoile rend faciles ─────────────
-- Combien coûte chaque zone, en HP et en HC, l'hiver ?
--   SELECT a.zone, t.periode, round(sum(f.cout_eur), 2) AS euros
--   FROM dw.fait_consommation f
--   JOIN dw.dim_appareil a USING (appareil_id)
--   JOIN dw.dim_tarif    t USING (tarif_id)
--   JOIN dw.dim_date     d USING (date_id)
--   JOIN dw.dim_scenario s USING (scenario_id)
--   WHERE s.code = 'historique' AND d.saison = 'hiver'
--   GROUP BY a.zone, t.periode ORDER BY euros DESC;
--
-- À quelle heure la maison consomme-t-elle le plus, en semaine et le week-end ?
--   SELECT h.libelle, d.est_weekend, round(avg(f.energie_kwh)::numeric, 3) AS kwh_moyen
--   FROM dw.fait_consommation f JOIN dw.dim_heure h USING (heure_id) JOIN dw.dim_date d USING (date_id)
--   GROUP BY h.heure_id, h.libelle, d.est_weekend ORDER BY h.heure_id;
