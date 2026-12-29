"""Fetch MLB Stats API game feeds and load pitch-level data into the `mlb` schema.

MLB's terms (http://gdx.mlb.com/components/copyright.txt) allow only individual,
non-commercial, non-bulk use without written authorization. `fetch` is sequential and
capped per run (see --max-games). `backfill` has no cap, so run it only if your use is
permitted; it keeps to a few connections and pauses between requests. Both cache on disk.
"""
import gzip
import json
import shutil
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

from .common import DATA, connect, http_get, write_atomic

API = "https://statsapi.mlb.com/api"
RAW = DATA / "mlb" / "raw"
GAME_TYPES = "R,A,F,D,L,W"  # regular season, All-Star and the four postseason rounds

TABLES = {
    "games": """game_pk INTEGER PRIMARY KEY, season INTEGER, game_date DATE, game_type VARCHAR,
        game_number INTEGER, doubleheader VARCHAR, retro_gid VARCHAR, away_team VARCHAR, home_team VARCHAR,
        away_team_id INTEGER, home_team_id INTEGER, away_score INTEGER, home_score INTEGER, venue VARCHAR,
        day_night VARCHAR, weather VARCHAR, temp INTEGER, wind VARCHAR""",
    "players": """mlb_id INTEGER PRIMARY KEY, name VARCHAR, bats VARCHAR, throws VARCHAR,
        position VARCHAR, birth_date DATE""",
    "plate_appearances": """game_pk INTEGER, at_bat_index INTEGER, inning INTEGER, top_bot VARCHAR,
        batter_id INTEGER, pitcher_id INTEGER, bat_side VARCHAR, pitch_hand VARCHAR, event VARCHAR,
        event_type VARCHAR, description VARCHAR, rbi INTEGER, balls INTEGER, strikes INTEGER, outs INTEGER,
        away_score INTEGER, home_score INTEGER, is_scoring BOOLEAN, start_time TIMESTAMP, end_time TIMESTAMP,
        PRIMARY KEY (game_pk, at_bat_index)""",
    # balls/strikes/outs in `pitches` are the count BEFORE the pitch.
    "pitches": """game_pk INTEGER, at_bat_index INTEGER, pitch_number INTEGER, play_id VARCHAR,
        inning INTEGER, top_bot VARCHAR, batter_id INTEGER, pitcher_id INTEGER, bat_side VARCHAR,
        pitch_hand VARCHAR, balls INTEGER, strikes INTEGER, outs INTEGER, call_code VARCHAR, call VARCHAR,
        is_strike BOOLEAN, is_ball BOOLEAN, is_in_play BOOLEAN, pitch_type VARCHAR, pitch_name VARCHAR,
        start_speed DOUBLE, end_speed DOUBLE, spin_rate INTEGER, spin_direction INTEGER, extension DOUBLE,
        plate_time DOUBLE, zone INTEGER, plate_x DOUBLE, plate_z DOUBLE, sz_top DOUBLE, sz_bot DOUBLE,
        break_horizontal DOUBLE, break_vertical DOUBLE, break_vertical_induced DOUBLE, pfx_x DOUBLE, pfx_z DOUBLE,
        x0 DOUBLE, y0 DOUBLE, z0 DOUBLE, vx0 DOUBLE, vy0 DOUBLE, vz0 DOUBLE, ax DOUBLE, ay DOUBLE, az DOUBLE,
        launch_speed DOUBLE, launch_angle DOUBLE, hit_distance DOUBLE, trajectory VARCHAR, hardness VARCHAR,
        hit_location VARCHAR, hit_x DOUBLE, hit_y DOUBLE, start_time TIMESTAMP,
        PRIMARY KEY (game_pk, at_bat_index, pitch_number)""",
    # Steals, substitutions, mound visits and everything else that is not a pitch.
    "actions": """game_pk INTEGER, at_bat_index INTEGER, event_index INTEGER, inning INTEGER, top_bot VARCHAR,
        type VARCHAR, event VARCHAR, event_type VARCHAR, description VARCHAR, player_id INTEGER,
        start_time TIMESTAMP, PRIMARY KEY (game_pk, at_bat_index, event_index)""",
}


