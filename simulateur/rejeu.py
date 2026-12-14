"""Simulateur : fait vivre la maison en rejouant janvier 2009 minute par minute (Kamel).

À chaque « tic » :
1. il prend la minute suivante de la période de démo (avec les anomalies injectées) ;
2. il lit les nouvelles actions validées (bouton Appliquer) et modifie la courbe « optimise » ;
3. il écrit la minute dans mesures_live, deux fois : scénario « reference » (sans rien faire)
   et scénario « optimise » (avec les actions) ;
4. toutes les 15 minutes simulées, il lance la détection d'anomalies ;
   toutes les heures simulées, la prévision des 24 h suivantes ;
5. il avance l'horloge simulée dans etat_simulation.

Lancer (dans un 3e terminal) :
    uv run python -m simulateur.rejeu --reinitialiser          # repart du 12/01/2009 à 0 h
    uv run python -m simulateur.rejeu --avance "2009-01-14 18:00"   # saute vite jusqu'à cette heure, puis temps réel
    uv run python -m simulateur.rejeu --vitesse 5             # 5 minutes simulées par seconde
"""

import argparse
import time

import pandas as pd
from sqlalchemy import text

from db.connexion import engine
from ia import detection, prevision
from reglages import DEMO_DEBUT, DEMO_FIN, ENTRAINEMENT_DEBUT, ENTRAINEMENT_FIN, GRAINE
from simulateur.actions import appliquer_action
from simulateur.anomalies import injecter

COLONNES = [
    "global_active_power",
    "global_reactive_power",
    "voltage",
    "global_intensity",
    "sub_metering_1",
    "sub_metering_2",
    "sub_metering_3",
]


def lire_minutes(cx, debut, fin) -> pd.DataFrame:
    return pd.read_sql(
        text("SELECT * FROM mesures WHERE ts BETWEEN :a AND :b ORDER BY ts"), cx, params={"a": debut, "b": fin}
    )


def modeles(cx, reentrainer: bool = False, sauvegarder: bool = True):
    """Charge les modèles de l'IA, ou les entraîne sur 2007-2008 s'ils n'existent pas encore."""
    if not reentrainer and detection.FICHIER.exists() and prevision.FICHIER.exists():
        return detection.charger(), prevision.charger()
    print("Entraînement de l'IA sur 2007-2008 (une minute environ, une seule fois)…")
    train = lire_minutes(cx, ENTRAINEMENT_DEBUT, ENTRAINEMENT_FIN)
    if train.empty:
        raise SystemExit("La table mesures est vide : lance d'abord  uv run python -m pipeline.nettoyage")
    profil, modele = detection.entrainer(train), prevision.entrainer(prevision.horaire(train))
    if sauvegarder:
        detection.sauver(profil)
        prevision.sauver(modele)
    return profil, modele


