"""MLB Stats API helpers (schedule, rosters, live feed)."""
import requests

BASE = "https://statsapi.mlb.com/api"


def _get(path, **params):
    r = requests.get(f"{BASE}{path}", params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def get_schedule(season, game_types="R,F,D,L,W"):
    """Return one dict per game: game_pk, date, away, home, game_type, game_number."""
    data = _get("/v1/schedule", sportId=1, season=season, gameType=game_types,
                hydrate="team")
    games = []
    for day in data.get("dates", []):
        for g in day["games"]:
            if g.get("status", {}).get("codedGameState") in ("D", "C"):  # postponed/cancelled
                continue
            games.append({
                "game_pk": g["gamePk"],
                "date": day["date"],
                "away": g["teams"]["away"]["team"]["name"],
                "home": g["teams"]["home"]["team"]["name"],
                "away_id": g["teams"]["away"]["team"]["id"],
                "home_id": g["teams"]["home"]["team"]["id"],
                "game_type": g["gameType"],
                "game_number": g.get("gameNumber", 1),
                "series": g.get("seriesDescription", ""),
                "series_game": g.get("seriesGameNumber"),
            })
    return games


def get_teams(season):
    data = _get("/v1/teams", sportId=1, season=season)
    return [{"id": t["id"], "name": t["name"], "club": t["clubName"],
             "abbr": t["abbreviation"], "short": t["teamName"]} for t in data["teams"]]


def get_roster_names(game_pk):
    """Player full names for both teams in a game, from the live feed."""
    feed = _get(f"/v1.1/game/{game_pk}/feed/live")
    players = feed["gameData"]["players"].values()
    return sorted({p["fullName"] for p in players})


def get_play_ids(game_pk):
    """Statcast playIds for every pitch in a game (for the Savant clip probe)."""
    feed = _get(f"/v1.1/game/{game_pk}/feed/live")
    ids = []
    for play in feed["liveData"]["plays"]["allPlays"]:
        for ev in play.get("playEvents", []):
            if ev.get("playId"):
                ids.append(ev["playId"])
    return ids