def create_tables(con):
    con.execute("CREATE SCHEMA IF NOT EXISTS mlb")
    for name, cols in TABLES.items():
        con.execute(f"CREATE TABLE IF NOT EXISTS mlb.{name} ({cols})")


def _ts(value):
    return value.rstrip("Z") if value else None


def parse_game(feed):
    """Turn one live feed into {table: [row dict]}."""
    gd, live, pk = feed["gameData"], feed["liveData"], feed["gamePk"]
    game, when, teams = gd["game"], gd["datetime"], gd["teams"]
    weather, line = gd.get("weather", {}), live["linescore"]["teams"]
    # Retrosheet game id: home team, date, then 0 for a single game or 1/2 in a doubleheader.
    number = 0 if game["doubleHeader"] == "N" else game["gameNumber"]
    gid = f"{teams['home']['teamCode'].upper()}{when['officialDate'].replace('-', '')}{number}"
    temp = weather.get("temp")
    out = {t: [] for t in TABLES}
    out["games"].append(dict(
        game_pk=pk, season=int(game["season"]), game_date=when["officialDate"], game_type=game["type"],
        game_number=game["gameNumber"], doubleheader=game["doubleHeader"], retro_gid=gid,
        away_team=teams["away"]["abbreviation"], home_team=teams["home"]["abbreviation"],
        away_team_id=teams["away"]["id"], home_team_id=teams["home"]["id"],
        away_score=line["away"].get("runs"), home_score=line["home"].get("runs"),
        venue=gd["venue"]["name"], day_night=when.get("dayNight"), weather=weather.get("condition"),
        temp=int(temp) if temp and temp.lstrip("-").isdigit() else None, wind=weather.get("wind")))
    for p in gd["players"].values():
        out["players"].append(dict(
            mlb_id=p["id"], name=p["fullName"], bats=p.get("batSide", {}).get("code"),
            throws=p.get("pitchHand", {}).get("code"),
            position=p.get("primaryPosition", {}).get("abbreviation"), birth_date=p.get("birthDate")))
    for play in live["plays"]["allPlays"]:
        about, res, m, cnt = play["about"], play["result"], play["matchup"], play["count"]
        where = dict(game_pk=pk, at_bat_index=about["atBatIndex"], inning=about["inning"],
                     top_bot=about["halfInning"])
        who = dict(batter_id=m["batter"]["id"], pitcher_id=m["pitcher"]["id"],
                   bat_side=m.get("batSide", {}).get("code"), pitch_hand=m.get("pitchHand", {}).get("code"))
        out["plate_appearances"].append(dict(
            where, **who, event=res.get("event"), event_type=res.get("eventType"),
            description=res.get("description"), rbi=res.get("rbi"), balls=cnt["balls"], strikes=cnt["strikes"],
            outs=cnt["outs"], away_score=res.get("awayScore"), home_score=res.get("homeScore"),
            is_scoring=about.get("isScoringPlay"), start_time=_ts(about.get("startTime")),
            end_time=_ts(about.get("endTime"))))
        before = None  # count after the previous event in this plate appearance
        for e in play["playEvents"]:
            d, after = e["details"], e.get("count", {})
            if not e["isPitch"]:
                out["actions"].append(dict(
                    where, event_index=e["index"], type=e["type"], event=d.get("event"),
                    event_type=d.get("eventType"), description=d.get("description"),
                    player_id=e.get("player", {}).get("id"), start_time=_ts(e.get("startTime"))))
                # Older feeds sometimes put the plate appearance's final count on a mid-PA note.
                if after and after["balls"] < 4 and after["strikes"] < 3 and after["outs"] < 3:
                    before = after
                continue
            pd, hit = e.get("pitchData", {}), e.get("hitData", {})
            c, b, hc = pd.get("coordinates", {}), pd.get("breaks", {}), hit.get("coordinates", {})
            call, kind = d.get("call", {}), d.get("type", {})
            start = before or {"balls": 0, "strikes": 0, "outs": after.get("outs")}
            out["pitches"].append(dict(
                where, **who, pitch_number=e["pitchNumber"], play_id=e.get("playId"),
                balls=start.get("balls"), strikes=start.get("strikes"), outs=start.get("outs"),
                call_code=call.get("code"), call=call.get("description"), is_strike=d.get("isStrike"),
                is_ball=d.get("isBall"), is_in_play=d.get("isInPlay"), pitch_type=kind.get("code"),
                pitch_name=kind.get("description"), start_speed=pd.get("startSpeed"),
                end_speed=pd.get("endSpeed"), spin_rate=b.get("spinRate"), spin_direction=b.get("spinDirection"),
                extension=pd.get("extension"), plate_time=pd.get("plateTime"), zone=pd.get("zone"),
                plate_x=c.get("pX"), plate_z=c.get("pZ"), sz_top=pd.get("strikeZoneTop"),
                sz_bot=pd.get("strikeZoneBottom"), break_horizontal=b.get("breakHorizontal"),
                break_vertical=b.get("breakVertical"), break_vertical_induced=b.get("breakVerticalInduced"),
                pfx_x=c.get("pfxX"), pfx_z=c.get("pfxZ"), x0=c.get("x0"), y0=c.get("y0"), z0=c.get("z0"),
                vx0=c.get("vX0"), vy0=c.get("vY0"), vz0=c.get("vZ0"), ax=c.get("aX"), ay=c.get("aY"),
                az=c.get("aZ"), launch_speed=hit.get("launchSpeed"), launch_angle=hit.get("launchAngle"),
                hit_distance=hit.get("totalDistance"), trajectory=hit.get("trajectory"),
                hardness=hit.get("hardness"), hit_location=hit.get("location"), hit_x=hc.get("coordX"),
                hit_y=hc.get("coordY"), start_time=_ts(e.get("startTime"))))
            before = after
    return out


