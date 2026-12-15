"""Postseason proof of concept: find videos, fetch captions, link player mentions.

Writes (under mlb_bias/data/):
  captions/<videoId>.en.vtt        raw YouTube captions
  mentions/<gamePk>.csv            every player/umpire mention with time and match type
  postseason_report.md             coverage + everything that needs a human look
"""
import csv
import json
import time
from collections import Counter, defaultdict

from . import config
from .sources import mlb_api, match, names, rosters, youtube
from .transcribe import captions as cap

POST_TYPES = "F,D,L,W"
MENTIONS = config.DATA / "mentions"
CAPTIONS = config.DATA / "captions"
SERIES_SHORT = {"World Series": "World Series", "AL Championship Series": "ALCS", "NL Championship Series": "NLCS",
                "AL Division Series": "ALDS", "NL Division Series": "NLDS",
                "AL Wild Card Series": "AL Wild Card", "NL Wild Card Series": "NL Wild Card"}


def _is_official(v):
    return v["source"].startswith("official") or v["channel"].strip().lower() == "mlb"


def find_videos(games, teams, search_missing=True):
    """Return (game_pk -> official video, third_party candidates, unmatched official postseason-looking videos)."""
    pool = {}
    for url in [youtube.OFFICIAL_FULL_GAMES_PLAYLISTS[config.SEASON], *youtube.OFFICIAL_CHANNEL_TABS]:
        for v in youtube.list_listing(url, "official_playlist" if "playlist" in url else "official_channel",
                                      limit=None if "playlist" in url else 400):
            pool[v["video_id"]] = v
    found, third, unmatched = {}, defaultdict(list), []

    def consider(v, game=None):
        if not match.is_full_game_title(v["title"]) or not youtube.is_long_enough(v):
            return
        g = game or match.match_postseason(v, games, teams)
        if not g:
            return
        if _is_official(v):
            found.setdefault(g["game_pk"], v)
        else:
            third[g["game_pk"]].append(v)

    for v in pool.values():
        if "Baseball Classic" in v["title"]:
            continue
        g = match.match_postseason(v, games, teams)
        if g:
            consider(v, g)
        elif _looks_postseason(v["title"]) and match.is_full_game_title(v["title"]) and youtube.is_long_enough(v) \
                and v["duration"] and "2026" in v["title"]:   # a long "full game" video we could not place
            unmatched.append(v)

    if search_missing:
        for g in games:
            if g["game_pk"] in found:
                continue
            a, h = teams[g["away_id"]]["club"], teams[g["home_id"]]["club"]
            q = f"{a} vs {h} {SERIES_SHORT.get(g['series'], g['series'])} Game {g['series_game']} 2026 full game"
            for v in youtube.search(q, n=6):
                if g["game_pk"] in found:
                    break
                if match.match_postseason(v, [g], teams):
                    consider(v, g)
            time.sleep(1.5)
    return found, third, unmatched


def _looks_postseason(title):
    t = title.lower()
    return any(k in t for k in ("world series", "alcs", "nlcs", "alds", "nlds", "wild card", "division series",
                                "championship series"))


ALIASES = config.ROOT / "aliases.json"


def load_aliases():
    """{"heard spelling": player_id or null}. Edit this file to confirm (id) or reject (null) a fuzzy match."""
    return json.load(open(ALIASES)) if ALIASES.exists() else {}


