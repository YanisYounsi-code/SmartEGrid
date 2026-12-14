# Reprendre SmartEGrid (équipes Spring 2027)

Ce document est écrit pour l'équipe qui reprend le projet. Il suppose que la démo tourne déjà
chez vous (voir le [README](../README.md)). Comptez une demi-journée pour tout lire et tout lancer.

## 1. Par où commencer

1. Installer, remplir la base, lancer `uv run python demo.py --nouvelle` et dérouler le scénario du README.
2. Lancer `uv run pytest` : tout doit être vert avant de toucher au code.
3. Lire dans cet ordre : `reglages.py`, `db/schema.sql`, `simulateur/rejeu.py` (le cœur), `ia/detection.py`,
   `optimiseur/recommandations.py`, `api/main.py`, `dashboard/pages/3_Optimiseur.py`.
4. Ouvrir http://localhost:8000/docs : chaque route de l'API s'essaie depuis le navigateur.

## 2. Comment le code est organisé

**Une idée par dossier, et la base au milieu.** Les briques ne s'importent presque pas entre elles :
elles écrivent et lisent des tables. On peut donc réécrire une brique sans toucher aux autres, tant que
les tables gardent leur forme.

| Brique | Écrit dans | Lit dans |
|---|---|---|
| `pipeline/nettoyage.py` | `mesures`, `dw.*` | le CSV |
| `simulateur/rejeu.py` | `mesures_live`, `etat_simulation`, `anomalies`, `previsions` | `mesures`, `actions` |
| `api/donnees.py` | `recommandations`, `actions`, statut des `anomalies` | tout |
| `dashboard/` | rien (passe par l'API) | l'API |

**Fonctions pures.** `ia/` et `optimiseur/` ne touchent pas à la base : elles reçoivent des DataFrames
pandas et renvoient des listes de dictionnaires. C'est ce qui les rend faciles à tester (voir
`tests/fabrique.py`, qui fabrique de fausses minutes au format UCI).

**Le contrat de l'API** est dans `api/exemples.json` : une réponse d'exemple par route. Le mode factice
de l'API les renvoie tels quels, et `tests/test_api.py` en vérifie les principales clés. Garder ce fichier à jour quand une route change.

**L'horloge.** Tout se passe en « heure simulée » (`etat_simulation.ts_simule`), jamais en heure réelle.
Les heures sont locales, sans fuseau (`TIMESTAMP`), comme dans le dataset.

## 3. Ajouter un détecteur d'anomalie

Exemple : détecter un lave-linge qui tourne en boucle.

1. **`ia/detection.py`, fonction `detecter()`** : ajouter un bloc numéroté sur le modèle des autres.
   `_evenements(masque, ts, duree_min, trou_max)` transforme un masque vrai/faux en épisodes (début, fin) ;
   `ajouter(type, sous_compteur, a, b, score, exces_kw)` enregistre l'épisode. Le seuil se calcule à
   l'entraînement : ajouter un champ à `Profil` et le remplir dans `entrainer()`, puis lancer une fois le
   simulateur avec `--reentrainer`. Placer le bloc **avant** les pics (les pics ignorent les minutes
   déjà expliquées).
2. **`db/schema.sql`** : ajouter le nouveau type aux contraintes `CHECK (type IN (...))` des tables
   `anomalies` et `mesures_live` (sinon l'insertion est refusée). Sur une base existante :
   `ALTER TABLE anomalies DROP CONSTRAINT …, ADD CONSTRAINT … CHECK (...)`.
3. **Le texte** : `MESSAGES` dans `api/donnees.py` et `TYPES_ANOMALIE` dans `dashboard/commun.py`.
4. **L'évaluer** : si le simulateur doit l'injecter, ajouter le type dans `simulateur/anomalies.py`, puis
   `uv run python -m ia.evaluation` donne précision et rappel.
5. **Un test** dans `tests/test_ia.py` : fabriquer des minutes avec l'anomalie, vérifier qu'elle est trouvée.

## 4. Ajouter une recommandation

1. **`optimiseur/recommandations.py`** : écrire une fonction
   `ma_reco(minutes, tarif, maintenant, mode) -> list[dict]`. Chaque dictionnaire a les clés listées dans
   `COLS_RECO` (`api/donnees.py`) : `code`, `titre`, `explication`, `effet_confort`, `sous_compteur`,
   `ts_debut`, `ts_fin`, `nouveau_debut` (pour un décalage), `energie_kwh`, `gain_kwh`, `gain_eur`,
   `mode`, `anomalie_id`. `Tarif` donne `prix(ts)`, `est_creuse(ts)` et `prochaine_creuse(ts)`.
2. L'appeler dans `recommander()`, sous la bonne condition de zone.
3. **`db/schema.sql`** : ajouter le `code` au `CHECK` de la table `recommandations`.
4. **L'effet d'« Appliquer »** : `api/donnees.py::traiter()` crée une action `decalage` ou `coupure`, que
   `simulateur/actions.py::appliquer_action()` sait rejouer. Un nouveau genre d'effet (baisser une
   consigne de 20 %, par exemple) demande un nouveau type d'action à ces deux endroits et dans le `CHECK`
   de `actions`.
