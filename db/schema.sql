-- SmartEGrid · schéma PostgreSQL 16 · version conception du 29/11/2026
-- Heures = heure locale du dataset UCI (Sceaux), sans fuseau : TIMESTAMP.
-- Unités : *_power en kW, voltage en V, intensity en A, sub_metering_* en Wh sur la minute.
-- Exécution : psql "$DATABASE_URL" -f db/schema.sql   (relançable : tout est recréé)

DROP VIEW  IF EXISTS v_conso_horaire;
DROP TABLE IF EXISTS actions, recommandations, previsions, anomalies,
                     tarifs, etat_simulation, mesures_live, mesures CASCADE;

-- 1. Historique nettoyé (rempli une fois par pipeline/nettoyage.py)
CREATE TABLE mesures (
    ts                     TIMESTAMP PRIMARY KEY,
    global_active_power    REAL,      -- NULL = minute manquante, jamais inventée
    global_reactive_power  REAL,
    voltage                REAL,
    global_intensity       REAL,
    sub_metering_1         REAL,      -- cuisine
    sub_metering_2         REAL,      -- buanderie
    sub_metering_3         REAL       -- chauffe-eau + climatisation
);

-- 2. Courbe rejouée par le simulateur, deux scénarios en parallèle
CREATE TABLE mesures_live (
    id                     BIGSERIAL PRIMARY KEY,
    scenario               TEXT NOT NULL CHECK (scenario IN ('reference', 'optimise')),
    ts                     TIMESTAMP NOT NULL,
    global_active_power    REAL,
    global_reactive_power  REAL,
    voltage                REAL,
    global_intensity       REAL,
    sub_metering_1         REAL,
    sub_metering_2         REAL,
    sub_metering_3         REAL,
    is_anomaly             BOOLEAN NOT NULL DEFAULT FALSE,
    type_anomalie          TEXT CHECK (type_anomalie IN ('pic', 'veille_anormale', 'appareil_oublie', 'derive')),
    recu_le                TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (scenario, ts)
);
CREATE INDEX idx_mesures_live_ts ON mesures_live (scenario, ts DESC);

-- 3. Horloge simulée (une seule ligne, id = 1)
CREATE TABLE etat_simulation (
    id                     SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    ts_simule              TIMESTAMP NOT NULL,
    vitesse                REAL NOT NULL DEFAULT 60,        -- minutes simulées par minute réelle
    graine                 INTEGER NOT NULL DEFAULT 42,
    en_cours               BOOLEAN NOT NULL DEFAULT FALSE,
    demarre_le             TIMESTAMPTZ
);

-- 4. Tarifs HP / HC (plage pouvant passer minuit : heure_debut > heure_fin)
CREATE TABLE tarifs (
    id                     SERIAL PRIMARY KEY,
    periode                TEXT NOT NULL CHECK (periode IN ('HP', 'HC')),
    heure_debut            TIME NOT NULL,
    heure_fin              TIME NOT NULL,
    prix_kwh               NUMERIC(6, 4) NOT NULL,
    source                 TEXT,
    releve_le              DATE
);

-- 5. Anomalies détectées par l'IA
CREATE TABLE anomalies (
    id                     SERIAL PRIMARY KEY,
    type                   TEXT NOT NULL CHECK (type IN ('pic', 'veille_anormale', 'appareil_oublie', 'derive')),
    sous_compteur          SMALLINT CHECK (sous_compteur BETWEEN 1 AND 3),   -- NULL = toute la maison
    ts_debut               TIMESTAMP NOT NULL,
    ts_fin                 TIMESTAMP,                                         -- NULL = toujours en cours
    score                  REAL,
    exces_kwh              REAL,
    methode                TEXT NOT NULL DEFAULT 'zscore' CHECK (methode IN ('zscore', 'isolation_forest')),
    statut                 TEXT NOT NULL DEFAULT 'nouvelle' CHECK (statut IN ('nouvelle', 'vue', 'traitee')),
    detectee_le            TIMESTAMP NOT NULL                                 -- heure simulée
);
CREATE INDEX idx_anomalies_debut ON anomalies (ts_debut DESC);

-- 6. Prévisions horaires des 24 h suivantes
CREATE TABLE previsions (
    id                     SERIAL PRIMARY KEY,
    ts_cible               TIMESTAMP NOT NULL,   -- début de l'heure prévue
    valeur_kw              REAL NOT NULL,        -- puissance moyenne prévue sur l'heure
    modele                 TEXT NOT NULL CHECK (modele IN ('reference', 'random_forest', 'gradient_boosting')),
    cree_le                TIMESTAMP NOT NULL,   -- heure simulée du calcul
    UNIQUE (ts_cible, modele, cree_le)
);

