"""Comparatif des méthodes de détection d'anomalies (pourquoi le z-score par heure).

    uv run python -m analyses.comparatifs.detection

Protocole :
- le « normal » est appris sur 2007-2008 (comme ia/detection.py) ;
- on prend 11 fenêtres de deux semaines en 2009-2010 (dont la période de démo), on y injecte
  des anomalies connues (simulateur/anomalies.py, une graine différente par fenêtre) ;
- chaque méthode signale des minutes ; les minutes signalées sont regroupées en événements avec
  la MÊME règle pour toutes (au moins 5 min, moins de 45 min) ; on compte précision, rappel,
  F1 et fausses alertes par semaine.

Partie 1 : les pics (une méthode à la fois). Partie 2 : le choix du seuil du z-score.
Partie 3 : tout le système (4 règles, une par type) contre une seule IsolationForest pour tout.
"""

import numpy as np
import pandas as pd
from sklearn.neighbors import LocalOutlierFactor

from analyses.comparatifs.commun import chrono, ecrire, minutes
from ia import detection
from ia.evaluation import anomalies_injectees, precision_rappel
from simulateur.anomalies import injecter

FENETRES = [
    "2009-01-12",
    "2009-02-02",
    "2009-04-06",
    "2009-06-01",
    "2009-09-07",
    "2009-10-05",
    "2009-11-30",
    "2010-02-01",
    "2010-03-29",
    "2010-06-07",
    "2010-09-06",
]


def _fenetres(toutes: pd.DataFrame) -> list[pd.DataFrame]:
    sortie = []
    for i, debut in enumerate(FENETRES):
        d = pd.Timestamp(debut)
        f = d + pd.Timedelta(days=14) - pd.Timedelta(minutes=1)
        sortie.append(injecter(toutes[(toutes["ts"] >= d) & (toutes["ts"] <= f)], graine=42 + i))
    return sortie


def _evenements(df: pd.DataFrame, masque: pd.Series) -> list[dict]:
    """Même regroupement pour toutes les méthodes (celui de ia/detection.py pour les pics)."""
    groupes = detection._evenements(masque.reset_index(drop=True), df["ts"], duree_min=5, trou_max=2)
    return [{"type": "pic", "ts_debut": df["ts"].iat[a], "ts_fin": df["ts"].iat[b]} for a, b in groupes if b - a < 45]


def _deja_explique(df: pd.DataFrame, profil) -> pd.Series:
    """Minutes déjà couvertes par les 3 autres règles (veille, oubli, dérive), comme dans detecter().

    Le vrai système ne cherche pas de pic là où une autre alerte explique déjà la hausse :
    on applique la même exclusion à toutes les méthodes, pour comparer à armes égales.
    """
    couvert = pd.Series(False, index=df.index)
    for e in detection.detecter(df, profil):
        if e["type"] == "pic":
            continue
        fin = e["ts_fin"] if e["ts_fin"] is not None else df["ts"].iloc[-1]
        couvert |= (df["ts"] >= e["ts_debut"] - pd.Timedelta(minutes=60)) & (df["ts"] <= fin)
    return couvert


class Methodes:
    """Chaque méthode renvoie, pour une fenêtre, un masque « minute anormale »."""

    def __init__(self, train: pd.DataFrame):
        tr = train.dropna(subset=["global_active_power"])
        p = tr["global_active_power"]
        h = tr["ts"].dt.hour
        self.profil = detection.entrainer(train, avec_foret=True)
        self.seuil_fixe = float(p.quantile(0.999))
        self.moy, self.ecart = float(p.mean()), float(p.std())
        q = p.groupby(h).quantile([0.25, 0.75]).unstack()
        self.q3 = q[0.75].to_numpy()
        self.iqr = (q[0.75] - q[0.25]).to_numpy()
        ech = detection._variables(tr).sample(50_000, random_state=0).to_numpy()
        self.lof = LocalOutlierFactor(n_neighbors=35, novelty=True, contamination=0.002).fit(ech)

    def _attendu(self, df):
        return self.profil.moyenne_h[df["ts"].dt.hour.to_numpy()]

    def masques(self, df: pd.DataFrame) -> dict:
        p = df["global_active_power"]
        heure = df["ts"].dt.hour.to_numpy()
        attendu = self._attendu(df)
        z = (p - attendu) / self.profil.ecart_h[heure]
        x = detection._variables(df)
        return {
            f"Seuil fixe (99,9e centile, {self.seuil_fixe:.1f} kW)": p > self.seuil_fixe,
            "z-score global (sans l'heure) > 4": (p - self.moy) / self.ecart > 4,
            "IQR par heure (> Q3 + 3 × IQR)": p > self.q3[heure] + 3 * self.iqr[heure],
            "IsolationForest": pd.Series(
                -self.profil.foret.score_samples(x) > -self.profil.foret.offset_, index=df.index
            ),
            "Local Outlier Factor": pd.Series(self.lof.predict(x.to_numpy()) == -1, index=df.index),
            "z-score par heure > 4": z > 4,
        }

    def ecart_fort(self, df):
        return df["global_active_power"] - self._attendu(df) > 2.5