def raw_path(pk, season):
    return RAW / str(season) / f"{pk}.json.gz"


def schedule(start, end):
    """Completed games between two ISO dates, newest day first: {date: {game_pk: season}}."""
    sched = json.loads(http_get(
        f"{API}/v1/schedule?sportId=1&startDate={start}&endDate={end}&gameTypes={GAME_TYPES}"))
    days, seen = {}, set()
    for d in sorted(sched["dates"], key=lambda d: d["date"], reverse=True):
        for g in d["games"]:  # a suspended game is listed on both of its days
            if g["status"]["codedGameState"] == "F" and g["gamePk"] not in seen:
                seen.add(g["gamePk"])
                days.setdefault(d["date"], {})[g["gamePk"]] = g["season"]
    return days


def fetch_game(pk, season, delay):
    body = http_get(f"{API}/v1.1/game/{pk}/feed/live")
    json.loads(body)
    write_atomic(raw_path(pk, season), gzip.compress(body))
    time.sleep(delay)


def fetch(start, end, max_games=50, delay=1.0):
    """Cache the feeds of completed games between two ISO dates (inclusive)."""
    done = {pk: s for games in schedule(start, end).values() for pk, s in games.items()}
    todo = {pk: s for pk, s in done.items() if not raw_path(pk, s).exists()}
    print(f"{len(done)} completed games, {len(todo)} not cached", flush=True)
    if len(todo) > max_games:
        raise SystemExit(
            f"{len(todo)} games exceeds --max-games {max_games}. MLB's terms allow only non-bulk use "
            "without written authorization; raise the cap only if your use is permitted.")
    for pk, season in todo.items():
        fetch_game(pk, season, delay)


def _log_failure(day, pk, error):
    line = f"{day} {pk} {type(error).__name__}: {error}"
    print("FAILED", line, flush=True)
    with open(DATA / "mlb" / "failures.log", "a") as f:
        f.write(line + "\n")


