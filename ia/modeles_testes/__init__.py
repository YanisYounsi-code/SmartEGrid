"""Tous les modèles que nous avons testés avant de choisir, un fichier par modèle.

Ces fichiers ne sont PAS utilisés par l'application (aucune brique ne les importe) : ils ne
ralentissent ni la démo ni le tableau de bord. Ils servent à montrer et à refaire nos essais.

Chaque fichier se lance seul et affiche son résultat, par exemple :
    uv run python -m ia.modeles_testes.prevision.random_forest
    uv run python -m ia.modeles_testes.detection.isolation_forest

Il faut data/mesures.parquet (produit par : uv run python -m pipeline.nettoyage --sans-base).
Le tableau qui compare tout d'un coup : analyses/comparatifs/, expliqué dans docs/COMPARATIFS.md.
"""