def run(cookies, search_missing=True, refresh=False):
    games = mlb_api.get_schedule(config.SEASON, POST_TYPES)
    teams = {t["id"]: t for t in mlb_api.get_teams(config.SEASON)}
    print(f"{len(games)} postseason games in {config.SEASON}")
    team_ids = lambda g: (g["away_id"], g["home_id"])
    for g in games:                       # rosters for every game (cached)
        rosters.people_for_game(g["game_pk"], team_ids(g))
    vcache = config.DATA / "videos.json"
    if vcache.exists() and not refresh:
        d = json.load(open(vcache))
        found = {int(k): v for k, v in d["found"].items()}
        third = defaultdict(list, {int(k): v for k, v in d["third"].items()})
        unmatched = d["unmatched"]
        print("reusing cached video search (use --refresh to search again)")
    else:
        found, third, unmatched = find_videos(games, teams, search_missing)
        json.dump({"found": found, "third": third, "unmatched": unmatched}, open(vcache, "w"))
    print(f"official videos found for {len(found)}/{len(games)} games")

    MENTIONS.mkdir(exist_ok=True)
    vtt, failed = {}, []
    for pk, v in found.items():
        p = youtube.download_captions(v["video_id"], CAPTIONS, cookies)
        (vtt.__setitem__(pk, p) if p else failed.append(pk))
    words = {pk: cap.parse_vtt(p) for pk, p in vtt.items()}
    common = Counter(names.norm(w["word"]) for ws in words.values() for w in ws)

    by_pk = {g["game_pk"]: g for g in games}
    team_words = {names.norm(w) for t in teams.values() for w in (t["name"] + " " + t["club"]).split()}
    team_words |= {w + "s" for w in team_words} | {w[:-1] for w in team_words if w.endswith("s")}
    aliases = load_aliases()
    stats = {}
    for pk, ws in words.items():
        g = by_pk[pk]
        people = rosters.people_for_game(pk, team_ids(g))
        have = {p["id"] for p in people}
        for pid in {v for v in aliases.values() if v and v not in have}:   # confirmed aliases may point off-roster
            people.append(dict(rosters.person(pid), in_game=False))
        ms = names.find_mentions(ws, people, common, aliases=aliases)
        with open(MENTIONS / f"{pk}.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["time", "text", "match", "player_id", "name", "role", "team_id",
                                              "candidate_ids", "score"])
            w.writeheader()
            for m in ms:
                w.writerow({**{k: "" for k in w.fieldnames}, **m})
        stats[pk] = (Counter(m["match"] for m in ms), names.unmatched_candidates(ws, ms, people, common, team_words))

    fuzzy = Counter()
    for pk in stats:
        for r in csv.DictReader(open(MENTIONS / f"{pk}.csv")):
            if r["match"] == "fuzzy":
                fuzzy[(names.norm(r["text"]), r["name"], r["player_id"])] += 1
    write_report(games, teams, found, third, unmatched, failed, stats, fuzzy)


def write_report(games, teams, found, third, unmatched, failed, stats, fuzzy):
    by_pk = {g["game_pk"]: g for g in games}
    lab = lambda g: f"{teams[g['away_id']]['club']} @ {teams[g['home_id']]['club']} ({g['series']} G{g['series_game']}, {g['date']})"
    L = ["# Postseason proof of concept: report", ""]
    L += [f"- Games: {len(games)}  | official full-game video found: {len(found)}  | captions downloaded: {len(stats)}", ""]
    L += ["## Games with no official video", ""]
    for g in games:
        if g["game_pk"] not in found:
            t = third.get(g["game_pk"], [])
            L.append(f"- {g['game_pk']}: {lab(g)}" + (f"  (third-party candidates: {', '.join(v['url'] for v in t[:2])})" if t else ""))
    L += ["", "## Postseason-looking videos I could not tie to a game (tell me which game each is)", ""]
    L += [f"- {v['url']}  {v['title']}" for v in unmatched] or ["- none"]
    if failed:
        L += ["", "## Caption download failed", ""] + [f"- {pk}: {lab(by_pk[pk])}" for pk in failed]
    L += ["", "## Name matching per game", "", "| game | mentions | full | last | first | fuzzy | ambiguous |", "|---|---|---|---|---|---|---|"]
    for pk, (c, _) in stats.items():
        L.append(f"| {pk} {lab(by_pk[pk])} | {sum(c.values())} | {c['full']} | {c['last']} | {c['first']} | {c['fuzzy']} | {c['ambiguous']} |")
    L += ["", "## Sound-alike matches to confirm", "",
          "Each line is 'heard spelling -> player (times)'. If one is wrong, add it to mlb_bias/aliases.json as "
          '`"spelling": null` (not a name); if it points at the wrong player, use `"spelling": <player id>`.', ""]
    L += [f"- {t} -> {n} [{pid}] ({c})" for (t, n, pid), c in fuzzy.most_common(60)]
    L += ["", "## Names in the captions that matched nobody (capitalised, 2+ times) — check these", ""]
    for pk, (_, u) in stats.items():
        L.append(f"- {pk}: " + (", ".join(f"{k} ({n})" for k, n in u[:25]) or "none"))
    open(config.DATA / "postseason_report.md", "w").write("\n".join(L) + "\n")
    print("wrote", config.DATA / "postseason_report.md")
