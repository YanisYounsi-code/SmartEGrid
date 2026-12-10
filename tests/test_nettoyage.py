"""Tests du nettoyage sur un mini-fichier au format UCI. Lancer : uv run pytest"""

from pipeline.nettoyage import lire_csv, nettoyer

ENTETE = (
    "Date;Time;Global_active_power;Global_reactive_power;Voltage;Global_intensity;"
    "Sub_metering_1;Sub_metering_2;Sub_metering_3\n"
)
EXTRAIT = (
    ENTETE
    + """16/12/2006;17:24:00;4.216;0.418;234.840;18.400;0.000;1.000;17.000
16/12/2006;17:25:00;?;?;?;?;?;?;
16/12/2006;17:27:00;5.374;0.498;233.290;23.000;0.000;2.000;17.000
16/12/2006;17:27:00;5.374;0.498;233.290;23.000;0.000;2.000;17.000
"""
)


def _df(tmp_path):
    f = tmp_path / "mini.txt"
    f.write_text(EXTRAIT)
    return nettoyer(lire_csv(f))


def test_horodatage_jour_mois(tmp_path):
    df = _df(tmp_path)
    assert str(df["ts"].iloc[0]) == "2006-12-16 17:24:00"  # 16 = jour, pas mois


def test_point_interrogation_devient_vide(tmp_path):
    df = _df(tmp_path)
    assert df.loc[df["ts"] == "2006-12-16 17:25:00", "global_active_power"].isna().all()


def test_minute_absente_ajoutee_vide_et_doublon_retire(tmp_path):
    df = _df(tmp_path)
    assert len(df) == 4  # 17:24, 17:25, 17:26 (ajoutée), 17:27 (doublon retiré)
    assert df.loc[df["ts"] == "2006-12-16 17:26:00", "voltage"].isna().all()
