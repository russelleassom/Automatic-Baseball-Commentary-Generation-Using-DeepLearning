"""Chadwick register: links Retrosheet, MLB, Baseball-Reference and FanGraphs player ids."""
from .common import DATA, download_all

BASE = "https://raw.githubusercontent.com/chadwickbureau/register/master/data"
FOLDER = DATA / "chadwick"


def download():
    download_all([(f"{BASE}/people-{c}.csv", FOLDER / f"people-{c}.csv") for c in "0123456789abcdef"])


def load(con):
    con.execute("CREATE SCHEMA IF NOT EXISTS ref")
    con.execute("""
        CREATE OR REPLACE TABLE ref.player_ids AS
        SELECT key_retro AS retro_id, CAST(key_mlbam AS INTEGER) AS mlb_id,
               key_bbref AS bbref_id, key_fangraphs AS fangraphs_id,
               name_first AS first_name, name_last AS last_name,
               CAST(birth_year AS INTEGER) AS birth_year,
               CAST(mlb_played_first AS INTEGER) AS mlb_first, CAST(mlb_played_last AS INTEGER) AS mlb_last
        FROM read_csv(?, header=true, all_varchar=true)
        WHERE key_retro IS NOT NULL OR key_mlbam IS NOT NULL""", [str(FOLDER / "people-*.csv")])
