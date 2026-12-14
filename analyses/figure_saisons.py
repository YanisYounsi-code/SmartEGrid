"""Figure du rapport : consommation moyenne par heure de la journée, une courbe par saison.

    uv run python -m analyses.figure_saisons

Les données viennent de l'entrepôt (dw.fait_consommation, scénario « historique » = 2006-2010).
Le script écrit data/figure_saisons.html et l'ouvre dans le navigateur : l'icône appareil photo,
en haut à droite du graphique, télécharge le PNG (en haute définition).
"""

import webbrowser
from pathlib import Path

import pandas as pd
import plotly.express as px
from sqlalchemy import text

from db.connexion import engine

# Une heure de l'entrepôt = l'énergie (kWh) de cette heure-là, toutes zones confondues.
# On la divise par le nombre de jours : on obtient des kWh par heure, c'est-à-dire une puissance
# moyenne en kW.
SQL = """
SELECT d.saison,
       f.heure_id                                     AS heure,
       SUM(f.energie_kwh) / COUNT(DISTINCT f.date_id) AS kw_moyen
FROM dw.fait_consommation f
JOIN dw.dim_date d     USING (date_id)
JOIN dw.dim_scenario s USING (scenario_id)
WHERE s.code = 'historique'
GROUP BY d.saison, f.heure_id
ORDER BY d.saison, f.heure_id
"""

SAISONS = ["hiver", "printemps", "été", "automne"]
COULEURS = {"hiver": "#3B6FB6", "printemps": "#6BAA75", "été": "#F28D64", "automne": "#B5651D"}
SORTIE = Path("data/figure_saisons.html")


def main() -> None:
    with engine().connect() as cx:
        df = pd.read_sql(text(SQL), cx)
    print(df.pivot(index="heure", columns="saison", values="kw_moyen")[SAISONS].round(2).to_string())

    fig = px.line(
        df,
        x="heure",
        y="kw_moyen",
        color="saison",
        category_orders={"saison": SAISONS},
        color_discrete_map=COULEURS,
        markers=True,
        labels={"heure": "Heure de la journée", "kw_moyen": "Puissance moyenne (kW)", "saison": "Saison"},
        title="Consommation moyenne par heure et par saison (Sceaux, 2006-2010)",
    )
    fig.add_vrect(x0=-0.5, x1=5.5, fillcolor="#DAB9B6", opacity=0.25, line_width=0)  # heures creuses
    fig.add_vrect(x0=21.5, x1=23.5, fillcolor="#DAB9B6", opacity=0.25, line_width=0)
    fig.add_annotation(x=2.5, y=1, yref="paper", text="heures creuses", showarrow=False)
    fig.update_layout(template="simple_white", xaxis={"dtick": 2}, legend={"title": None})
    SORTIE.parent.mkdir(exist_ok=True)
    fig.write_html(
        SORTIE,
        include_plotlyjs=True,  # le fichier marche hors ligne
        config={"toImageButtonOptions": {"format": "png", "filename": "figure2_saisons", "scale": 2}},
    )
    print(f"\nFigure écrite dans {SORTIE}. Clique sur l'appareil photo pour le PNG.")
    webbrowser.open(SORTIE.resolve().as_uri())


if __name__ == "__main__":
    main()
