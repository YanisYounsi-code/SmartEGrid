"""Les 3 règles explicables (optimiseur) : RETENUES, c'est optimiseur/recommandations.py.

Lancer :  uv run python -m ia.modeles_testes.optimiseur.regles_explicables     (environ 1 min)

Idée : chaque heure, on appelle les vraies règles de l'appli (décaler un lavage commencé en heures
pleines, programmer le chauffe-eau la nuit) et on applique leurs décalages, un cycle après l'autre.
Résultat sur 2009 : 1 845 € au lieu de 1 908 € (64 € de gain, 37 % du maximum), 34 heures au-dessus de 5 kW.
Pourquoi : chaque conseil dit quoi faire, pourquoi, et combien il rapporte, et il ne demande pas de
connaître l'avenir. Limites montrées par le comparatif : les règles voient un cycle une fois commencé
(une partie est déjà payée en heures pleines) et relancent tout à 22 h, ce qui crée de petites pointes.
"""

from analyses.comparatifs.optimiseur import regles
from ia.modeles_testes._commun import evaluer_strategie

if __name__ == "__main__":
    evaluer_strategie("3 règles explicables (retenu)", lambda df, tarif, plafond: regles(df, tarif))
