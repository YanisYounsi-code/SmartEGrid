# Les modèles que nous avons testés

Un fichier par modèle. Chacun se lance seul et affiche son résultat sur les vraies données.
En tête de chaque fichier : la commande, l'idée, le résultat obtenu et la raison du choix.

L'application n'importe jamais ce dossier : ces fichiers ne ralentissent ni la démo ni le tableau de bord.
Il faut juste `data/mesures.parquet` (`uv run python -m pipeline.nettoyage --sans-base`).

## Prévision des 24 heures (apprentissage 2007-2008, test 2009 et 2010)

| Fichier | Commande | MAE 2009 | Verdict |
|---|---|---|---|
| `reference_veille.py` | `uv run python -m ia.modeles_testes.prevision.reference_veille` | 0,609 kW | base de comparaison |
| `reference_semaine_passee.py` | `uv run python -m ia.modeles_testes.prevision.reference_semaine_passee` | 0,565 kW | écarté |
| `profil_moyen.py` | `uv run python -m ia.modeles_testes.prevision.profil_moyen` | 0,485 kW | écarté |
| `regression_lineaire.py` | `uv run python -m ia.modeles_testes.prevision.regression_lineaire` | 0,481 kW | écarté |
| `k_plus_proches_voisins.py` | `uv run python -m ia.modeles_testes.prevision.k_plus_proches_voisins` | 0,476 kW | écarté |
| `reseau_de_neurones_mlp.py` | `uv run python -m ia.modeles_testes.prevision.reseau_de_neurones_mlp` | 0,475 kW | écarté |
| `random_forest.py` | `uv run python -m ia.modeles_testes.prevision.random_forest` | 0,472 kW | écarté de peu |
| `hist_gradient_boosting.py` | `uv run python -m ia.modeles_testes.prevision.hist_gradient_boosting` | 0,464 kW | **retenu** |

## Détection des pics (11 fenêtres de 2 semaines, 62 pics injectés)

| Fichier | Commande | Précision / rappel | Verdict |
|---|---|---|---|
| `seuil_fixe.py` | `uv run python -m ia.modeles_testes.detection.seuil_fixe` | 22 % / 3 % | écarté |
| `zscore_global.py` | `uv run python -m ia.modeles_testes.detection.zscore_global` | 33 % / 35 % | écarté |
| `iqr_par_heure.py` | `uv run python -m ia.modeles_testes.detection.iqr_par_heure` | 34 % / 35 % | écarté de peu |
| `isolation_forest.py` | `uv run python -m ia.modeles_testes.detection.isolation_forest` | 0 % / 0 % | écarté (option dans l'appli) |
| `local_outlier_factor.py` | `uv run python -m ia.modeles_testes.detection.local_outlier_factor` | 0 % / 0 % | écarté |
| `zscore_par_heure.py` | `uv run python -m ia.modeles_testes.detection.zscore_par_heure` (ajouter `3` pour un autre seuil) | 38 % / 32 % | **retenu** |

## Optimiseur (toute l'année 2009, tarif HP/HC réel)

| Fichier | Commande | Gain sur l'année | Verdict |
|---|---|---|---|
| `regles_explicables.py` | `uv run python -m ia.modeles_testes.optimiseur.regles_explicables` (1 min) | 64 € | **retenu** |
| `tout_decaler_22h.py` | `uv run python -m ia.modeles_testes.optimiseur.tout_decaler_22h` | 168 € | borne maximale |
| `optimisation_lineaire.py` | `uv run python -m ia.modeles_testes.optimiseur.optimisation_lineaire` | 171 € | piste pour la suite |

Tous les modèles passent par les mêmes fonctions de mesure (`_commun.py`) : seule la méthode change.
Les explications complètes sont dans `docs/COMPARATIFS.md`.
