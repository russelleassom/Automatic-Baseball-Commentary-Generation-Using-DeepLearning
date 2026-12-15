"""Per-game people (players + umpires) from the MLB Stats API, cached on disk."""
import json

import requests

from .. import config

BASE = "https://statsapi.mlb.com/api"
ROSTER_DIR = config.DATA / "rosters"
ROSTER_DIR.mkdir(parents=True, exist_ok=True)


def _get(path):
    r = requests.get(f"{BASE}{path}", timeout=30)
    r.raise_for_status()
    return r.json()


def team_people(team_id, season=None):
    """40-man roster players plus manager/coaches for a team (cached). Commentary names people who are not in the game."""
    season = season or config.SEASON
    cache = ROSTER_DIR / f"team_{team_id}_{season}.json"
    if cache.exists():
        return json.load(open(cache))
    out = []
    for p in _get(f"/v1/teams/{team_id}/roster?rosterType=40Man&season={season}&hydrate=person")["roster"]:
        x = p["person"]
        out.append({"id": x["id"], "role": "player", "full_name": x["fullName"], "first": x.get("firstName", ""),
                    "last": x.get("lastName", ""), "use_name": x.get("useName", ""), "nick": x.get("nickName", ""),
                    "team_id": team_id, "position": p.get("position", {}).get("abbreviation"),
                    "bats": x.get("batSide", {}).get("code"), "throws": x.get("pitchHand", {}).get("code"),
                    "height": x.get("height"), "weight": x.get("weight"), "birth_date": x.get("birthDate"),
                    "birth_country": x.get("birthCountry"), "debut": x.get("mlbDebutDate")})
    try:
        for c in _get(f"/v1/teams/{team_id}/coaches?season={season}").get("roster", []):
            n = c["person"]["fullName"]; parts = n.split()
            out.append({"id": c["person"]["id"], "role": "manager" if c.get("job") == "Manager" else "coach",
                        "full_name": n, "first": parts[0], "last": " ".join(parts[1:]), "use_name": parts[0],
                        "nick": "", "team_id": team_id, "position": c.get("job")})
    except requests.HTTPError:
        pass
    json.dump(out, open(cache, "w"))
    return out


def people_for_game(game_pk, team_ids):
    """Players who appeared (in_game=True), then everyone else on both teams' 40-man rosters/staff (in_game=False)."""
    base = [dict(p, in_game=True) for p in game_people(game_pk)]
    have = {p["id"] for p in base}
    for tid in team_ids:
        for p in team_people(tid):
            if p["id"] not in have:
                base.append(dict(p, in_game=False)); have.add(p["id"])
    return base


def game_people(game_pk):
    """Everyone the commentary could name in a game: players on both teams, plus umpires."""
    cache = ROSTER_DIR / f"{game_pk}.json"
    if cache.exists():
        return json.load(open(cache))
    feed = _get(f"/v1.1/game/{game_pk}/feed/live")
    teams = feed["gameData"]["teams"]
    people = []
    # team of each player: from the boxscore 'players' dicts
    box = _get(f"/v1/game/{game_pk}/boxscore")
    team_of = {}
    for side in ("away", "home"):
        for key in box["teams"][side]["players"]:
            team_of[int(key.replace("ID", ""))] = teams[side]["id"]
    for p in feed["gameData"]["players"].values():
        people.append({
            "id": p["id"], "role": "player", "full_name": p["fullName"], "first": p.get("firstName", ""),
            "last": p.get("lastName", ""), "use_name": p.get("useName", ""), "nick": p.get("nickName", ""),
            "team_id": team_of.get(p["id"]), "position": p.get("primaryPosition", {}).get("abbreviation"),
            "bats": p.get("batSide", {}).get("code"), "throws": p.get("pitchHand", {}).get("code"),
            "height": p.get("height"), "weight": p.get("weight"), "birth_date": p.get("birthDate"),
            "birth_country": p.get("birthCountry"), "debut": p.get("mlbDebutDate"),
        })
    for o in box.get("officials", []):
        n = o["official"]["fullName"]; parts = n.split()
        people.append({"id": o["official"]["id"], "role": "umpire", "full_name": n, "first": parts[0],
                       "last": " ".join(parts[1:]), "use_name": parts[0], "nick": "", "team_id": None,
                       "position": o["officialType"]})
    json.dump(people, open(cache, "w"))
    return people


def person(pid):
    """A single player by MLB id (cached). Used when a confirmed alias points at someone off the two rosters."""
    cache = ROSTER_DIR / f"person_{pid}.json"
    if cache.exists():
        return json.load(open(cache))
    x = _get(f"/v1/people/{pid}")["people"][0]
    out = {"id": x["id"], "role": "player", "full_name": x["fullName"], "first": x.get("firstName", ""),
           "last": x.get("lastName", ""), "use_name": x.get("useName", ""), "nick": x.get("nickName", ""),
           "team_id": None, "position": x.get("primaryPosition", {}).get("abbreviation"),
           "bats": x.get("batSide", {}).get("code"), "throws": x.get("pitchHand", {}).get("code"),
           "height": x.get("height"), "weight": x.get("weight"), "birth_date": x.get("birthDate"),
           "birth_country": x.get("birthCountry"), "debut": x.get("mlbDebutDate")}
    json.dump(out, open(cache, "w"))
    return out
