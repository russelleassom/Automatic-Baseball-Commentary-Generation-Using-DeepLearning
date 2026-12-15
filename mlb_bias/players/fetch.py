"""Season stats and physical attributes for every MLB player, from the Stats API (cached as CSV)."""
import re

import pandas as pd
import requests

from .. import config

BASE = "https://statsapi.mlb.com/api/v1"
PLAYER_DIR = config.DATA / "players"
PLAYER_DIR.mkdir(parents=True, exist_ok=True)


def _get(path, **params):
    r = requests.get(f"{BASE}{path}", params=params, timeout=60)
    r.raise_for_status()
    return r.json()


def season_stats(group, season=None, refresh=False):
    """League-wide regular-season stats for group 'hitting' or 'pitching': one row per player."""
    season = season or config.SEASON
    cache = PLAYER_DIR / f"{group}_{season}.csv"
    if cache.exists() and not refresh:
        return pd.read_csv(cache)
    data = _get("/stats", stats="season", group=group, season=season, sportIds=1, playerPool="ALL",
                limit=3000, gameType="R")
    rows = []
    for s in data["stats"][0]["splits"]:
        row = {"id": s["player"]["id"], "name": s["player"]["fullName"], "team": s.get("team", {}).get("name", "")}
        row.update(s["stat"])
        rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv(cache, index=False)
    return df


def _height_inches(h):
    m = re.match(r"(\d+)'\s*(\d+)", h or "")
    return int(m[1]) * 12 + int(m[2]) if m else None


def people(ids, refresh=False):
    """Position, height (in), weight (lb), age, handedness, plus birthplace and draft year as CONTEXT columns.

    The context columns are never clustering features and are not a measure of race: they only help whoever
    fills in the labels file. (MLB's API has no race/ethnicity field; neither does Retrosheet.)"""
    cache = PLAYER_DIR / "people.csv"
    have = pd.read_csv(cache) if cache.exists() and not refresh else pd.DataFrame(columns=["id"])
    if "birth_country" not in have.columns:      # cache from before these columns existed
        have = pd.DataFrame(columns=["id"])
    need = sorted(set(map(int, ids)) - set(have["id"].astype(int)))
    rows = []
    for i in range(0, len(need), 100):
        for x in _get("/people", personIds=",".join(map(str, need[i:i + 100])))["people"]:
            rows.append({"id": x["id"], "position": x.get("primaryPosition", {}).get("abbreviation"),
                         "height_in": _height_inches(x.get("height")), "weight_lb": x.get("weight"),
                         "age": x.get("currentAge"), "bats": x.get("batSide", {}).get("code"),
                         "throws": x.get("pitchHand", {}).get("code"),
                         "birth_country": x.get("birthCountry"), "birth_state": x.get("birthStateProvince"),
                         "draft_year": x.get("draftYear")})
    out = pd.concat([have, pd.DataFrame(rows)], ignore_index=True) if rows else have
    out.to_csv(cache, index=False)
    return out


def savant_velocity(season=None, refresh=False):
    """Average fastball velocity per pitcher from Baseball Savant's pitch-arsenal leaderboard (one CSV download).

    fastball_mph = four-seam speed, else sinker, else cutter (the pitcher's primary hard pitch). Pitchers with
    fewer than 10 pitches of a type have no value for it."""
    season = season or config.SEASON
    cache = PLAYER_DIR / f"savant_velocity_{season}.csv"
    if cache.exists() and not refresh:
        return pd.read_csv(cache)
    r = requests.get("https://baseballsavant.mlb.com/leaderboard/pitch-arsenals",
                     params={"year": season, "min": 10, "type": "avg_speed", "hand": "", "csv": "true"},
                     headers={"User-Agent": "Mozilla/5.0 (academic research script)"}, timeout=60)
    r.raise_for_status()
    from io import StringIO
    df = pd.read_csv(StringIO(r.content.decode("utf-8-sig"))).rename(columns={"pitcher": "id"})
    df["fastball_mph"] = df["ff_avg_speed"].fillna(df["si_avg_speed"]).fillna(df["fc_avg_speed"])
    out = df[["id", "last_name, first_name", "ff_avg_speed", "si_avg_speed", "fc_avg_speed", "fastball_mph"]]
    out.to_csv(cache, index=False)
    return out
