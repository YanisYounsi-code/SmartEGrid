"""Mesures qui justifient les choix de l'API et du dashboard.

    DATABASE_URL=postgresql://…  uv run python -m analyses.comparatifs.api_dashboard

1. Cache de l'API (memo) : temps d'une réponse sans cache et avec cache.
2. Pas de temps envoyé au dashboard : minute ou heure (taille du JSON, temps du graphique Plotly).
3. Client HTTP du dashboard : nouvelle connexion à chaque appel, ou connexion gardée ouverte.
Les choix de framework (FastAPI, Streamlit) sont comparés par critères dans docs/COMPARATIFS.md.
"""

import json
import statistics
import subprocess
import sys
import time

import httpx
import pandas as pd
import plotly.graph_objects as go

from analyses.comparatifs.commun import ecrire
from api import donnees


def _mediane_ms(f, n=15) -> float:
    t = []
    for _ in range(n):
        t0 = time.perf_counter()
        f()
        t.append((time.perf_counter() - t0) * 1000)
    return round(statistics.median(t[1:]), 2)


def cache() -> pd.DataFrame:
    appel = ("2009-01-12T00:00", "2009-01-25T23:00", "heure", "les_deux")

    def sans():
        donnees.vider_cache()
        donnees.consommation(*appel)

    return pd.DataFrame(
        [
            {"cas": "Sans cache (chaque appel va à PostgreSQL)", "mediane_ms": _mediane_ms(sans)},
            {"cas": "Avec cache memo(4 s) (retenu)", "mediane_ms": _mediane_ms(lambda: donnees.consommation(*appel))},
        ]
    )


def pas() -> pd.DataFrame:
    lignes = []
    for nom, p in [("minute", "minute"), ("heure (retenu pour 2 semaines)", "heure")]:
        donnees.vider_cache()
        t0 = time.perf_counter()
        r = donnees.consommation("2009-01-12T00:00", "2009-01-25T23:59", p, "les_deux")
        t_api = (time.perf_counter() - t0) * 1000
        corps = json.dumps(r)
        points = sum(len(v) for v in r["series"].values())
        t0 = time.perf_counter()
        fig = go.Figure()
        for sc, pts in r["series"].items():
            fig.add_scatter(x=[q["ts"] for q in pts], y=[q["puissance_kw"] for q in pts], name=sc)
        taille_fig = len(fig.to_json())
        t_fig = (time.perf_counter() - t0) * 1000
        lignes.append(
            {
                "pas": nom,
                "points": points,
                "json_api_ko": round(len(corps) / 1000),
                "temps_api_ms": round(t_api),
                "figure_plotly_ko": round(taille_fig / 1000),
                "temps_figure_ms": round(t_fig),
            }
        )
    return pd.DataFrame(lignes)


def client_http() -> pd.DataFrame:
    serveur = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api.main:app", "--port", "8765", "--log-level", "warning"]
    )
    try:
        for _ in range(50):
            try:
                httpx.get("http://127.0.0.1:8765/etat")
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        url = "http://127.0.0.1:8765/etat"
        client = httpx.Client()
        return pd.DataFrame(
            [
                {"client": "Nouvelle connexion à chaque appel", "mediane_ms": _mediane_ms(lambda: httpx.get(url), 40)},
                {
                    "client": "Client gardé ouvert, st.cache_resource (retenu)",
                    "mediane_ms": _mediane_ms(lambda: client.get(url), 40),
                },
            ]
        )
    finally:
        serveur.terminate()


def main() -> None:
    ecrire(cache(), "api_cache")
    ecrire(pas(), "api_pas_de_temps")
    ecrire(client_http(), "dashboard_client_http")


if __name__ == "__main__":
    main()
