# SmartEGrid

Jumeau numérique énergétique avec IA : on rejoue la consommation réelle d'une maison
(dataset UCI, Sceaux, 2006-2010), on repère les anomalies, on prévoit les pics, on propose
des économies chiffrées, et on montre l'effet quand l'utilisateur clique « Appliquer ».

Projet M1, groupe 2.2. Rendu : dimanche 20 décembre 2026, 23 h 59.

## Installer (une fois)

1. Installer **uv** (il gère Python et les librairies) :
   - Windows (PowerShell) : `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
   - Mac / Linux : `curl -LsSf https://astral.sh/uv/install.sh | sh`
2. Cloner le dépôt puis, dans le dossier : `uv sync`
   (crée `.venv` et installe exactement les versions de `uv.lock`, les mêmes pour tout le monde).
3. Copier `.env.example` en `.env` et y coller l'adresse de la base Neon (demander à Yanis).
4. Mettre `household_power_consumption.txt` dans `data/` (non versionné, trop gros).

VS Code : installer les extensions **Python** et **Ruff**, et choisir l'interpréteur `.venv`.

## Lancer la démo (3 terminaux, dans le dossier du projet)

| Ordre | Quoi | Commande |
|---|---|---|
| 0 (une fois) | Remplir la base avec le CSV | `uv run python -m pipeline.nettoyage` |
| 1 | Simulateur : rejoue janvier 2009, injecte les anomalies, lance l'IA | `uv run python -m simulateur.rejeu --reinitialiser --avance "2009-01-15 21:40"` |
| 2 | API (doc interactive sur http://localhost:8000/docs) | `uv run fastapi run api/main.py` |
| 3 | Dashboard (s'ouvre dans le navigateur) | `uv run streamlit run dashboard/Accueil.py` |

- Au premier lancement, le simulateur entraîne l'IA sur 2007-2008 (environ une minute), puis garde
  les modèles dans `data/`. `--reentrainer` force un nouvel entraînement.
- `--avance` fait défiler vite jusqu'à une heure intéressante. Scénario de démo : le 15/01 vers 21 h 45,
  l'IA détecte un four oublié depuis 20 h 36 ; l'Optimiseur propose de le couper (Appliquer) et
  l'accueil montre l'économie.
- Ensuite, le simulateur continue en temps réel : 1 seconde = 1 minute simulée (`--vitesse 5` pour aller 5 fois plus vite).
- Ctrl+C arrête le simulateur ; relancé sans `--reinitialiser`, il reprend où il en était.
- `fastapi run` lance l'API sans rechargement automatique (stable pour la démo). Pour développer l'API,
  `uv run fastapi dev api/main.py` la relance à chaque sauvegarde.
- Sans `DATABASE_URL` dans `.env`, l'API passe en **mode factice** : elle renvoie les exemples de
  `api/exemples.json`. Pratique pour travailler sur le dashboard sans base.

## Autres commandes

| Quoi | Commande |
|---|---|
| Tests (24 tests, sans base) | `uv run pytest` |
| Test de bout en bout sur une base PostgreSQL de test | `DATABASE_URL_TEST=postgresql+psycopg://… uv run pytest tests/test_integration.py` |
| Mesurer l'IA (précision, rappel, MAE) pour le rapport | `uv run python -m ia.evaluation` |
| Mettre le code au propre | `uv run ruff format .` puis `uv run ruff check --fix .` |
| Créer les tables | `psql "$DATABASE_URL" -f db/schema.sql` puis `-f db/entrepot.sql` (déjà fait dans Neon) |

Ajouter une librairie : `uv add nom` (jamais `pip install`), puis commiter `pyproject.toml` et `uv.lock`.

## Comment les briques se parlent

```
CSV UCI ──pipeline/nettoyage.py──▶ mesures ──▶ entrepôt dw (étoile, pour les analyses)
                                      │
                         simulateur/rejeu.py (1 s = 1 min)
             injecte des anomalies, lit actions, écrit mesures_live (reference + optimise)
               ├─ toutes les 15 min : ia/detection.py ──▶ anomalies
               └─ toutes les heures : ia/prevision.py ──▶ previsions
                                      │
                 api/main.py (FastAPI) ── lit tout, et appelle optimiseur/recommandations.py
                                      │      avec les réglages de la page Optimiseur
                 dashboard/ (Streamlit) ── « Appliquer » ──▶ actions ──▶ le simulateur change la courbe
```

## Qui fait quoi

| Dossier | Rôle | Qui |
|---|---|---|
| `pipeline/` | Nettoyage du CSV → table `mesures` + Parquet | Mahdi |
| `db/schema.sql` | Les 8 tables de l'application, la fonction prix et la vue horaire | Mahdi |
| `db/entrepot.sql` | Entrepôt en étoile (schéma `dw`) pour les analyses et le rapport | Mahdi, Yanis |
| `simulateur/` | Rejeu minute par minute (`rejeu.py`), anomalies injectées (`anomalies.py`), effet des actions (`actions.py`) | Kamel (proposé) |
| `ia/` | Détection d'anomalies (`detection.py`), prévision 24 h (`prevision.py`), mesures de qualité (`evaluation.py`) | Melissa, Chahinaz |
| `optimiseur/` | Fonctions de calcul des recommandations (kWh et €), appelées par la page Optimiseur du dashboard | Chahinaz, Mahdi |
| `api/` | Routes FastAPI (`main.py`) et requêtes SQL (`donnees.py`) | Yanis |
| `dashboard/` | Pages Streamlit + Plotly, dont la page Optimiseur | Yanis |
| `tests/` | Tests pytest | tout le monde |

Réglages communs (période de démo, période d'entraînement, graine) : `reglages.py`.
Tarif : Tarif Bleu EDF option Heures Creuses, grille du 1er août 2026 (HP 0,2142 €/kWh, HC 0,1589 €/kWh, HC de 22 h à 6 h).

## Travailler à cinq avec Git

1. Toujours partir d'un `main` à jour : `git switch main` puis `git pull`.
2. Une branche par tâche : `git switch -c ia-detection` (nom court, sans accents).
3. Commits petits et fréquents, message clair : « detection : z-score sur la puissance ».
4. `git push`, puis une **pull request** sur GitHub. Quelqu'un relit, la CI (Ruff + pytest) doit être verte, puis on fusionne.
5. Jamais de `.env`, de CSV ou de Parquet dans Git (le `.gitignore` les bloque).

## Calendrier

| Date | Objectif |
|---|---|
| mer. 9/12 → jeu. 10/12 | Dépôt, API factice, entrepôt en étoile, base Neon |
| ven. 11/12 | Nettoyage du CSV, `mesures` et entrepôt chargés |
| 11 → 13/12 | Simulateur, pages du dashboard, début de l'IA |
| lun. 14/12 | API sur les vraies tables ; détection d'anomalies |
| 14 → 15/12 | Prévision 24 h et optimiseur |
| mer. 16/12 | Boucle complète avec « Appliquer » |
| **jeu. 17/12, 20 h** | **V1 fiable, testée et documentée (gel du code)** |
| **ven. 18/12** | **Hackathon : fusion avec les autres équipes du sujet** |
| 19 → 20/12 | Rapport et rendu (dim. 20/12, 23 h 59) |

Suivi détaillé, étape par étape : https://claude.ai/artifact/1m5s1tkTZ5T1LkZuAKnzNX.
