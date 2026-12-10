"""Nettoyage du dataset UCI (Mahdi). Lancé une seule fois.

À faire :
- lire data/household_power_consumption.txt avec sep=";" et na_values="?"
- fusionner Date + Time en une colonne ts (format jour/mois/année)
- laisser vides les minutes manquantes (on n'invente rien)
- sauver data/mesures.parquet (rechargement < 1 s pour toute l'équipe)
- remplir la table mesures (df.to_sql(..., if_exists="append", chunksize=10_000))
"""
