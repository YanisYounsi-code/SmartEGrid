"""Réglages communs à toutes les briques (décidés pendant la conception du 29/11)."""

import pandas as pd

# Période rejouée pendant la démo : deux semaines d'hiver représentatives
DEMO_DEBUT = pd.Timestamp("2009-01-12 00:00")
DEMO_FIN = pd.Timestamp("2009-01-25 23:59")

# Période d'apprentissage de l'IA : tout ce qui précède la démo, sans la toucher
ENTRAINEMENT_DEBUT = pd.Timestamp("2007-01-01")
ENTRAINEMENT_FIN = pd.Timestamp("2008-12-31 23:59")

# Graine aléatoire : mêmes anomalies injectées à chaque lancement, donc résultats comparables
GRAINE = 42

# Zones de la maison (= sous-compteurs du dataset)
ZONES = {1: "Cuisine", 2: "Buanderie", 3: "Chauffe-eau et clim"}
