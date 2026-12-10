"""Optimiseur (Chahinaz, Mahdi), appelé directement par la page « Optimiseur » du dashboard.

Décision du 10/12 : pas de tâche de fond. Le dashboard appelle ces fonctions à la volée
avec les réglages choisis par l'utilisateur, et affiche le résultat tout de suite.

À écrire : des fonctions PURES (elles reçoivent un DataFrame et des réglages, renvoient
une liste de recommandations), donc faciles à tester avec pytest sans base de données.
Règles visées, 2 ou 3 solides plutôt que 6 fragiles :
- decaler_lavage   : sous-compteur 2 en heures pleines → proposer l'heure creuse suivante
- chauffe_eau_nuit : sous-compteur 3 en heures pleines → le programmer la nuit
- couper_oubli     : anomalie « appareil_oublie » en cours → proposer de couper
Chaque recommandation donne : quoi faire, pourquoi, effet sur le confort, gain en kWh et en €.
« Appliquer » dans le dashboard écrit ensuite une ligne dans la table actions (lue par le simulateur).
"""
