"""Simulateur (Kamel, proposé). Rejoue la période de démo 12-25/01/2009.

À faire, à chaque seconde réelle (1 s = 1 min simulée) :
- lire la minute suivante dans mesures
- injecter parfois une anomalie (pic, veille_anormale, appareil_oublie, derive), graine 42
- appliquer les actions non annulées de la table actions au scénario « optimise »
- écrire les deux lignes (reference, optimise) dans mesures_live
- avancer etat_simulation.ts_simule
"""