def partie_pics(m: Methodes, fenetres) -> pd.DataFrame:
    totaux = {}
    for df in fenetres:
        df = df.reset_index(drop=True)
        vraies = anomalies_injectees(df)
        fin = df["ts"].max()
        fort = m.ecart_fort(df)
        libre = ~_deja_explique(df, m.profil)
        for nom, masque in m.masques(df).items():
            for variante, mm in [(nom, masque & libre), (nom + " + écart ≥ 2,5 kW", masque & fort & libre)]:
                t = totaux.setdefault(
                    variante, {"alertes": 0, "justes": 0, "pics_injectes": 0, "retrouves": 0, "s": 0.0}
                )
                r = {}
                with chrono(r, "s"):
                    alertes = _evenements(df, mm)
                vp = [v for v in vraies if v["type"] == "pic"]
                res = precision_rappel(vp, alertes, fin)
                t["alertes"] += res["alertes"]
                t["justes"] += round((res["precision"] or 0) * res["alertes"])
                t["pics_injectes"] += res["injectees"]
                t["retrouves"] += round((res["rappel"] or 0) * res["injectees"])
    return _tableau(totaux, len(fenetres) * 2)


def _tableau(totaux: dict, semaines: int) -> pd.DataFrame:
    lignes = []
    for nom, t in totaux.items():
        prec = t["justes"] / t["alertes"] if t["alertes"] else 0
        rap = t["retrouves"] / t["pics_injectes"] if t["pics_injectes"] else 0
        lignes.append(
            {
                "methode": nom,
                "alertes": t["alertes"],
                "precision": round(prec, 2),
                "rappel": round(rap, 2),
                "f1": round(2 * prec * rap / (prec + rap), 2) if prec + rap else 0,
                "fausses_alertes_par_semaine": round((t["alertes"] - t["justes"]) / semaines, 2),
            }
        )
    return pd.DataFrame(lignes).sort_values("f1", ascending=False)


def partie_seuil(m: Methodes, fenetres) -> pd.DataFrame:
    totaux = {}
    for df in fenetres:
        df = df.reset_index(drop=True)
        vp = [v for v in anomalies_injectees(df) if v["type"] == "pic"]
        heure = df["ts"].dt.hour.to_numpy()
        z = (df["global_active_power"] - m._attendu(df)) / m.profil.ecart_h[heure]
        libre = ~_deja_explique(df, m.profil)
        for s in (2.5, 3, 3.5, 4, 5, 6):
            t = totaux.setdefault(f"z > {s}", {"alertes": 0, "justes": 0, "pics_injectes": 0, "retrouves": 0})
            res = precision_rappel(vp, _evenements(df, (z > s) & m.ecart_fort(df) & libre), df["ts"].max())
            t["alertes"] += res["alertes"]
            t["justes"] += round((res["precision"] or 0) * res["alertes"])
            t["pics_injectes"] += res["injectees"]
            t["retrouves"] += round((res["rappel"] or 0) * res["injectees"])
    return _tableau(totaux, len(fenetres) * 2).sort_values("methode").rename(columns={"methode": "seuil"})


def partie_systeme(m: Methodes, fenetres) -> pd.DataFrame:
    """4 règles spécialisées (retenu) contre une IsolationForest unique qui doit tout trouver."""
    lignes = []
    for nom in ("4 règles (z-score + seuils appris), retenu", "IsolationForest seule pour tous les types"):
        par_type, temps = {}, 0.0
        justes = retrouvees = nb_alertes = nb_vraies = 0
        for df in fenetres:
            df = df.reset_index(drop=True)
            vraies = anomalies_injectees(df)
            fin = df["ts"].max()
            r = {}
            with chrono(r, "s"):
                if nom.startswith("4"):
                    alertes = detection.detecter(df, m.profil, methode="zscore")
                else:
                    x = detection._variables(df)
                    masque = pd.Series(-m.profil.foret.score_samples(x) > -m.profil.foret.offset_)
                    grp = detection._evenements(masque, df["ts"], duree_min=5, trou_max=5)
                    alertes = [{"type": "?", "ts_debut": df["ts"].iat[a], "ts_fin": df["ts"].iat[b]} for a, b in grp]
            temps += r["s"]
            res = precision_rappel(vraies, alertes, fin)
            nb_alertes += res["alertes"]
            justes += round((res["precision"] or 0) * res["alertes"])
            nb_vraies += res["injectees"]
            retrouvees += round((res["rappel"] or 0) * res["injectees"])
            for t in {v["type"] for v in vraies}:
                vt = [v for v in vraies if v["type"] == t]
                ok = sum(any(precision_rappel([v], [a], fin)["rappel"] for a in alertes) for v in vt)
                a, b = par_type.get(t, (0, 0))
                par_type[t] = (a + ok, b + len(vt))
        prec, rap = justes / nb_alertes, retrouvees / nb_vraies
        ligne = {
            "approche": nom,
            "alertes": nb_alertes,
            "precision": round(prec, 2),
            "rappel": round(rap, 2),
            "f1": round(2 * prec * rap / (prec + rap), 2),
            "fausses_alertes_par_semaine": round((nb_alertes - justes) / (2 * len(fenetres)), 2),
            "temps_par_fenetre_s": round(temps / len(fenetres), 2),
        }
        for t, (a, b) in sorted(par_type.items()):
            ligne[f"retrouves_{t}"] = f"{a}/{b}"
        lignes.append(ligne)
    return pd.DataFrame(lignes)


def main() -> None:
    toutes = minutes("2007-01-01", "2010-12-31")
    train = toutes[toutes["ts"] <= "2008-12-31 23:59"]
    r = {}
    with chrono(r, "s"):
        m = Methodes(train)
    print(f"Apprentissage des méthodes : {r['s']} s")
    fenetres = _fenetres(toutes)
    print("Anomalies injectées :", sum(len(anomalies_injectees(f)) for f in fenetres))
    ecrire(partie_pics(m, fenetres), "detection_pics")
    ecrire(partie_seuil(m, fenetres), "detection_seuil")
    ecrire(partie_systeme(m, fenetres), "detection_systeme")


if __name__ == "__main__":
    np.random.seed(0)
    main()