-- 7. Recommandations de l'optimiseur
CREATE TABLE recommandations (
    id                     SERIAL PRIMARY KEY,
    code                   TEXT NOT NULL CHECK (code IN ('decaler_lavage', 'chauffe_eau_nuit', 'couper_oubli')),
    titre                  TEXT NOT NULL,
    explication            TEXT NOT NULL,
    effet_confort          TEXT,
    sous_compteur          SMALLINT CHECK (sous_compteur BETWEEN 1 AND 3),
    ts_debut               TIMESTAMP NOT NULL,   -- plage concernée
    ts_fin                 TIMESTAMP NOT NULL,
    nouveau_debut          TIMESTAMP,            -- pour un décalage
    energie_kwh            REAL NOT NULL,        -- énergie déplacée ou évitée
    gain_kwh               REAL NOT NULL DEFAULT 0,
    gain_eur               NUMERIC(8, 2) NOT NULL,
    mode                   TEXT NOT NULL CHECK (mode IN ('conseil', 'auto')),
    statut                 TEXT NOT NULL DEFAULT 'proposee' CHECK (statut IN ('proposee', 'appliquee', 'refusee', 'expiree')),
    anomalie_id            INTEGER REFERENCES anomalies (id),
    creee_le               TIMESTAMP NOT NULL    -- heure simulée
);
CREATE INDEX idx_recos_statut ON recommandations (statut, creee_le DESC);

-- 8. Actions appliquées (lues par le simulateur à chaque tick)
CREATE TABLE actions (
    id                     SERIAL PRIMARY KEY,
    recommandation_id      INTEGER NOT NULL UNIQUE REFERENCES recommandations (id),
    type                   TEXT NOT NULL CHECK (type IN ('decalage', 'coupure')),
    sous_compteur          SMALLINT NOT NULL CHECK (sous_compteur BETWEEN 1 AND 3),
    debut                  TIMESTAMP NOT NULL,
    fin                    TIMESTAMP NOT NULL,
    nouveau_debut          TIMESTAMP,            -- obligatoire pour un décalage
    origine                TEXT NOT NULL CHECK (origine IN ('utilisateur', 'auto')),
    annulee                BOOLEAN NOT NULL DEFAULT FALSE,
    appliquee_le           TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (type <> 'decalage' OR nouveau_debut IS NOT NULL),
    CHECK (fin > debut)
);

-- Prix applicable à une heure donnée (gère la plage HC qui passe minuit)
CREATE OR REPLACE FUNCTION prix_a(t TIMESTAMP) RETURNS NUMERIC AS $$
    SELECT prix_kwh FROM tarifs
    WHERE (heure_debut < heure_fin AND t::time >= heure_debut AND t::time < heure_fin)
       OR (heure_debut > heure_fin AND (t::time >= heure_debut OR t::time < heure_fin))
    LIMIT 1;
$$ LANGUAGE sql STABLE;

-- Consommation et coût par heure et par scénario
CREATE VIEW v_conso_horaire AS
SELECT scenario,
       date_trunc('hour', ts)                                   AS heure,
       AVG(global_active_power)                                 AS puissance_moy_kw,
       SUM(global_active_power) / 60.0                          AS energie_kwh,
       SUM(global_active_power) / 60.0 * prix_a(date_trunc('hour', ts)) AS cout_eur,
       COUNT(global_active_power)                               AS minutes_mesurees
FROM mesures_live
GROUP BY scenario, date_trunc('hour', ts);

-- Tarif Bleu EDF, option Heures Creuses, prix TTC du kWh (grille du 1er août 2026, identique
-- pour toutes les puissances). Plage creuse : 8 h par jour ; 22 h - 6 h est la plage la plus courante.
INSERT INTO tarifs (periode, heure_debut, heure_fin, prix_kwh, source, releve_le) VALUES
    ('HC', '22:00', '06:00', 0.1589, 'Tarif Bleu EDF option HC, grille du 01/08/2026 (selectra.info)', '2026-12-14'),
    ('HP', '06:00', '22:00', 0.2142, 'Tarif Bleu EDF option HC, grille du 01/08/2026 (selectra.info)', '2026-12-14');

INSERT INTO etat_simulation (id, ts_simule) VALUES (1, '2009-01-12 00:00:00');