class Simulateur:
    def __init__(self, cx, profil, modele):
        self.cx, self.profil, self.modele = cx, profil, modele
        demo = lire_minutes(cx, DEMO_DEBUT, DEMO_FIN)
        if demo.empty:
            raise SystemExit("Pas de mesures pour la période de démo : lance d'abord pipeline.nettoyage")
        self.reference = injecter(demo, GRAINE)
        self.optimise = self.reference.copy()
        # Historique horaire réel avant la démo (pour les décalages 24 h / 1 semaine de la prévision)
        avant = lire_minutes(cx, DEMO_DEBUT - pd.Timedelta(days=9), DEMO_DEBUT - pd.Timedelta(minutes=1))
        self.horaire_avant = prevision.horaire(avant)
        self.derniere_action = 0
        etat = cx.execute(text("SELECT ts_simule FROM etat_simulation WHERE id = 1")).scalar()
        self.maintenant = pd.Timestamp(etat) if etat else DEMO_DEBUT - pd.Timedelta(minutes=1)
        # Rejoue les actions déjà appliquées (si on relance le simulateur en cours de démo)
        self._lire_actions()

    # ---- écriture ----
    def _ecrire(self, scenario: str, lignes: pd.DataFrame) -> None:
        if lignes.empty:
            return
        cols = ["ts", *COLONNES, "is_anomaly", "type_anomalie"]
        donnees = lignes[cols].astype(object).where(lignes[cols].notna(), None).to_dict("records")
        for d in donnees:
            d["scenario"] = scenario
        self.cx.execute(
            text(
                f"""INSERT INTO mesures_live (scenario, {", ".join(cols)})
                    VALUES (:scenario, {", ".join(":" + c for c in cols)})
                    ON CONFLICT (scenario, ts) DO UPDATE SET
                    {", ".join(f"{c} = EXCLUDED.{c}" for c in cols[1:])}, recu_le = now()"""
            ),
            donnees,
        )

    def _lire_actions(self) -> None:
        actions = (
            self.cx.execute(
                text("SELECT * FROM actions WHERE id > :id AND NOT annulee ORDER BY id"), {"id": self.derniere_action}
            )
            .mappings()
            .all()
        )
        for a in actions:
            self.optimise = appliquer_action(self.optimise, dict(a))
            self.derniere_action = a["id"]
            # Une action peut changer des minutes déjà passées (un cycle déjà commencé) : on les réécrit
            passe = self.optimise[(self.optimise["ts"] >= a["debut"]) & (self.optimise["ts"] <= self.maintenant)]
            self._ecrire("optimise", passe)
            print(f"   Action {a['id']} appliquée ({a['type']}, zone {a['sous_compteur']})")

    # ---- un pas de temps ----
    def avancer(self, n_minutes: int) -> bool:
        """Avance de n minutes simulées. Renvoie False quand la période de démo est finie."""
        fin = min(self.maintenant + pd.Timedelta(minutes=n_minutes), DEMO_FIN)
        if fin <= self.maintenant:
            return False
        self._lire_actions()
        tranche = (self.reference["ts"] > self.maintenant) & (self.reference["ts"] <= fin)
        self._ecrire("reference", self.reference[tranche])
        self._ecrire("optimise", self.optimise[(self.optimise["ts"] > self.maintenant) & (self.optimise["ts"] <= fin)])

        for t in self.reference.loc[tranche, "ts"]:
            if t.minute % 15 == 0:
                self._detecter(t)
            if t.minute == 0:
                self._prevoir(t)
        self.maintenant = fin
        self.cx.execute(
            text(
                "UPDATE etat_simulation SET ts_simule = :t, en_cours = TRUE, demarre_le = COALESCE(demarre_le, now())"
            ),
            {"t": fin},
        )
        self.cx.commit()
        return fin < DEMO_FIN

    def _detecter(self, t: pd.Timestamp) -> None:
        fenetre = self.reference[(self.reference["ts"] > t - pd.Timedelta(hours=6)) & (self.reference["ts"] <= t)]
        nouvelles = detection.enregistrer(self.cx, detection.detecter(fenetre, self.profil), t)
        if nouvelles:
            print(f"   {t:%d/%m %H:%M} : {nouvelles} nouvelle(s) anomalie(s)")

    def _prevoir(self, t: pd.Timestamp) -> None:
        rejoue = prevision.horaire(self.reference[self.reference["ts"] < t])
        serie = pd.concat([self.horaire_avant, rejoue])
        serie = serie[~serie.index.duplicated(keep="last")]
        prevision.enregistrer(self.cx, prevision.prevoir(self.modele, serie, t - pd.Timedelta(minutes=1)), t)


def reinitialiser(cx) -> None:
    cx.execute(text("TRUNCATE actions, recommandations, anomalies, previsions, mesures_live RESTART IDENTITY CASCADE"))
    cx.execute(
        text("UPDATE etat_simulation SET ts_simule = :t, en_cours = FALSE, demarre_le = NULL"),
        {"t": DEMO_DEBUT - pd.Timedelta(minutes=1)},
    )
    cx.commit()
    print("Démo remise à zéro : départ le 12/01/2009 à 0 h.")


def main() -> None:
    p = argparse.ArgumentParser(description="Rejoue la période de démo minute par minute.")
    p.add_argument("--reinitialiser", action="store_true", help="efface la démo et repart du début")
    p.add_argument("--avance", help="avance vite jusqu'à cette heure simulée, ex. « 2009-01-14 18:00 »")
    p.add_argument("--vitesse", type=float, default=1, help="minutes simulées par seconde réelle (défaut 1)")
    p.add_argument("--reentrainer", action="store_true", help="réentraîne l'IA même si les modèles existent")
    p.add_argument("--stop-apres-avance", action="store_true", help="s'arrête après --avance (tests)")
    args = p.parse_args()

    with engine().connect() as cx:
        if args.reinitialiser:
            reinitialiser(cx)
        profil, modele = modeles(cx, args.reentrainer)
        sim = Simulateur(cx, profil, modele)
        print(f"Heure simulée : {sim.maintenant:%d/%m/%Y %H:%M}")

        if args.avance:
            cible = pd.Timestamp(args.avance)
            print(f"Avance rapide jusqu'au {cible:%d/%m/%Y %H:%M}…")
            while sim.maintenant < cible and sim.avancer(min(60, int((cible - sim.maintenant).total_seconds() // 60))):
                pass
            if args.stop_apres_avance:
                return

        print(f"Temps réel : {args.vitesse:g} minute(s) simulée(s) par seconde. Ctrl+C pour arrêter.")
        pas = max(1, round(args.vitesse))
        try:
            while sim.avancer(pas):
                time.sleep(pas / args.vitesse)
        except KeyboardInterrupt:
            cx.execute(text("UPDATE etat_simulation SET en_cours = FALSE"))
            cx.commit()
            print("\nSimulateur arrêté. Relance-le : il reprend où il s'était arrêté.")


if __name__ == "__main__":
    main()
