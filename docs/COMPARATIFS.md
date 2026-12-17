# Nos choix, comparés et mesurés

Ce document montre, pour chaque brique de SmartEGrid, les options que nous avons essayées, les
résultats chiffrés et la raison du choix final. Tous les chiffres viennent des scripts du dossier
`analyses/comparatifs/`, lancés sur le vrai jeu de données UCI (2 075 259 minutes, 2006-2010).
Les tableaux bruts sont dans `docs/comparatifs/*.csv` (ils s'ouvrent dans Excel).

Le code de chaque modèle testé est aussi dans son propre fichier, exécutable seul :
`ia/modeles_testes/` (liste et commandes dans `ia/modeles_testes/README.md`).

Pour tout relancer (environ 5 minutes) :

```bash
uv run python -m pipeline.nettoyage --sans-base      # produit data/mesures.parquet si besoin
uv run python -m analyses.comparatifs.nettoyage
uv run python -m analyses.comparatifs.prevision
uv run python -m analyses.comparatifs.detection
uv run python -m analyses.comparatifs.optimiseur
# Les deux suivants ont besoin d'une base remplie (DATABASE_URL). De préférence une base locale :
# sur Neon, le réseau ajoute environ 30 ms à chaque mesure et cache les différences.
uv run python -m analyses.comparatifs.base
uv run python -m analyses.comparatifs.api_dashboard
```

Machine de mesure : 4 cœurs, PostgreSQL 16 local. Les temps changent d'une machine à l'autre ;
ce qui compte, ce sont les écarts entre options.

Règle commune à toute l'IA : on apprend sur 2007-2008, on teste sur 2009 et 2010, des années que
le modèle n'a jamais vues. Les réglages se choisissent sans regarder ces années de test.

---

## 1. Nettoyage des données

| Question | Options comparées | Résultat | Choix |
|---|---|---|---|
| Format de travail | CSV brut / Parquet | CSV : 133 Mo, 2,7 s à relire. Parquet : 23 Mo, 0,03 s | Parquet, 90 fois plus rapide à relire et 6 fois plus léger |
| Lecture des dates | pandas devine / format donné | Deviner : 14,5 s pour 500 000 lignes et 35 % de dates fausses (jour et mois inversés). Format donné : 0,56 s, 100 % justes | Format `%d/%m/%Y` donné |
| Type des nombres | float64 / float32 | 116 Mo contre 58 Mo en mémoire ; écart maximum 0,000007 alors que les mesures ont 3 décimales | float32 |
| Minutes manquantes | laisser vide / boucher | voir ci-dessous | Laisser vide |

Les trous du dataset (1,25 % des minutes) :

| Longueur du trou | Nombre | Part des minutes manquantes |
|---|---|---|
| 1 min | 38 | 0,1 % |
| 2-10 min | 18 | 0,2 % |
| 11-60 min | 6 | 0,8 % |
| 1-24 h | 3 | 4,0 % |
| plus d'un jour | 6 | 94,9 % |

Nous avons créé de faux trous dans des données complètes de 2009, puis nous les avons bouchés de
trois façons. Erreur moyenne sur les valeurs inventées (kW) :

| Méthode | Trou de 10 min | Trou de 2 h | Trou d'1 jour |
|---|---|---|---|
| Interpolation linéaire | 0,19 | 0,42 | 0,87 |
| Dernière valeur connue | 0,25 | 0,56 | 0,99 |
| Profil moyen jour × heure | 0,65 | 0,60 | 0,61 |

Ce qu'on en tire : 95 % des minutes manquantes sont dans des trous de plus d'un jour, et là toutes
les méthodes se trompent de 0,6 à 1 kW, autant que la consommation moyenne (1,09 kW). Et boucher
n'aide pas la prévision : MAE 2009 de 0,464 kW avec les trous laissés vides, 0,463 kW avec les trous
interpolés. Comme le modèle retenu accepte les valeurs vides, on n'invente rien et le tableau de bord
montre honnêtement les périodes sans mesure.

## 2. Base de données

### Index sur l'horodatage de `mesures` (2 millions de lignes)

Mesuré avec `EXPLAIN ANALYZE` (temps d'exécution dans PostgreSQL) :

| Index | Taille | Courbe d'une journée | Moyennes horaires sur 2 semaines | Une minute précise |
|---|---|---|---|---|
| Aucun | 0 Mo | 43,5 ms (lecture de toute la table) | 38,0 ms | 33,3 ms |
| B-tree, clé primaire (retenu) | 46,6 Mo | 0,26 ms | 5,6 ms | 0,01 ms |
| BRIN | 0,02 Mo | 1,17 ms | 6,5 ms | 0,71 ms |

Sans index, PostgreSQL lit les 2 millions de lignes à chaque question. Avec la clé primaire en
B-tree, la courbe d'une journée est 170 fois plus rapide. Le BRIN est 2 000 fois plus petit et
presque aussi rapide sur des plages, parce que nos minutes sont rangées dans l'ordre. Nous gardons
le B-tree, car la clé primaire interdit aussi les doublons de minutes, ce qu'un BRIN ne fait pas.

### Type des colonnes

| Type | Taille de la table | Moyenne mensuelle sur 4 ans |
|---|---|---|
| REAL, 4 octets (retenu) | 141 Mo | 104 ms |
| DOUBLE PRECISION, 8 octets | 192 Mo | 108 ms |
| NUMERIC(8,3) | 155 Mo | 133 ms |

REAL suffit pour 3 décimales et prend 27 % de place en moins que DOUBLE. Ça compte : l'offre
gratuite de Neon est limitée à 0,5 Go.

### Entrepôt en étoile, table plate ou calcul direct

| | Étoile `dw` (retenu) | Table plate dénormalisée | Calcul direct sur les minutes |
|---|---|---|---|
| Taille | 14,8 Mo | 38,3 Mo | 188 Mo |
| Coût par zone, HP/HC, l'hiver | 22,7 ms | 20,8 ms | 936 ms |
| Profil horaire semaine / week-end | 35,0 ms | 54,2 ms | 529 ms |

Préparer les données une fois, à l'heure et par zone, rend les analyses 15 à 40 fois plus rapides
que repartir des minutes. La table plate est aussi rapide, mais 2,6 fois plus grosse : elle répète
« janvier », « Cuisine » ou la source du tarif sur chaque ligne, et changer un libellé oblige à
réécrire 137 000 lignes. Dans l'étoile, on le change à un seul endroit.

### Remplissage

| Méthode | Lignes par seconde | Pour 2 millions de lignes |
|---|---|---|
| COPY (retenu) | 336 000 | 6 s |
| INSERT par lots | 40 000 | 51 s |
| INSERT ligne à ligne | 8 000 | 4 min 21 s |

### PostgreSQL ou SQLite

| Requête | PostgreSQL | SQLite en mémoire |
|---|---|---|
| Courbe d'une journée | 0,95 ms | 0,56 ms |
| Moyennes horaires sur 2 semaines | 5,4 ms | 4,8 ms |

Pour lire, SQLite va aussi vite. Nous avons pris PostgreSQL pour d'autres raisons : le simulateur
écrit pendant que l'API lit (SQLite n'accepte qu'un seul écrivain à la fois), les 5 membres partagent
la même base hébergée sur Neon, et l'entrepôt se remplit dans la base elle-même avec `dw.charger()`
en PL/pgSQL.

### Ce que les mesures nous ont appris (pistes d'amélioration)

- La vue `v_conso_horaire` filtre sur `date_trunc('hour', ts)`, ce qui empêche d'utiliser l'index,
  et elle appelle `prix_a()` une fois par heure. La même requête réécrite (filtre sur `ts`, prix en
  `CASE`) répond en 10,5 ms au lieu de 23,4 ms.
- `mesures_live` a deux index identiques : la contrainte `UNIQUE (scenario, ts)` et
  `idx_mesures_live_ts (scenario, ts DESC)`. Un B-tree se lit dans les deux sens, le second est en trop.

## 3. Détection d'anomalies

Protocole : 11 fenêtres de deux semaines en 2009-2010, 170 anomalies injectées (graine différente par
fenêtre). Toutes les méthodes passent par le même regroupement en événements.

### L'ensemble du système

| Approche | Précision | Rappel | F1 | Fausses alertes / semaine | Oublis | Dérives | Veilles | Pics |
|---|---|---|---|---|---|---|---|---|
| 4 règles, une par type (retenu) | 0,75 | 0,75 | 0,75 | 1,95 | 47/47 | 26/28 | 33/33 | 21/62 |
| Une seule IsolationForest pour tout | 0,33 | 0,06 | 0,11 | 1,32 | 8/47 | 3/28 | 0/33 | 0/62 |

L'IsolationForest cherche ce qui est « rare » en général. Un four oublié à 21 h ou un radiateur la
nuit ne sont pas rares en puissance totale : la maison consomme souvent autant. Une règle par type
regarde la bonne mesure au bon moment (le sous-compteur de la cuisine, la nuit pour la veille) et
retrouve presque tout.

### Les pics, méthode par méthode

| Méthode | Précision | Rappel | F1 | Fausses alertes / semaine |
|---|---|---|---|---|
| z-score par heure > 4 + écart ≥ 2,5 kW (retenu) | 0,38 | 0,32 | 0,35 | 1,50 |
| IQR par heure + écart ≥ 2,5 kW | 0,34 | 0,35 | 0,35 | 1,95 |
| z-score global (sans l'heure) | 0,33 | 0,35 | 0,34 | 2,05 |
| IQR par heure seul | 0,13 | 0,35 | 0,20 | 6,41 |
| Seuil fixe 7 kW | 0,22 | 0,03 | 0,06 | 0,32 |
| IsolationForest | 0 | 0 | 0 | 1,18 |
| Local Outlier Factor | 0 | 0 | 0 | 0,45 |

Le z-score par heure gagne de peu sur l'IQR, avec moins de fausses alertes. Il s'explique en une
phrase (« 4 écarts-types au-dessus de la normale de cette heure »). L'IsolationForest et le LOF ne
retrouvent aucun des 62 pics : un pic de +3 à +5 kW pendant 10 minutes ressemble à une soirée
chargée, que ces méthodes jugent normale.

### Le seuil du z-score

| Seuil | Précision | Rappel | F1 | Fausses alertes / semaine |
|---|---|---|---|---|
| z > 2,5 | 0,22 | 0,89 | 0,36 | 8,7 |
| z > 3 | 0,32 | 0,74 | 0,45 | 4,5 |
| z > 3,5 | 0,35 | 0,53 | 0,43 | 2,7 |
| z > 4 (actuel) | 0,38 | 0,32 | 0,35 | 1,5 |
| z > 5 | 0,38 | 0,08 | 0,13 | 0,4 |

Le comparatif montre que 4 est un seuil prudent : peu de fausses alertes, mais deux pics sur trois
manqués. Un seuil de 3 retrouverait 74 % des pics, au prix de 3 fausses alertes de plus par semaine.
C'est un compromis à régler avec l'utilisateur ; nous le notons comme amélioration pour le semestre Spring.

## 4. Prévision des 24 heures

Mêmes variables pour tous (heure, jour, mois, consommation 24 h, 48 h et une semaine plus tôt).

| Modèle | MAE 2009 | RMSE 2009 | Gain sur « la veille » | MAE 2010 | Apprentissage |
|---|---|---|---|---|---|
| Même heure la veille (référence) | 0,609 | 0,899 | 0 % | 0,558 | aucun |
| Même heure la semaine passée | 0,565 | 0,845 | 7 % | 0,574 | aucun |
| Profil moyen (heure × jour × mois) | 0,485 | 0,676 | 20 % | 0,489 | aucun |
| Régression linéaire | 0,481 | 0,652 | 21 % | 0,470 | 0,04 s |
| k plus proches voisins | 0,476 | 0,661 | 22 % | 0,474 | 0,02 s |
| Réseau de neurones (MLP) | 0,475 | 0,651 | 22 % | 0,469 | 1,6 s |
| Random Forest | 0,472 | 0,648 | 23 % | 0,470 | 3,2 s |
| HistGradientBoosting (retenu) | 0,464 | 0,639 | 24 % | 0,463 | 0,6 s |

HistGradientBoosting est le meilleur sur les deux années de test, 6 fois plus rapide à entraîner que
la Random Forest, et c'est le seul qui accepte les heures manquantes sans qu'on les bouche. Soyons
honnêtes : l'écart avec la Random Forest est petit (0,008 kW). Le gros du gain vient du fait
d'apprendre le profil de la maison, pas du choix de l'algorithme.

Quelles variables comptent (hausse de l'erreur quand on mélange une variable) : heure 0,149 kW,
mois 0,047, jour de la semaine 0,034, consommation une semaine plus tôt 0,021, la veille 0,020.
Sans le calendrier, la MAE monte à 0,518 kW. Sans la consommation passée, elle ne bouge presque
pas (0,462) : à 24 h d'avance, le passé récent apporte peu ; l'heure et la saison font l'essentiel.

Réglage des hyperparamètres (apprentissage 2007, validation 2008) : les 18 combinaisons testées
donnent entre 0,536 et 0,552 kW. Le réglage compte peu ; nous avons gardé 300 itérations et un taux
de 0,05.

## 5. Optimiseur

Toute l'année 2009 rejouée au tarif réel (HP 0,2142 €, HC 0,1589 €, HC de 22 h à 6 h).

| Stratégie | Coût 2009 | Gain | Part du gain max | Part en HP | Pic horaire | Heures > 5 kW |
|---|---|---|---|---|---|---|
| A. Ne rien faire | 1 908 € | 0 € | 0 % | 80,7 % | 6,5 kW | 7 |
| B. 3 règles explicables (retenu) | 1 845 € | 64 € | 37 % | 68,5 % | 7,2 kW | 34 |
| C. Tout décaler à 22 h | 1 741 € | 168 € | 98 % | 48,8 % | 6,5 kW | 17 |
| D. Optimisation linéaire sous plafond | 1 738 € | 171 € | 100 % | 48,6 % | 4,6 kW | 0 |

C et D supposent qu'on sait le matin tout ce que la maison fera dans la journée : c'est la borne
maximale. Nos règles réagissent à ce qu'elles voient : elles repèrent un cycle une fois qu'il a
commencé, donc une partie est déjà consommée en heures pleines. Elles récupèrent 37 % du gain
possible, mais chaque recommandation dit quoi faire, pourquoi, et combien elle rapporte.

Le comparatif montre aussi un effet que nous n'avions pas vu : en relançant tout à 22 h, les règles
créent un nouveau pic (34 heures au-dessus de 5 kW au lieu de 7). L'optimisation linéaire répartit
la même énergie sur la nuit et n'en crée aucun, en moins d'une seconde pour l'année. C'est la
piste la plus intéressante pour la suite : utiliser la prévision pour planifier la nuit à l'avance.

## 6. API

| Critère | FastAPI (retenu) | Flask | Django REST |
|---|---|---|---|
| Vérifie les paramètres seule (types, valeurs permises) | oui | à la main | oui, plus verbeux |
| Documentation interactive `/docs` | automatique | extension à ajouter | extension à ajouter |
| Taille du projet pour 8 routes | 1 fichier | 1 fichier | projet Django complet |
| Déjà vu par l'équipe | oui | oui | non |

Mesures sur nos propres choix :

| Choix | Sans | Avec |
|---|---|---|
| Cache de 4 s sur `/consommation` | 28,2 ms par appel | moins de 0,01 ms |
| Pas horaire pour 2 semaines | 40 320 points, 4,5 Mo de JSON, 305 ms | 672 points, 75 ko, 31 ms |

## 7. Tableau de bord

| Critère | Streamlit (retenu) | Dash | Power BI | React + API |
|---|---|---|---|---|
| Langage | Python | Python | glisser-déposer + DAX | JavaScript |
| Boutons qui écrivent (Appliquer, Refuser) | oui | oui | non, sauf avec Power Apps en plus | oui |
| Rafraîchissement en direct | `st.fragment(run_every)` | callbacks `Interval` | actualisation planifiée (8 fois par jour en Pro) | à coder |
| Coût | gratuit | gratuit | licence Pro pour partager | gratuit |
| Temps pour une page | quelques heures | une journée | quelques heures | plusieurs jours |

Mesures :

| Choix | Sans | Avec |
|---|---|---|
| Client HTTP gardé ouvert (`st.cache_resource`) | 28,6 ms par appel (nouvelle connexion) | 0,49 ms |
| Graphique de 2 semaines au pas horaire | 1,1 Mo, 172 ms (pas minute) | 25 ko, 5 ms |
