"""Match YouTube video metadata to MLB games (gamePk). Pure logic, no network."""
import re
from datetime import date, datetime, timedelta

FULL_GAME_RE = re.compile(r"\bfull\b|game\s*replay", re.I)


def team_aliases(team):
    """Lowercase names a title might use for a team."""
    names = {team["name"], team["club"], team["short"], team["abbr"]}
    return {n.lower() for n in names if n}


def _mentions(title, aliases):
    t = title.lower()
    # short abbreviations must match on word boundaries
    return any(re.search(rf"\b{re.escape(a)}\b", t) for a in aliases)


def is_full_game_title(title):
    t = title.lower()
    return bool(FULL_GAME_RE.search(title)) and "condensed" not in t and "highlights" not in t


def parse_title_date(title, default_year):
    """Find dates like 'May 3, 2026', '5/3/26' or '2026-05-03' in a title."""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", title)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b", title)
    if m:
        y = int(m[3]); y += 2000 if y < 100 else 0
        return date(y, int(m[1]), int(m[2]))
    m = re.search(r"\b([A-Z][a-z]{2,8})\.? (\d{1,2})(?:st|nd|rd|th)?,? ?(\d{4})?", title)
    if m:
        for fmt in ("%B %d %Y", "%b %d %Y"):
            try:
                return datetime.strptime(f"{m[1]} {m[2]} {m[3] or default_year}", fmt).date()
            except ValueError:
                pass
    return None


def match_video(video, games, teams_by_id):
    """Return the best matching game dict for a video, or None.

    video: {title, upload_date (YYYYMMDD or None), ...}
    games: schedule rows from mlb_api.get_schedule
    """
    title = video["title"]
    year = int(str(video.get("upload_date") or "0000")[:4]) or None
    title_date = parse_title_date(title, year or 2026)
    upload = None
    if video.get("upload_date"):
        u = str(video["upload_date"])
        upload = date(int(u[:4]), int(u[4:6]), int(u[6:8]))

    candidates = []
    for g in games:
        away_ok = _mentions(title, team_aliases(teams_by_id[g["away_id"]]))
        home_ok = _mentions(title, team_aliases(teams_by_id[g["home_id"]]))
        if not (away_ok and home_ok):
            continue
        gdate = date.fromisoformat(g["date"])
        if title_date:
            if gdate != title_date:
                continue
        elif upload:
            if not (0 <= (upload - gdate).days <= 3):
                continue
        else:
            continue
        candidates.append(g)

    if not candidates:
        return None
    if not title_date and upload:  # no date in title: the most recent game before upload wins
        latest = max(g["date"] for g in candidates)
        candidates = [g for g in candidates if g["date"] == latest]
    if len(candidates) > 1:  # doubleheader: look for 'game 2' in the title
        m = re.search(r"game\s*(\d)", title, re.I)
        if m:
            narrowed = [g for g in candidates if g["game_number"] == int(m[1])]
            if narrowed:
                return narrowed[0]
        return None  # ambiguous, don't guess
    return candidates[0]


# ---- postseason: titles like "(2026 NLCS Game 4)" or "(Phillies vs. Braves - NL Wild Card Game 2)"
_SERIES_RE = re.compile(
    r"(?P<s>world series|alcs|nlcs|alds|nlds|(?:al|nl)?\s*wild\s*card(?:\s*series)?)\s*game\s*(?P<n>\d)\b", re.I)
_SERIES_NAMES = {
    "world series": "World Series", "alcs": "AL Championship Series", "nlcs": "NL Championship Series",
    "alds": "AL Division Series", "nlds": "NL Division Series",
}


def parse_series(title):
    """Return (series_description_prefix, game_number) or None.

    Wild Card without a league returns 'Wild Card Series' (matches either league)."""
    m = _SERIES_RE.search(title)
    if not m:
        return None
    raw = m.group("s").lower().strip()
    raw = re.sub(r"\s*series$", "", raw) if "wild" in raw else raw
    n = int(m.group("n"))
    if raw in _SERIES_NAMES:
        return _SERIES_NAMES[raw], n
    raw = re.sub(r"\s+", " ", raw)
    league = raw[:2].upper() if raw[:2] in ("al", "nl") else ""
    return (f"{league} Wild Card Series" if league else "Wild Card Series"), n


def match_postseason(video, games, teams_by_id):
    """Match a postseason video to a game by series, game number-in-series, and a team in the title."""
    parsed = parse_series(video["title"])
    if not parsed:
        return None
    years = {int(y) for y in re.findall(r"\b(20\d\d)\b", video["title"])}
    if years and not years & {int(str(g["date"])[:4]) for g in games[:1]}:
        return None  # titled with another season's year
    series, n = parsed
    hits = []
    for g in games:
        if g["game_type"] == "R" or g.get("series_game") != n:
            continue
        gs = g.get("series", "")
        if not (gs == series or (series == "Wild Card Series" and "Wild Card" in gs)):
            continue
        teams = (teams_by_id[g["away_id"]], teams_by_id[g["home_id"]])
        if any(_mentions(video["title"], team_aliases(t)) for t in teams):
            hits.append(g)
    return hits[0] if len(hits) == 1 else None
