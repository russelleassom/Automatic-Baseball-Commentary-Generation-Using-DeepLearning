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
    """Position, height (in), weight (lb), age, handedness. Deliberately excludes birthplace and any demographic field."""
    cache = PLAYER_DIR / "people.csv"
    have = pd.read_csv(cache) if cache.exists() and not refresh else pd.DataFrame(columns=["id"])
    need = sorted(set(map(int, ids)) - set(have["id"].astype(int)))
    rows = []
    for i in range(0, len(need), 100):
        for x in _get("/people", personIds=",".join(map(str, need[i:i + 100])))["people"]:
            rows.append({"id": x["id"], "position": x.get("primaryPosition", {}).get("abbreviation"),
                         "height_in": _height_inches(x.get("height")), "weight_lb": x.get("weight"),
                         "age": x.get("currentAge"), "bats": x.get("batSide", {}).get("code"),
                         "throws": x.get("pitchHand", {}).get("code")})
    out = pd.concat([have, pd.DataFrame(rows)], ignore_index=True) if rows else have
    out.to_csv(cache, index=False)
    return out
