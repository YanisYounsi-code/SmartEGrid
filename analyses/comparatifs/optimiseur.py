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

from analyses.comparatifs.commun import ecrire, minutes

# Les deux stratégies « borne maximale » ont leur propre fichier, avec leur explication :
from ia.modeles_testes.optimiseur.optimisation_lineaire import lineaire  # noqa: E402
from ia.modeles_testes.optimiseur.tout_decaler_22h import tout_decaler  # noqa: E402
from optimiseur.recommandations import Tarif, chauffe_eau_nuit, decaler_lavage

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
