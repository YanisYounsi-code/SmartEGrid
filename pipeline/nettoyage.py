"""Nettoyage du dataset UCI et chargement dans PostgreSQL (étape 4).

Ce que fait le script, dans l'ordre :
1. lire  data/household_power_consumption.txt  (≈ 2 millions de lignes, une par minute) ;
2. nettoyer : « ? » devient une valeur vide, Date + Time deviennent un seul horodatage ;
3. compléter le calendrier : chaque minute existe, une minute absente reste VIDE (on n'invente rien) ;
4. sauver  data/mesures.parquet  (se relit en moins d'une seconde) ;
5. envoyer le tout dans la table  mesures  avec COPY (le moyen le plus rapide de remplir PostgreSQL) ;
6. remplir l'entrepôt en étoile avec  SELECT dw.charger().

Lancer :
    uv run python -m pipeline.nettoyage              # tout
    uv run python -m pipeline.nettoyage --sans-base  # seulement le Parquet, sans toucher à Neon
"""

import argparse
import os
import time
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"
SOURCE = DATA / "household_power_consumption.txt"
PARQUET = DATA / "mesures.parquet"

# Noms du CSV → noms de la table mesures (db/schema.sql)
COLONNES = {
    "Global_active_power": "global_active_power",  # kW
    "Global_reactive_power": "global_reactive_power",  # kW
    "Voltage": "voltage",  # V
    "Global_intensity": "global_intensity",  # A
    "Sub_metering_1": "sub_metering_1",  # Wh sur la minute : cuisine
    "Sub_metering_2": "sub_metering_2",  # Wh sur la minute : buanderie
    "Sub_metering_3": "sub_metering_3",  # Wh sur la minute : chauffe-eau + clim
}


def lire_csv(chemin: Path) -> pd.DataFrame:
    """Lit le fichier brut. Les « ? » du dataset deviennent NaN (valeur manquante)."""
    df = pd.read_csv(
        chemin,
        sep=";",
        na_values=["?"],
        dtype={c: "float32" for c in COLONNES},  # float32 : moitié moins de mémoire, assez précis
    )
    # « 16/12/2006 » + « 17:24:00 » → 2006-12-16 17:24:00. Donner le format évite que pandas devine
    # (et qu'il confonde jour et mois), et c'est beaucoup plus rapide.
    df["ts"] = pd.to_datetime(df["Date"] + " " + df["Time"], format="%d/%m/%Y %H:%M:%S")
    return df.drop(columns=["Date", "Time"]).rename(columns=COLONNES)


def nettoyer(df: pd.DataFrame) -> pd.DataFrame:
    """Trie, supprime les doublons et ajoute les minutes absentes (vides)."""
    df = df.drop_duplicates(subset="ts").sort_values("ts").set_index("ts")
    toutes_les_minutes = pd.date_range(df.index.min(), df.index.max(), freq="min", name="ts")
    df = df.reindex(toutes_les_minutes)  # une minute absente du fichier devient une ligne de NaN
    # Valeurs impossibles (négatives) → manquantes
    df = df.mask(df < 0)
    return df.reset_index()[["ts", *COLONNES.values()]]


def resume(df: pd.DataFrame) -> str:
    vides = df["global_active_power"].isna()
    return (
        f"{len(df):_} minutes du {df['ts'].min():%d/%m/%Y} au {df['ts'].max():%d/%m/%Y}, "
        f"{vides.sum():_} vides ({vides.mean():.2%}), "
        f"puissance moyenne {df['global_active_power'].mean():.2f} kW"
    ).replace("_", " ")


def url_psycopg() -> str:
    """Lit DATABASE_URL dans .env. psycopg veut « postgresql:// », SQLAlchemy « postgresql+psycopg:// »."""
    from dotenv import load_dotenv

    load_dotenv()
    return os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")


def charger_en_base(df: pd.DataFrame) -> None:
    import psycopg

    colonnes = ", ".join(df.columns)
    # NaN → None, pour que PostgreSQL reçoive un vrai NULL
    lignes = df.astype(object).where(df.notna(), None).itertuples(index=False, name=None)
    with psycopg.connect(url_psycopg()) as cx:
        cx.execute("TRUNCATE mesures")  # relançable : on repart de zéro
        with cx.cursor().copy(f"COPY mesures ({colonnes}) FROM STDIN") as copie:
            for i, ligne in enumerate(lignes, 1):
                copie.write_row(ligne)
                if i % 250_000 == 0:
                    print(f"   … {i:_} lignes envoyées".replace("_", " "))
        print("   Remplissage de l'entrepôt en étoile…")
        print("  ", cx.execute("SELECT dw.charger()").fetchone()[0])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sans-base", action="store_true", help="ne fait que le fichier Parquet")
    args = parser.parse_args()

    t0 = time.perf_counter()
    if PARQUET.exists() and PARQUET.stat().st_mtime > SOURCE.stat().st_mtime:
        print("1-4. Parquet déjà à jour, relu directement")
        df = pd.read_parquet(PARQUET)
    else:
        print("1. Lecture du CSV (15 à 30 s)…")
        df = lire_csv(SOURCE)
        print("2-3. Nettoyage…")
        df = nettoyer(df)
        print(f"4. Sauvegarde {PARQUET.name}")
        df.to_parquet(PARQUET, index=False)
    print("  ", resume(df))

    if not args.sans_base:
        print("5. Envoi dans PostgreSQL (1 à 3 min selon la connexion)…")
        charger_en_base(df)
    print(f"Terminé en {time.perf_counter() - t0:.0f} s")


if __name__ == "__main__":
    main()
