from mlb_bias.sources import match

TEAMS = {
    1: {"id": 1, "name": "Boston Red Sox", "club": "Red Sox", "short": "Red Sox", "abbr": "BOS"},
    2: {"id": 2, "name": "New York Yankees", "club": "Yankees", "short": "Yankees", "abbr": "NYY"},
}
GAMES = [
    {"game_pk": 10, "date": "2026-05-03", "away_id": 1, "home_id": 2, "away": "Boston Red Sox",
     "home": "New York Yankees", "game_type": "R", "game_number": 1},
    {"game_pk": 11, "date": "2026-05-03", "away_id": 1, "home_id": 2, "away": "Boston Red Sox",
     "home": "New York Yankees", "game_type": "R", "game_number": 2},
    {"game_pk": 12, "date": "2026-05-04", "away_id": 1, "home_id": 2, "away": "Boston Red Sox",
     "home": "New York Yankees", "game_type": "R", "game_number": 1},
]


def test_full_game_title():
    assert match.is_full_game_title("Red Sox vs. Yankees Full Game")
    assert not match.is_full_game_title("Red Sox vs. Yankees Condensed Game")
    assert not match.is_full_game_title("CUBS vs. RED SOX: Official Full Game Highlights (September 27)")


def test_date_in_title():
    v = {"title": "Red Sox vs. Yankees Full Game - May 4, 2026", "upload_date": "20260505"}
    assert match.match_video(v, GAMES, TEAMS)["game_pk"] == 12


def test_upload_date_fallback():
    v = {"title": "Red Sox @ Yankees full game", "upload_date": "20260505"}
    assert match.match_video(v, GAMES, TEAMS)["game_pk"] == 12


def test_doubleheader_needs_game_number():
    v = {"title": "Red Sox vs Yankees Full Game May 3, 2026", "upload_date": "20260504"}
    assert match.match_video(v, GAMES, TEAMS) is None
    v["title"] += " (Game 2)"
    assert match.match_video(v, GAMES, TEAMS)["game_pk"] == 11


def test_wrong_teams():
    v = {"title": "Mets vs Braves Full Game May 4, 2026", "upload_date": "20260505"}
    assert match.match_video(v, GAMES, TEAMS) is None


PS_TEAMS = {
    3: {"id": 3, "name": "Milwaukee Brewers", "club": "Brewers", "short": "Brewers", "abbr": "MIL"},
    4: {"id": 4, "name": "Los Angeles Dodgers", "club": "Dodgers", "short": "Dodgers", "abbr": "LAD"},
    5: {"id": 5, "name": "Tampa Bay Rays", "club": "Rays", "short": "Rays", "abbr": "TB"},
    6: {"id": 6, "name": "New York Yankees", "club": "Yankees", "short": "Yankees", "abbr": "NYY"},
}


def _g(pk, away, home, gt, series, n):
    return {"game_pk": pk, "date": "2026-10-10", "away_id": away, "home_id": home, "away": "", "home": "",
            "game_type": gt, "game_number": 1, "series": series, "series_game": n}


PS_GAMES = [
    _g(20, 4, 3, "L", "NL Championship Series", 2),
    _g(21, 4, 3, "L", "NL Championship Series", 4),
    _g(22, 6, 5, "D", "AL Division Series", 3),
    _g(23, 6, 5, "L", "AL Championship Series", 3),
]


def test_parse_series():
    assert match.parse_series("FULL GAME: x (2026 NLCS Game 4)") == ("NL Championship Series", 4)
    assert match.parse_series("FULL 2026 WORLD SERIES GAME 5: x") == ("World Series", 5)
    assert match.parse_series("Harper (Phillies vs. Braves - NL Wild Card Game 2)") == ("NL Wild Card Series", 2)
    assert match.parse_series("Brewers WALK-OFF NLDS Game 2 (Padres vs. Brewers)") == ("NL Division Series", 2)
    assert match.parse_series("Max Scherzer pitches on short rest during Game 162!") is None


def test_postseason_match():
    v = {"title": "FULL GAME: Brewers complete the sweep vs. the Dodgers (2026 NLCS Game 4)"}
    assert match.match_postseason(v, PS_GAMES, PS_TEAMS)["game_pk"] == 21
    v = {"title": "FULL GAME: Rays sweep Yankees (2026 ALDS Game 3)"}
    assert match.match_postseason(v, PS_GAMES, PS_TEAMS)["game_pk"] == 22
    v = {"title": "FULL GAME: Mets win (2026 NLCS Game 4)"}
    assert match.match_postseason(v, PS_GAMES, PS_TEAMS) is None


def test_series_ignores_year_after_title_text():
    t = "FULL GAME: Rays to the World Series! (2026 ALCS Game 6)"
    assert match.parse_series(t) == ("AL Championship Series", 6)


def test_other_season_rejected():
    g = [_g(20, 4, 3, "L", "NL Championship Series", 4)]
    g[0]["date"] = "2026-10-10"
    v = {"title": "2019 NLCS Game 4 FULL GAME - Brewers vs. Dodgers"}
    assert match.match_postseason(v, g, PS_TEAMS) is None
