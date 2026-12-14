"""Crée (ou recrée) toutes les tables, sans psql : utile sous Windows.

    uv run python -m db.creer --oui

ATTENTION : schema.sql et entrepot.sql commencent par tout effacer (DROP). Sur une base déjà
remplie, il faudra relancer ensuite `uv run python -m pipeline.nettoyage`. D'où l'option --oui.
"""

import argparse
from pathlib import Path

from sqlalchemy import Connection

from db.connexion import engine, url

DOSSIER = Path(__file__).resolve().parent
FICHIERS = ("schema.sql", "entrepot.sql")


def creer(cx: Connection) -> None:
    """Exécute les deux scripts SQL tels quels (exec_driver_sql : les « :: » du SQL restent intacts)."""
    for f in FICHIERS:
        cx.exec_driver_sql((DOSSIER / f).read_text(encoding="utf-8"))


def main() -> None:
    p = argparse.ArgumentParser(description="Crée les tables SmartEGrid (efface les anciennes).")
    p.add_argument("--oui", action="store_true", help="confirme l'effacement des tables existantes")
    args = p.parse_args()
    if not url():
        raise SystemExit("DATABASE_URL manque : copie .env.example en .env et mets l'adresse de la base.")
    if not args.oui:
        raise SystemExit("Cette commande EFFACE les tables existantes. Relance avec --oui pour confirmer.")
    with engine().begin() as cx:
        creer(cx)
    print("Tables créées : schéma public (application) et schéma dw (entrepôt).")


if __name__ == "__main__":
    main()
