# Contribuer à SmartEGrid

Règles courtes pour travailler à plusieurs sans se marcher dessus.

## Le cycle de travail

1. Partir d'un `main` à jour : `git switch main` puis `git pull`.
2. Une branche par tâche, nom court sans accents : `git switch -c detection-lave-linge`.
3. Petits commits, message clair au présent : « detection : lave-linge en boucle ».
4. Avant d'envoyer, en local :
   ```
   uv run ruff format .
   uv run ruff check --fix .
   uv run pytest
   ```
5. `git push -u origin detection-lave-linge`, puis une **pull request** sur GitHub.
   Quelqu'un d'autre relit ; la CI doit être verte ; puis on fusionne dans `main`.

## Les tests

- `uv run pytest` lance tous les tests en moins de 20 s, **sans base de données** : les tests forcent
  `DATABASE_URL` à vide (`tests/conftest.py`) pour ne jamais toucher à la vraie base.
- `tests/test_integration.py` déroule toute la boucle (nettoyage, simulateur, IA, optimiseur, Appliquer)
  sur une vraie base PostgreSQL. Il ne tourne que si `DATABASE_URL_TEST` est défini, et il **efface**
  cette base : utiliser une base vide prévue pour ça, jamais celle de la démo.
- Toute nouvelle fonction de `ia/` ou `optimiseur/` vient avec un test. `tests/fabrique.py` fabrique de
  fausses minutes au format UCI pour ça.

## Le style

- **Ruff** fait foi (lignes de 120 caractères maximum, imports triés). `ruff format` corrige tout seul.
- Code, noms et commentaires **en français**, comme le reste du projet.
- Valeurs SQL toujours passées en paramètres (`:nom`), jamais collées dans la requête.
- Une librairie en plus : `uv add nom`, puis commiter `pyproject.toml` **et** `uv.lock`.

## La CI (GitHub Actions)

`.github/workflows/ci.yml` tourne à chaque push et à chaque pull request : `uv sync --locked`,
`ruff check`, `ruff format --check`, puis `pytest -v` avec un PostgreSQL 16 lancé exprès (le test
d'intégration y tourne donc toujours). Une CI rouge bloque la fusion : lire le journal de l'étape en
échec sur l'onglet « Actions » du dépôt.

## Ce qui ne va jamais dans Git

`.env` (mot de passe de la base), le CSV et les fichiers Parquet de `data/`, les modèles entraînés
(`data/*.joblib`). Le `.gitignore` les bloque déjà ; ne pas le contourner.