def _connect_when_free(tries=60):
    """Another process may be querying the database; wait for it."""
    for attempt in range(tries):
        try:
            return connect()
        except duckdb.IOException:
            if attempt == tries - 1:
                raise
            time.sleep(5)


def backfill(first, last, workers=3, delay=0.3, min_free_gb=2):
    """Fetch and load one day at a time from season `first` back to season `last`.

    Re-running resumes: games already loaded are skipped and cached ones are not downloaded again.
    The database is released between days, so it can be queried during a backfill. A game that
    fails is logged and skipped; a day on which every download fails stops the run.
    """
    with _connect_when_free() as con:
        create_tables(con)
        have = {r[0] for r in con.execute("SELECT game_pk FROM mlb.games").fetchall()}
    with ThreadPoolExecutor(workers) as pool:
        for season in range(first, last - 1, -1):
            days = schedule(f"{season}-01-01", f"{season}-12-31")
            total, loaded = sum(map(len, days.values())), 0
            print(f"season {season}: {total} games on {len(days)} days", flush=True)
            for day, games in days.items():
                todo = {pk: s for pk, s in games.items() if pk not in have}
                if not todo:
                    continue
                if shutil.disk_usage(DATA).free < min_free_gb * 1e9:
                    raise SystemExit(f"stopped before {day}: less than {min_free_gb} GB of disk left")
                jobs = {pk: pool.submit(fetch_game, pk, s, delay)
                        for pk, s in todo.items() if not raw_path(pk, s).exists()}
                errors = {pk: j.exception() for pk, j in jobs.items() if j.exception()}
                for pk, e in errors.items():
                    _log_failure(day, pk, e)
                if len(errors) == len(todo) and len(todo) > 1:
                    raise SystemExit(f"stopped at {day}: every download failed")
                parsed = []
                for pk, s in todo.items():
                    if pk not in errors:
                        try:
                            parsed.append(parse_game(json.loads(gzip.decompress(raw_path(pk, s).read_bytes()))))
                        except Exception as e:
                            _log_failure(day, pk, e)
                if parsed:
                    with _connect_when_free() as con:
                        insert(con, parsed)
                loaded += len(parsed)
                print(f"{day}: {len(parsed)}/{len(todo)} games", flush=True)
            print(f"season {season} done: {loaded} new games", flush=True)


def load(con, reload=False, batch=200):
    """Load cached feeds that are not in the database yet (or all of them)."""
    create_tables(con)
    have = set() if reload else {r[0] for r in con.execute("SELECT game_pk FROM mlb.games").fetchall()}
    files = [f for f in sorted(RAW.glob("*/*.json.gz")) if int(f.name.split(".")[0]) not in have]
    for i in range(0, len(files), batch):
        feeds = [json.loads(gzip.decompress(f.read_bytes())) for f in files[i:i + batch]]
        insert(con, [parse_game(f) for f in feeds])
        print(f"loaded {min(i + batch, len(files))}/{len(files)} games", flush=True)
    if not files:
        print("no new games to load")


def insert(con, parsed):
    pks = [g["games"][0]["game_pk"] for g in parsed]
    con.execute("BEGIN")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for table in TABLES:
                rows = [r for g in parsed for r in g[table]]
                if table == "players":
                    rows = list({r["mlb_id"]: r for r in rows}.values())
                else:
                    con.execute(f"DELETE FROM mlb.{table} WHERE list_contains(?, game_pk)", [pks])
                if not rows:
                    continue
                path = Path(tmp) / f"{table}.ndjson"
                path.write_text("\n".join(json.dumps(r) for r in rows))
                cols = con.execute(
                    "SELECT column_name, data_type FROM duckdb_columns() "
                    "WHERE schema_name = 'mlb' AND table_name = ? ORDER BY column_index", [table]).fetchall()
                spec = ", ".join(f"'{n}': '{t}'" for n, t in cols)
                con.execute(f"INSERT OR REPLACE INTO mlb.{table} BY NAME SELECT * FROM "
                            f"read_json(?, format='newline_delimited', columns={{{spec}}})", [str(path)])
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
