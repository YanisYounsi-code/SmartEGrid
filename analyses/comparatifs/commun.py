"""Outils partagés par les scripts de comparaison (chargement des données, chronomètre, sortie)."""

import time
from contextlib import contextmanager
from pathlib import Path

import pandas as pd

RACINE = Path(__file__).resolve().parents[2]
PARQUET = RACINE / "data" / "mesures.parquet"
SORTIE = RACINE / "docs" / "comparatifs"


def minutes(debut=None, fin=None) -> pd.DataFrame:
    """Les minutes nettoyées (data/mesures.parquet, produit par pipeline/nettoyage.py)."""
    if not PARQUET.exists():
        raise SystemExit(
            "data/mesures.parquet manque : lancer d'abord  uv run python -m pipeline.nettoyage --sans-base"
        )
    df = pd.read_parquet(PARQUET)
    # float64 comme ce que renvoie PostgreSQL : le simulateur ajoute des kW en float64
    df = df.astype({c: "float64" for c in df.columns if c != "ts"})
    if debut is not None:
        df = df[df["ts"] >= pd.Timestamp(debut)]
    if fin is not None:
        df = df[df["ts"] <= pd.Timestamp(fin)]
    return df.reset_index(drop=True)


@contextmanager
def chrono(resultat: dict, cle: str):
    """with chrono(d, "fit_s"): ...  → d["fit_s"] = durée en secondes."""
    t0 = time.perf_counter()
    yield
    resultat[cle] = round(time.perf_counter() - t0, 3)


def ecrire(df: pd.DataFrame, nom: str) -> None:
    """Écrit le tableau en CSV (format Excel français) et l'affiche."""
    SORTIE.mkdir(parents=True, exist_ok=True)
    df.to_csv(SORTIE / f"{nom}.csv", index=False, sep=";", decimal=",", encoding="utf-8-sig")
    print(f"\n== {nom} ==")
    print(df.to_string(index=False))