5. **Un test** dans `tests/test_optimiseur.py`.

## 5. Ajouter une page au dashboard

Créer `dashboard/pages/4_Nom.py`. Commencer par `st.set_page_config(...)`, puis
`from commun import appeler, entete` et `entete("Titre")`. Les données viennent toujours de l'API
(`appeler("/route", param=valeur)`), jamais directement de la base. Ajouter le fichier à la liste
`PAGES` de `tests/test_dashboard.py`.

## 6. Limites connues de la V1

- **Une seule maison, une seule période.** La démo rejoue le 12 → 25/01/2009 d'un seul logement.
  Rien n'est prévu pour plusieurs logements ni plusieurs utilisateurs.
- **Anomalies injectées.** Le dataset n'a pas d'anomalies étiquetées ; on les fabrique
  (`simulateur/anomalies.py`). Les scores (rappel 0,94, précision 0,68) mesurent donc la détection
  d'anomalies *que nous avons inventées* ; sur de vraies pannes, il faudrait les revalider.
- **Fausses alertes.** Environ une alerte sur trois ne correspond à aucune anomalie injectée (souvent un
  vrai pic d'usage, four plus lave-linge par exemple).
- **Effets simplifiés.** « Appliquer » déplace ou retire l'énergie d'un sous-compteur ; il ne modélise pas
  la physique (température du ballon, confort réel).
- **Heures creuses fixes** dans le tarif (22 h → 6 h), modifiables seulement depuis la page Optimiseur.
- **Pas d'authentification** sur l'API : elle ne doit tourner qu'en local.
- **Neon gratuit** s'endort après 5 min sans requête : la première page met une ou deux secondes de plus.
- **Données de 2009** : profil de consommation d'une maison de l'époque (pas de voiture électrique, pas
  de panneaux solaires).

## 7. Dette technique (à rembourser en priorité)

- **Le tarif existe deux fois** : en SQL (`prix_a()` dans `db/schema.sql`) et en Python (`Tarif`). Les
  deux lisent la table `tarifs` mais calculent chacun de leur côté.
- **Les textes des anomalies existent deux fois** : `api/donnees.py` (`MESSAGES`) et
  `dashboard/commun.py` (`TYPES_ANOMALIE`).
- **Un GET qui écrit** : `GET /recommandations?statut=proposee` recalcule et enregistre les
  recommandations. C'est pratique (l'optimiseur tourne à la demande) mais pas « propre » en REST ;
  une route `POST /recommandations/calculer` serait plus claire.
- **Pas de migrations** : `schema.sql` efface et recrée tout. Pour faire évoluer une base sans perdre les
  données, passer à Alembic.
- **Cache simple** : `api/donnees.py::memo` garde les réponses quelques secondes, dans un seul processus.
  Avec plusieurs processus d'API, chacun aurait son cache (Redis ou en-têtes HTTP de cache sinon).
- **`simulateur/rejeu.py` fait beaucoup** (horloge, injection, actions, IA, écriture) : à découper si la
  boucle grossit.
- **Peu de tests du dashboard** : ils vérifient que chaque page s'affiche sans erreur et que « Appliquer »
  marche, pas le contenu des graphiques.

## 8. Pistes d'amélioration

Rapides (quelques jours) :
- Un détecteur par appareil (lave-linge en boucle, frigo qui ne s'arrête plus).
- Explication des alertes : afficher sur le graphique la zone anormale et la courbe « normale ».
- Export CSV ou PDF du bilan de la semaine (énergie, coût, économies).
- Comparer plusieurs tarifs (Base, Tempo) dans l'Optimiseur.

Moyennes (un mois) :
- Prévision probabiliste (intervalle de confiance) avec la régression quantile de
  `HistGradientBoostingRegressor` (`loss="quantile"`).
- Plusieurs logements : colonne `logement_id` partout, et d'autres jeux de données publics (REFIT, UK-DALE).
- Réentraînement automatique chaque nuit simulée, avec suivi de la dérive des modèles.
- Docker Compose pour lancer base, API et dashboard d'une commande sur n'importe quel PC.

Ambitieuses :
- Vraies mesures en temps réel (compteur Linky via son port TIC, ou prise connectée) via MQTT.
- Apprentissage par renforcement pour décider seul quand lancer le chauffe-eau.
- Application mobile avec notifications « appareil oublié ».

## 9. Qui contacter

Groupe 2.2 de la promo M1 2026 (voir le README). Le suivi de développement de la V1, étape par étape,
est dans l'historique Git : chaque commit commence par « Étape N : … ».
