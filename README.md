# SmartEGrid

Jumeau numérique énergétique avec IA. On rejoue minute par minute la consommation réelle d'une
maison (dataset UCI, Sceaux, 2006-2010). Sur cette base, l'application :

- repère les anomalies (pic, veille anormale, appareil oublié, dérive du chauffe-eau) ;
- prévoit la consommation des 24 h suivantes ;
- propose des économies chiffrées en kWh et en € (tarif EDF Heures Creuses réel) ;
- montre sur la courbe l'effet d'une recommandation quand on clique « Appliquer ».

Projet M1 ECE, groupe 2.2 (Yanis Younsi, Mahdi Dahmani, Melissa Ben Abderrahmane, Chahinaz Benmamar,
Kamel Lamraoui), encadrant Mark Gray, superviseur technique Dr. Nabil Ouail. Version V1, décembre 2026.

**Vous reprenez le projet ?** Lisez ensuite [docs/REPRISE.md](docs/REPRISE.md) (organisation du code,
comment l'étendre, limites connues, pistes) et [CONTRIBUTING.md](CONTRIBUTING.md) (règles de travail).

## Sommaire

1. [Installer sous Windows, pas à pas](#1-installer-sous-windows-pas-à-pas)
2. [Préparer la base de données](#2-préparer-la-base-de-données-une-fois)
3. [Lancer la démo](#3-lancer-la-démo)
4. [Architecture](#4-architecture)
5. [Commandes utiles](#5-commandes-utiles)
6. [Résultats de la V1](#6-résultats-de-la-v1)

## 1. Installer sous Windows, pas à pas

Toutes les commandes se tapent dans **PowerShell** (menu Démarrer, « PowerShell »). Sous Mac ou Linux,
les commandes sont les mêmes sauf l'installation de uv et la copie du fichier `.env` (indiquées à côté).

1. **Git** : installer « Git for Windows » depuis https://git-scm.com/download/win (options par défaut).
2. **uv** (il installe Python 3.12 et toutes les librairies, aux versions exactes du projet) :
   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```
   Fermer puis rouvrir PowerShell pour que la commande `uv` soit reconnue.
   (Mac / Linux : `curl -LsSf https://astral.sh/uv/install.sh | sh`.)
3. **Récupérer le code** :
   ```powershell
   git clone https://github.com/YanisYounsi-code/SmartEGrid.git
   cd SmartEGrid
   uv sync
   ```
   `uv sync` crée le dossier `.venv` et installe ce qui est écrit dans `uv.lock`. Pas besoin
   d'installer Python à part, ni de faire `pip install`.
4. **Fichier de configuration** :
   ```powershell
   copy .env.example .env
   notepad .env
   ```
   (Mac / Linux : `cp .env.example .env`.) Dans `.env`, remplacer `DATABASE_URL` par l'adresse de
   votre base PostgreSQL (voir étape 2). Ce fichier contient un mot de passe : il n'est **jamais**
   envoyé sur GitHub (`.gitignore` le bloque).
5. **Les données** : télécharger « Individual Household Electric Power Consumption » sur
   https://archive.ics.uci.edu/dataset/235/individual+household+electric+power+consumption,
   dézipper, et mettre `household_power_consumption.txt` (environ 130 Mo) dans le dossier `data/`.
6. **Éditeur (conseillé)** : VS Code avec les extensions **Python** et **Ruff**. Choisir l'interpréteur
   `.venv` (Ctrl+Maj+P, « Python: Select Interpreter »).

Vérification rapide, sans base de données : `uv run pytest` doit afficher des tests verts.

## 2. Préparer la base de données (une fois)

La V1 utilise **PostgreSQL**. Le plus simple et gratuit : [Neon](https://neon.tech) (créer un projet,
région Europe, puis « Connect » et copier la *connection string* dans `.env`). Un PostgreSQL 16 ou 17
installé sur le PC marche aussi.

```powershell
uv run python -m db.creer --oui          # crée les tables (ATTENTION : efface celles qui existent)
uv run python -m pipeline.nettoyage      # lit le CSV, nettoie, remplit la base et l'entrepôt (quelques minutes)
```

Le nettoyage écrit aussi `data/mesures.parquet`, une copie rapide à relire pour les analyses.

## 3. Lancer la démo

### En une commande

```powershell
uv run python demo.py --nouvelle
```

Cela lance l'API, le simulateur et le dashboard ensemble, puis ouvre le navigateur sur
http://localhost:8501. `--nouvelle` repart du 12/01/2009 et avance vite jusqu'au 15/01 à 21 h 40,
juste avant le moment clé du scénario. Sans `--nouvelle`, la démo reprend là où elle s'était arrêtée.
**Ctrl+C** arrête tout.

Au tout premier lancement, le simulateur entraîne l'IA sur 2007-2008 (une à deux minutes), puis garde
les modèles dans `data/`.

### Le scénario de démo (5 minutes)

1. **Accueil** : la consommation des dernières 24 h, le coût, et l'économie déjà réalisée.
2. Vers 21 h 45 simulées, page **Alertes** : « Appareil oublié · Cuisine, allumé depuis 70 min ».
   L'IA l'a trouvé sans qu'on lui dise où regarder.
3. Page **Optimiseur** : « Couper l'appareil de cuisine oublié » (environ 0,45 €), et « Programmer le
   chauffe-eau en heures creuses ». Régler les heures creuses et les zones dans la barre de gauche.
4. Cliquer **Appliquer** sur « Couper », puis revenir sur l'**Accueil** : la courbe « optimisée » se
   sépare de la courbe de référence et l'économie augmente.
5. Page **Prévisions** : les 24 h à venir, modèle IA contre « même heure la veille ».

### En trois terminaux (pour développer)

Chaque brique dans son propre terminal : les messages d'erreur sont plus lisibles.

| Ordre | Quoi | Commande |
|---|---|---|
| 1 | Simulateur : rejoue janvier 2009, injecte des anomalies, lance l'IA | `uv run python -m simulateur.rejeu --reinitialiser --avance "2009-01-15 21:40"` |
| 2 | API (doc interactive sur http://localhost:8000/docs) | `uv run fastapi run api/main.py` |
| 3 | Dashboard (s'ouvre dans le navigateur) | `uv run streamlit run dashboard/Accueil.py` |

- Le simulateur avance d'1 minute simulée par seconde (`--vitesse 5` pour 5 fois plus vite).
  Relancé sans `--reinitialiser`, il reprend où il en était. `--reentrainer` force un nouvel entraînement.
- `uv run fastapi dev api/main.py` relance l'API à chaque sauvegarde (pratique pour coder,
  moins stable en démo).
- **Mode factice** : sans `DATABASE_URL` dans `.env`, l'API renvoie les exemples de
  `api/exemples.json`. On peut ainsi travailler sur le dashboard sans base ni simulateur.

## 4. Architecture

Tout est en Python, dans un seul dépôt. Cinq briques indépendantes qui ne se parlent qu'à travers
la base PostgreSQL (et l'API pour le dashboard) :

```
 CSV UCI ──pipeline/nettoyage.py──▶ table mesures ──▶ entrepôt dw (schéma en étoile, analyses)
                                         │
                         simulateur/rejeu.py (1 s réelle = 1 min simulée)
           injecte des anomalies, applique les actions, écrit mesures_live (reference + optimise)
             ├─ toutes les 15 min : ia/detection.py ──▶ table anomalies
             └─ toutes les heures : ia/prevision.py ──▶ table previsions
                                         │
              api/main.py (FastAPI) : lit les tables ; appelle optimiseur/recommandations.py
                                         │            avec les réglages de la page Optimiseur
              dashboard/ (Streamlit + Plotly) ── « Appliquer » ──▶ table actions
                                         │
                       le simulateur relit actions et redessine la courbe « optimisée »
```

| Dossier | Rôle |
|---|---|
| `reglages.py` | Réglages communs : période de démo (12 → 25/01/2009), période d'entraînement (2007-2008), graine 42, noms des zones |
| `db/` | `schema.sql` (8 tables de l'application, fonction `prix_a`, vue horaire), `entrepot.sql` (schéma `dw` en étoile), `connexion.py`, `creer.py` |
| `pipeline/` | Nettoyage du CSV (trous, valeurs aberrantes), Parquet, chargement de la base et de l'entrepôt |
| `simulateur/` | `rejeu.py` (horloge et boucle), `anomalies.py` (anomalies injectées), `actions.py` (effet d'« Appliquer ») |
| `ia/` | `detection.py` (règles statistiques et z-score, Isolation Forest en option), `prevision.py` (gradient boosting), `evaluation.py` (précision, rappel, MAE) |
| `optimiseur/` | Fonctions pures qui calculent les recommandations (kWh, €, confort) |
| `api/` | `main.py` (routes FastAPI, mode factice), `donnees.py` (SQL), `exemples.json` (contrat de l'API) |
| `dashboard/` | `Accueil.py` et `pages/` (Alertes, Prévisions, Optimiseur), `commun.py` (appels à l'API, cache) |
| `tests/` | Tests pytest, dont un test de bout en bout sur une vraie base |
| `demo.py` | Lance les trois programmes d'un coup |

**Le modèle de données.** `mesures` = l'historique nettoyé (2 millions de minutes). `mesures_live` =
ce que « voit » la maison pendant la démo, en deux scénarios : `reference` (ce qui s'est passé, avec
les anomalies injectées) et `optimise` (après les actions appliquées). Les tables `anomalies`,
`previsions`, `recommandations` et `actions` gardent tout l'historique de la démo. L'entrepôt `dw`
(fait `fait_consommation` au grain heure × zone × scénario, dimensions date, heure, appareil, tarif,
scénario) sert aux analyses et aux graphiques du rapport.

**Choix techniques et pourquoi** : FastAPI (doc automatique, validation des paramètres), Streamlit
(dashboard en Python, sans front-end à maintenir), scikit-learn (modèles simples, rapides, expliquables),
PostgreSQL (une seule base pour l'application et l'entrepôt), uv (même environnement chez tout le monde).
Écartés pour rester simples : MQTT, Docker, React, Power BI.

## 5. Commandes utiles

| Quoi | Commande |
|---|---|
| Tous les tests (sans base, moins de 20 s) | `uv run pytest` |
| Test de bout en bout sur une base PostgreSQL de test (vide, elle sera effacée) | `$env:DATABASE_URL_TEST="postgresql+psycopg://…"; uv run pytest tests/test_integration.py` |
| Mesurer l'IA sur la base (précision, rappel, MAE) | `uv run python -m ia.evaluation` |
| Figure « conso par heure et par saison » (entrepôt) | `uv run python -m analyses.figure_saisons` |
| Bilan avant / après sur la période simulée | `uv run python -m analyses.bilan` |
| Relancer un modèle testé, par exemple Random Forest (liste : `ia/modeles_testes/README.md`) | `uv run python -m ia.modeles_testes.prevision.random_forest` |
| Comparatifs des choix techniques (voir `docs/COMPARATIFS.md`) | `uv run python -m analyses.comparatifs.prevision` (idem `.detection`, `.nettoyage`, `.optimiseur`, `.base`, `.api_dashboard`) |
| Mettre le code au propre | `uv run ruff format .` puis `uv run ruff check --fix .` |
| Ajouter une librairie | `uv add nom` (jamais `pip install`), puis commiter `pyproject.toml` et `uv.lock` |
| Recréer les tables | `uv run python -m db.creer --oui` (efface tout) |

## 6. Résultats de la V1

Mesurés sur les vraies données (démo du 12 au 25/01/2009, modèles entraînés sur 2007-2008) :

| Brique | Résultat |
|---|---|
| Détection (z-score et règles) | rappel 0,94, précision 0,68 sur les anomalies injectées |
| Détection (Isolation Forest) | rappel 0,71, précision 0,72 |
| Prévision 24 h (gradient boosting) | erreur moyenne 0,555 kW, contre 0,75 kW pour « même heure la veille » |
| Scénario du four oublié | détecté 1 h 10 après l'allumage ; « Couper » économise environ 1,5 kWh |

Tarif : Tarif Bleu EDF option Heures Creuses, grille du 1er août 2026 (HP 0,2142 €/kWh,
HC 0,1589 €/kWh, heures creuses de 22 h à 6 h).
