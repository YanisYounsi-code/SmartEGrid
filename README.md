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

## Lancer

| Quoi | Commande |
|---|---|
| API (http://localhost:8000/docs) | `uv run fastapi dev api/main.py` |
| Dashboard (2e terminal) | `uv run streamlit run dashboard/Accueil.py` |
| Tests | `uv run pytest` |
| Mettre le code au propre | `uv run ruff format .` puis `uv run ruff check --fix .` |
| Créer les tables | `psql "$DATABASE_URL" -f db/schema.sql` (ou coller le fichier dans l'éditeur SQL de Neon) |
| Créer l'entrepôt en étoile | `psql "$DATABASE_URL" -f db/entrepot.sql` |
| Remplir l'entrepôt | `SELECT dw.charger();` (après le chargement de `mesures`) |

Ajouter une librairie : `uv add nom` (jamais `pip install`), puis commiter `pyproject.toml` et `uv.lock`.

## Qui fait quoi

| Dossier | Rôle | Qui |
|---|---|---|
| `pipeline/` | Nettoyage du CSV → table `mesures` + Parquet | Mahdi |
| `db/schema.sql` | Les 8 tables de l'application, la fonction prix et la vue horaire | Mahdi |
| `db/entrepot.sql` | Entrepôt en étoile (schéma `dw`) pour les analyses et le rapport | Mahdi, Yanis |
| `simulateur/` | Rejeu minute par minute, anomalies injectées, actions appliquées | Kamel (proposé) |
| `ia/` | Détection d'anomalies et prévision 24 h | Melissa, Chahinaz |
| `optimiseur/` | Fonctions de calcul des recommandations (kWh et €), appelées par la page Optimiseur du dashboard | Chahinaz, Mahdi |
| `api/` | Routes FastAPI lues par le dashboard | Yanis |
| `dashboard/` | Pages Streamlit + Plotly, dont la page Optimiseur | Yanis |
| `tests/` | Tests pytest | tout le monde |

L'API renvoie pour l'instant les exemples de `api/exemples.json` : le dashboard se construit
sans attendre l'IA. Chaque route passera ensuite sur PostgreSQL sans changer son format.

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
