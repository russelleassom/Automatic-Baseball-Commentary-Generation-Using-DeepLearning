"""Download Retrosheet CSVs and load them into the `retro` schema."""
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

from .common import DATA, download_all, http_get

BASE = "https://www.retrosheet.org/downloads"
ZIPS = DATA / "retrosheet" / "zips"
DAILY = ["allplayers", "gameinfo", "teamstats", "batting", "pitching", "fielding"]
BIO = {"biofile0": "people", "ballparks0": "ballparks", "teams0": "teams",
       "managers0": "managers", "coaches0": "coaches", "umpires0": "umpires",
       "relatives": "relatives"}

# Columns holding numbers, per table. Everything else is text.
NUMERIC = {
    "allplayers": r"g|g_\w+|season",
    "gameinfo": r"number|innings|timeofgame|attendance|temp|windspeed|vruns|hruns|season",
    "teamstats": r"inn\d+|lob|[bpd]_\w+|number|win|loss|tie",
    "batting": r"b_\w+|dh|ph|pr|number|win|loss|tie",
    "pitching": r"p_\w+|wp|lp|save|number|win|loss|tie",
    "fielding": r"d_\w+|number|win|loss|tie",
}
PLAYS_TEXT = (
    r"gid|event|site|batteam|pitteam|batter|pitcher|bathand|pithand|count|pitches"
    r"|[bp]r[123]_(pre|post)|lob_id[123]|p?run(_b|[123])"
    r"|(sb|cs)[23h]_id|l[1-9]|f[2-9]|fseq|loc|hittype|ump\w+|gametype|pbp"
)


# Non-numeric entries in numeric columns, stored as NULL. '?' is unknown, 'x' is a half-inning
# that was not played, and the other gameinfo ones are one-off notes in the source.
NOT_NUMBERS = {
    "gameinfo": ["?", "unknown", "hot", "cool", "1-5", "<1000", "6500?"],
    "teamstats": ["?", "x", "X"],
}


def column_sql(table, name):
    q = f'"{name}"'
    if name == "date" or (table == "allplayers" and name in ("first_g", "last_g")):
        return f"CAST(strptime(nullif({q}, '0'), '%Y%m%d') AS DATE) AS {q}"
    if table == "plays":
        numeric = not re.fullmatch(PLAYS_TEXT, name)
    else:
        numeric = bool(re.fullmatch(NUMERIC.get(table, r"(?!)"), name))
    if not numeric:
        return q
    markers = ", ".join(f"'{m}'" for m in NOT_NUMBERS.get(table, ["?"]))
    return f"CAST(CASE WHEN {q} NOT IN ({markers}) THEN {q} END AS INTEGER) AS {q}"


def load_csv(con, table, path, append=False):
    """Casts are strict: an unexpected value stops the load rather than becoming NULL."""
    with open(path, encoding="utf-8-sig") as f:
        header = f.readline().strip().replace('"', "").split(",")
    cols = ", ".join(column_sql(table, c) for c in header)
    if table == "plays":
        cols = "CAST(substr(gid, 4, 4) AS INTEGER) AS season, " + cols
    select = (f"SELECT {cols} FROM read_csv(?, header=true, all_varchar=true, "
              "delim=',', quote='\"', escape='\"')")
    verb = f"INSERT INTO retro.{table} BY NAME" if append else f"CREATE OR REPLACE TABLE retro.{table} AS"
    con.execute(f"{verb} {select}", [str(path)])


def _extract(zip_path, member, folder):
    out = Path(folder) / "data.csv"
    with zipfile.ZipFile(zip_path) as z, z.open(member) as src, open(out, "wb") as dst:
        shutil.copyfileobj(src, dst, 1 << 20)
    return out


def load_ejections(con, path):
    """An inning of -1 (unknown) becomes NULL; role is spelled out where Retrosheet documents the code."""
    con.execute("""
        CREATE OR REPLACE TABLE retro.ejections AS
        SELECT GAMEID AS gid, CAST(strptime(DATE, '%m/%d/%Y') AS DATE) AS date,
               coalesce(CAST(DH AS INTEGER), 0) AS number, EJECTEE AS id, EJECTEENAME AS name, TEAM AS team,
               CASE JOB WHEN 'P' THEN 'player' WHEN 'M' THEN 'manager' WHEN 'C' THEN 'coach' ELSE JOB END AS role,
               UMPIRE AS umpire_id, UMPIRENAME AS umpire, nullif(CAST(INNING AS INTEGER), -1) AS inning,
               REASON AS reason
        FROM read_csv(?, header=true, all_varchar=true)""", [str(path)])


def play_seasons():
    page = http_get(f"{BASE}/plays.html").decode("utf-8", "replace")
    return sorted(set(re.findall(r"(\d{4})plays\.zip", page)))


def download():
    jobs = [(f"{BASE}/{n}.zip", ZIPS / f"{n}.zip") for n in DAILY + ["biodata"]]
    jobs.append(("https://www.retrosheet.org/ejections.zip", ZIPS / "ejections.zip"))
    jobs += [(f"{BASE}/plays/{y}plays.zip", ZIPS / "plays" / f"{y}plays.zip") for y in play_seasons()]
    download_all(jobs)


def load(con):
    con.execute("CREATE SCHEMA IF NOT EXISTS retro")
    con.execute("BEGIN")
    try:
        with tempfile.TemporaryDirectory(dir=DATA) as tmp:
            for name in DAILY:
                load_csv(con, name, _extract(ZIPS / f"{name}.zip", f"{name}.csv", tmp))
                print("loaded", name, flush=True)
            for member, table in BIO.items():
                load_csv(con, table, _extract(ZIPS / "biodata.zip", f"{member}.csv", tmp))
            load_ejections(con, _extract(ZIPS / "ejections.zip", "ejections.csv", tmp))
            seasons = sorted((ZIPS / "plays").glob("*plays.zip"))
            for i, z in enumerate(seasons):
                load_csv(con, "plays", _extract(z, z.stem + ".csv", tmp), append=i > 0)
            print(f"loaded plays ({len(seasons)} seasons)", flush=True)
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("CHECKPOINT")
