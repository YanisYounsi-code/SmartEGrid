"""Seuil fixe sur la puissance totale (détection des pics) : ÉCARTÉ.

Lancer :  uv run python -m ia.modeles_testes.detection.seuil_fixe

Idée : alerte dès que la maison dépasse 7,0 kW (99,9e centile de 2007-2008), quelle que soit l'heure.
Résultat : précision 22 %, rappel 3 % (2 pics sur 62), 0,32 fausse alerte par semaine.
Pourquoi : un pic de +3 kW à midi, quand la maison consomme 1 kW, reste sous 7 kW : il est raté.
Le même seuil à toute heure ne voit presque rien.
"""

from ia.modeles_testes._commun import evaluer_pics


def apprendre(train):
    return float(train["global_active_power"].quantile(0.999))


def signaler(df, seuil):
    return df["global_active_power"] > seuil


if __name__ == "__main__":
    evaluer_pics("Seuil fixe (99,9e centile)", apprendre, signaler)
