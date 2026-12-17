"""Comparatif des stratégies d'optimisation (pourquoi 3 règles explicables).

    uv run python -m analyses.comparatifs.optimiseur

On rejoue toute l'année 2009 et on compare, au tarif HP/HC réel (HC 22 h - 6 h) :
- A. Ne rien faire (référence) ;
- B. Les 3 règles de l'optimiseur (retenu) : chaque heure on appelle les vraies fonctions de
     optimiseur/recommandations.py et on applique leurs décalages ;
- C. Tout décaler : tous les cycles de lavage et de chauffe-eau faits en HP partent à 22 h ;
- D. Optimisation linéaire (scipy linprog) : même énergie déplacée que C, mais répartie sur
     les 8 heures creuses de façon à ne jamais dépasser un plafond de puissance.
C et D donnent le gain maximum possible ; B dit quelle part de ce maximum les règles atteignent.
"""

import time

import numpy as np
import pandas as pd
from scipy.optimize import linprog

from analyses.comparatifs.commun import ecrire, minutes
from optimiseur.recommandations import Tarif, _cycles, chauffe_eau_nuit, decaler_lavage

KW = 60 / 1000  # Wh/min → kW


def _cout_et_pics(total_kw: pd.Series, tarif: Tarif) -> dict:
    h = total_kw.resample("h").mean()
    creuse = (h.index.hour >= tarif.hc_debut) | (h.index.hour < tarif.hc_fin)
    energie = h.fillna(0)  # kWh par heure (puissance moyenne × 1 h)
    cout = float((energie * np.where(creuse, tarif.prix_hc, tarif.prix_hp)).sum())
    return {
        "cout_eur": round(cout, 2),
        "part_hp_pct": round(float(energie[~creuse].sum() / energie.sum() * 100), 1),
        "pic_horaire_kw": round(float(h.max()), 2),
        "heures_au_dessus_de_5kw": int((h > 5).sum()),
    }


def regles(df: pd.DataFrame, tarif: Tarif) -> tuple[pd.Series, dict]:
    """Applique les décalages proposés par les vraies règles, heure par heure, sur toute l'année."""
    ts = df["ts"].to_numpy()
    total = df.set_index("ts")["global_active_power"].copy()
    deja = {2: [], 3: []}  # plages déjà décalées, par sous-compteur
    # Un appareil ne fait qu'un cycle à la fois : deux cycles décalés à 22 h passent l'un après l'autre.
    libre = {2: pd.Timestamp.min, 3: pd.Timestamp.min}
    attente, nb = [], 0
    for maintenant in pd.date_range(df["ts"].iloc[0] + pd.Timedelta(hours=24), df["ts"].iloc[-1], freq="h"):
        a = np.searchsorted(ts, (maintenant - pd.Timedelta(hours=24)).to_datetime64())
        b = np.searchsorted(ts, maintenant.to_datetime64(), side="right")
        fen = df.iloc[a:b]
        recos = decaler_lavage(fen, tarif, maintenant) + chauffe_eau_nuit(fen, tarif, maintenant)
        for r in recos:
            sc = r["sous_compteur"]
            # Un cycle déjà décalé, revu une heure plus tard (souvent coupé au bord de la fenêtre) : on l'ignore.
            if any(r["ts_debut"] < f and d < r["ts_fin"] for d, f in deja[sc]):
                continue
            deja[sc].append((r["ts_debut"], r["ts_fin"]))
            nb += 1
            nouveau = max(r["nouveau_debut"], libre[sc])
            libre[sc] = nouveau + (r["ts_fin"] - r["ts_debut"])
            col = f"sub_metering_{r['sous_compteur']}"
            plage = (df["ts"] >= r["ts_debut"]) & (df["ts"] < r["ts_fin"])
            kw = ((df.loc[plage, col] - 1).clip(lower=0) * KW).to_numpy()
            avant = df.loc[plage, "ts"]
            apres = avant - r["ts_debut"] + nouveau
            total.loc[avant.to_numpy()] -= kw
            ok = apres.isin(total.index).to_numpy()
            total.loc[apres[ok].to_numpy()] += kw[ok]
            attente.append((nouveau - r["ts_debut"]).total_seconds() / 3600)
    return total, {"actions_demandees": nb, "attente_moyenne_h": round(float(np.mean(attente)), 1)}


def _decalable(df: pd.DataFrame, tarif: Tarif) -> pd.Series:
    """Puissance (kW) décalable consommée en HP : les cycles de lavage et de chauffe-eau.

    Même définition que les règles (cycles repérés par _cycles, moins 1 Wh/min de fond),
    pour que C et D décalent la même énergie que B pourrait décaler : seul le « comment » change.
    """
    d = df.reset_index(drop=True)
    hp = ~((d["ts"].dt.hour >= tarif.hc_debut) | (d["ts"].dt.hour < tarif.hc_fin))
    kw = pd.Series(0.0, index=d.index)
    for col, seuil, duree in [("sub_metering_2", 8, 15), ("sub_metering_3", 10, 20)]:
        for a, b in _cycles(d[col], d["ts"], seuil=seuil, duree_min=duree):
            kw.loc[a:b] += ((d.loc[a:b, col] - 1).clip(lower=0) * KW).to_numpy()
    return kw.where(hp, 0).set_axis(d["ts"])


