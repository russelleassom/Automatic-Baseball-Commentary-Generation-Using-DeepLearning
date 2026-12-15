"""CLI: inventory | sample | batch."""
import argparse
import csv
from collections import Counter

from . import config
from .sources import mlb_api, match, youtube


def cmd_inventory(a):
    games = mlb_api.get_schedule(a.season, config.GAME_TYPES)
    teams = {t["id"]: t for t in mlb_api.get_teams(a.season)}
    print(f"Schedule: {len(games)} games in {a.season}")

    queries = []
    for g in games[: a.max_queries]:  # per-game searches; off by default
        queries.append(f"{g['away']} vs {g['home']} {g['date']} full game")
    videos = youtube.gather(a.season, queries)
    videos = [v for v in videos if match.is_full_game_title(v["title"]) and youtube.is_long_enough(v)]
    print(f"Candidate full-game videos: {len(videos)}")

    rows, covered = [], set()
    for v in videos:
        g = match.match_postseason(v, games, teams) or match.match_video(v, games, teams)
        if not g:
            continue
        official = "official" if v["source"].startswith("official") or v["channel"].strip().lower() == "mlb" else "other"
        rows.append({**v, "game_pk": g["game_pk"], "game_date": g["date"],
                     "game_type": g["game_type"], "away": g["away"], "home": g["home"],
                     "channel_kind": official,
                     "captions": youtube.has_captions(v["video_id"], a.cookies) if a.check_captions else "unchecked"})
        covered.add(g["game_pk"])

    out = config.INVENTORY_DIR / f"youtube_{a.season}.csv"
    if rows:
        with open(out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader(); w.writerows(rows)

    by_pk = {g["game_pk"]: g for g in games}
    print(f"\nCoverage: {len(covered)}/{len(games)} games ({100*len(covered)/max(len(games),1):.1f}%)")
    for label, key in (("game type", lambda g: g["game_type"]), ("home team", lambda g: g["home"])):
        tot, cov = Counter(key(g) for g in games), Counter(key(by_pk[p]) for p in covered)
        print(f"\nBy {label}:")
        for k in sorted(tot):
            print(f"  {k:28s} {cov[k]:4d}/{tot[k]:4d}")
    print("\nBy channel kind:", dict(Counter(r["channel_kind"] for r in rows)))
    print("Captions:", dict(Counter(r["captions"] for r in rows)))
    print(f"\nWrote {out}")


def cmd_postseason(a):
    from . import postseason
    postseason.run(a.cookies, search_missing=not a.no_search, refresh=a.refresh)


def cmd_cluster(a):
    from .players import run
    run.run(a.k_hitters, a.refresh)


def cmd_labels(a):
    from .players import labels
    labels.run()


def cmd_photos(a):
    import pandas as pd
    from .players import images
    ids = pd.read_csv(config.ROOT / "labels" / "player_labels.csv")["player_id"]
    df = images.fetch(ids)
    print(f"photos for {len(df)} of {len(ids)} players -> {images.PHOTO_DIR}")


def cmd_estimate(a):
    from .players import estimate
    df = estimate.run()
    print(df["status"].value_counts().to_dict())
    print("estimates ->", estimate.OUT)


def cmd_validate(a):
    from .players import validation
    if a.make_sheet:
        print(f"wrote {validation.make_sheet(a.n, a.n_birth_country)} rows -> {validation.SHEET}")
    else:
        m = validation.write_report()
        print(f"reviewed {m['n']} rows -> {validation.REPORT}")


def cmd_sample(a):
    import csv as _csv
    from .transcribe import audio, asr, diarize, merge
    rows = list(_csv.DictReader(open(config.INVENTORY_DIR / f"youtube_{a.season}.csv")))
    row = next((r for r in rows if str(r["game_pk"]) == str(a.game_pk)), None)
    if not row:
        raise SystemExit(f"game_pk {a.game_pk} is not in the inventory")
    print(f"{row['title']}  ({row['away']} @ {row['home']}, {row['game_date']})")
    try:
        roster = mlb_api.get_roster_names(a.game_pk)
    except Exception as e:  # prompt is a nice-to-have
        print("roster lookup failed:", e); roster = []
    wav = audio.prepare(row["url"], row["video_id"], a.start, a.minutes, keep_source=a.keep_audio, cookies=a.cookies, audio_file=a.audio_file, browser=a.browser)
    import json as _json
    cache_dir = config.DATA / "cache"; cache_dir.mkdir(exist_ok=True)
    asr_cache = cache_dir / f"{a.game_pk}_{int(a.start)}_{a.minutes}_asr.json"
    if asr_cache.exists():
        segs = _json.load(open(asr_cache)); print("reusing cached ASR", asr_cache.name)
    else:
        segs = asr.transcribe(wav, roster, a.model, offset=a.start,
                              progress=lambda o: print(f"  ASR: {len(o)} segments, up to {o[-1]['end']:.0f}s", flush=True),
                              chunk_dir=cache_dir / f"{a.game_pk}_{int(a.start)}_{a.minutes}_chunks")
        _json.dump(segs, open(asr_cache, "w"))
    emb_cache = cache_dir / f"{a.game_pk}_{int(a.start)}_{a.minutes}_emb.npz"
    segs = diarize.diarize(wav, segs, a.speakers, offset=a.start, cache=str(emb_cache))
    meta = {"game_pk": int(a.game_pk), "video_id": row["video_id"], "title": row["title"], "model": a.model,
            "speakers": a.speakers, "start": a.start, "minutes": a.minutes, "roster": roster}
    base = merge.write(a.game_pk, meta, segs)
    if not a.keep_audio:
        wav.unlink(missing_ok=True)
    print("wrote", base)


def cmd_batch(a):
    raise SystemExit("batch: not implemented yet (step 3)")


def main():
    p = argparse.ArgumentParser(prog="mlb_bias")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("inventory")
    i.add_argument("--season", type=int, default=config.SEASON)
    i.add_argument("--max-queries", type=int, default=0, help="per-game YouTube searches to run")
    i.add_argument("--check-captions", action="store_true")
    i.add_argument("--cookies", help="cookies.txt, needed for --check-captions on cloud machines")
    i.set_defaults(fn=cmd_inventory)
    cl = sub.add_parser("cluster", help="group hitters (k-means) and pitchers (role x velocity)")
    cl.add_argument("--k-hitters", type=int, help="number of hitter clusters (default 5)")
    cl.add_argument("--refresh", action="store_true", help="re-download stats")
    cl.set_defaults(fn=cmd_cluster)
    lb = sub.add_parser("labels", help="create/refresh the player labels file for human annotation")
    lb.set_defaults(fn=cmd_labels)
    sub.add_parser("photos", help="download freely licensed player photos from Wikimedia Commons").set_defaults(fn=cmd_photos)
    sub.add_parser("estimate", help="run the face model on the photos (estimates, not labels)").set_defaults(fn=cmd_estimate)
    va = sub.add_parser("validate", help="blind review sheet for the model, then accuracy report")
    va.add_argument("--make-sheet", action="store_true")
    va.add_argument("--n", type=int, default=100)
    va.add_argument("--n-birth-country", type=int, default=30, help="extra Latin America/Caribbean-born players")
    va.set_defaults(fn=cmd_validate)
    ps = sub.add_parser("postseason", help="find videos, fetch captions, link player mentions for every 2026 postseason game")
    ps.add_argument("--cookies", help="cookies.txt (YouTube login) for caption downloads")
    ps.add_argument("--refresh", action="store_true", help="redo the YouTube video search instead of reusing videos.json")
    ps.add_argument("--no-search", action="store_true", help="skip per-game YouTube searches")
    ps.set_defaults(fn=cmd_postseason)
    s = sub.add_parser("sample")
    s.add_argument("--game-pk", required=True)
    s.add_argument("--season", type=int, default=config.SEASON)
    s.add_argument("--start", type=float, default=0, help="seconds into the video")
    s.add_argument("--minutes", type=float, default=None)
    s.add_argument("--cookies", help="cookies.txt exported from your own browser (if YouTube asks to sign in)")
    s.add_argument("--browser", help="read YouTube login from this browser (chrome, edge, firefox); close it first on Windows")
    s.add_argument("--audio-file", help="use a local audio file instead of downloading")
    s.add_argument("--keep-audio", action="store_true", help="keep downloaded audio + wav for re-runs")
    s.add_argument("--model", default=config.WHISPER_MODEL)
    s.add_argument("--speakers", type=int, default=config.DEFAULT_SPEAKERS)
    s.set_defaults(fn=cmd_sample)
    b = sub.add_parser("batch"); b.set_defaults(fn=cmd_batch)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
