"""Tableau du rapport : bilan avant / après SmartEGrid sur la période déjà simulée.

    uv run python -m analyses.bilan

Compare les deux scénarios de mesures_live : « reference » (ce qui s'est passé) et « optimise »
(après les recommandations appliquées). Affiche le tableau et l'écrit dans data/bilan.csv
(s'ouvre dans Excel ou se colle dans Word).
"""

from pathlib import Path

import pandas as pd
from sqlalchemy import text

from db.connexion import engine

# v_conso_horaire donne, pour chaque heure et chaque scénario, l'énergie et le coût (prix HP ou HC
# de l'heure). On y ajoute la période tarifaire pour calculer la part en heures pleines.
SQL = """
SELECT v.scenario,
       MIN(v.heure)                                        AS debut,
       MAX(v.heure)                                        AS fin,
       SUM(v.energie_kwh)                                  AS energie_kwh,
       SUM(v.energie_kwh) FILTER (WHERE t.periode = 'HP')
         / NULLIF(SUM(v.energie_kwh), 0) * 100             AS part_hp_pct,
       SUM(v.cout_eur)                                     AS cout_eur,
       MAX(v.puissance_moy_kw)                             AS pic_horaire_kw
FROM v_conso_horaire v
JOIN tarifs t ON t.prix_kwh = prix_a(v.heure)
GROUP BY v.scenario
"""


def main() -> None:
    with engine().connect() as cx:
        df = pd.read_sql(text(SQL), cx).set_index("scenario")
    if df.empty:
        raise SystemExit("mesures_live est vide : lance d'abord le simulateur.")
    ref, opt = df.loc["reference"], df.loc["optimise"]
    lignes = [
        ("Énergie (kWh)", ref.energie_kwh, opt.energie_kwh),
        ("Part en heures pleines (%)", ref.part_hp_pct, opt.part_hp_pct),
        ("Coût (€)", ref.cout_eur, opt.cout_eur),
        ("Pic horaire (kW)", ref.pic_horaire_kw, opt.pic_horaire_kw),
    ]
    bilan = pd.DataFrame(lignes, columns=["Indicateur", "Sans SmartEGrid", "Avec SmartEGrid"])
    bilan["Écart"] = bilan["Avec SmartEGrid"] - bilan["Sans SmartEGrid"]
    bilan["Écart (%)"] = bilan["Écart"] / bilan["Sans SmartEGrid"] * 100
    bilan = bilan.round(2)
    print(f"Période simulée : {ref.debut:%d/%m/%Y %H h} → {ref.fin:%d/%m/%Y %H h}\n")
    print(bilan.to_string(index=False))
    sortie = Path("data/bilan.csv")
    sortie.parent.mkdir(exist_ok=True)
    bilan.to_csv(sortie, index=False, sep=";", decimal=",", encoding="utf-8-sig")  # format Excel français
    print(f"\nTableau écrit dans {sortie}.")


if __name__ == "__main__":
    main()
