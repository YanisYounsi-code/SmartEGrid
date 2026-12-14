"""Connexion à PostgreSQL, partagée par toutes les briques.

L'adresse vient de DATABASE_URL, lue dans le fichier .env (jamais commité).
Un seul « engine » par programme : SQLAlchemy y garde quelques connexions ouvertes
et les réutilise, ce qui évite de rouvrir une connexion à Neon à chaque requête.
"""

import os
from functools import lru_cache

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine

load_dotenv()


def url() -> str | None:
    """Adresse de la base au format SQLAlchemy (postgresql+psycopg://…), ou None si absente."""
    brute = os.getenv("DATABASE_URL")
    if not brute:
        return None
    if brute.startswith("postgresql://"):
        brute = brute.replace("postgresql://", "postgresql+psycopg://", 1)
    return brute.replace("&channel_binding=require", "")


@lru_cache
def engine() -> Engine:
    if not url():
        raise RuntimeError("DATABASE_URL manque : copie .env.example en .env et mets l'adresse Neon.")
    # pool_pre_ping : Neon s'endort après 5 min ; on vérifie la connexion avant de s'en servir.
    return create_engine(url(), pool_pre_ping=True)