def tout_decaler(df: pd.DataFrame, tarif: Tarif) -> tuple[pd.Series, dict]:
    total = df.set_index("ts")["global_active_power"].copy()
    kw = _decalable(df, tarif)
    total -= kw.fillna(0)
    par_jour = (kw.fillna(0) / 60).groupby(kw.index.normalize()).sum()  # kWh
    for jour, kwh in par_jour.items():
        # toute l'énergie est relancée à 22 h, à 2 kW (puissance d'un chauffe-eau), jusqu'à épuisement
        n = int(round(kwh / 2 * 60))
        idx = pd.date_range(jour + pd.Timedelta(hours=22), periods=n, freq="min")
        idx = idx[idx.isin(total.index)]
        total.loc[idx] += 2.0
    return total, {"actions_demandees": int((par_jour > 0).sum()), "attente_moyenne_h": None}


def lineaire(df: pd.DataFrame, tarif: Tarif, plafond_kw: float) -> tuple[pd.Series, dict]:
    """Même énergie que « tout décaler », mais répartie par un programme linéaire sous un plafond."""
    total = df.set_index("ts")["global_active_power"].copy()
    kw = _decalable(df, tarif)
    total -= kw.fillna(0)
    heures = total.resample("h").mean()
    par_jour = (kw.fillna(0) / 60).groupby(kw.index.normalize()).sum()
    duree = 0.0
    for jour, kwh in par_jour.items():
        creuses = pd.date_range(jour + pd.Timedelta(hours=22), periods=8, freq="h")
        base = heures.reindex(creuses).fillna(0).to_numpy()
        marge = np.clip(plafond_kw - base, 0, None)
        if kwh <= 0 or marge.sum() < kwh:
            marge = marge + (kwh - marge.sum() + 0.01) / 8  # plafond impossible : on le relâche un peu
        t0 = time.perf_counter()
        # Variables : kWh mis dans chacune des 8 heures creuses. Coût identique (prix HC) :
        # on minimise la puissance de pointe en ajoutant une variable « pic » p, x_i + base_i ≤ p.
        c = np.r_[np.zeros(8), 1.0]
        a_ub = np.c_[np.eye(8), -np.ones(8)]
        b_ub = -base
        res = linprog(
            c,
            A_ub=a_ub,
            b_ub=b_ub,
            A_eq=[np.r_[np.ones(8), 0]],
            b_eq=[kwh],
            bounds=[(0, m) for m in marge] + [(0, None)],
            method="highs",
        )
        duree += time.perf_counter() - t0
        for h, x in zip(creuses, res.x[:8], strict=True):
            idx = pd.date_range(h, periods=60, freq="min")
            idx = idx[idx.isin(total.index)]
            total.loc[idx] += x  # x kWh sur 1 h = x kW de plus pendant l'heure
    return total, {
        "actions_demandees": int((par_jour > 0).sum()),
        "attente_moyenne_h": None,
        "calcul_s": round(duree, 2),
    }


def main() -> None:
    tarif = Tarif()
    df = minutes("2009-01-01", "2009-12-31 23:59")
    df[["sub_metering_2", "sub_metering_3"]] = df[["sub_metering_2", "sub_metering_3"]].fillna(0)
    ref = df.set_index("ts")["global_active_power"]
    plafond = float(ref.resample("h").mean().quantile(0.99))

    lignes = [{"strategie": "A. Ne rien faire", **_cout_et_pics(ref, tarif), "actions_demandees": 0}]
    for nom, f in [
        ("B. 3 règles explicables (retenu)", lambda: regles(df, tarif)),
        ("C. Tout décaler à 22 h", lambda: tout_decaler(df, tarif)),
        ("D. Optimisation linéaire sous plafond", lambda: lineaire(df, tarif, plafond)),
    ]:
        t0 = time.perf_counter()
        total, infos = f()
        lignes.append(
            {
                "strategie": nom,
                **_cout_et_pics(total, tarif),
                **infos,
                "temps_total_s": round(time.perf_counter() - t0, 1),
            }
        )
    t = pd.DataFrame(lignes)
    t["gain_eur_an"] = (t.loc[0, "cout_eur"] - t["cout_eur"]).round(2)
    maxi = t["gain_eur_an"].max()
    t["part_du_gain_max_pct"] = (t["gain_eur_an"] / maxi * 100).round(0)
    print(f"Plafond utilisé pour D : {plafond:.2f} kW (99e centile des heures de 2009)")
    ecrire(t, "optimiseur_strategies")


if __name__ == "__main__":
    main()
