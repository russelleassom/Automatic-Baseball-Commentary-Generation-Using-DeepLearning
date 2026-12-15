"""List YouTube videos with yt-dlp (metadata only, no downloads)."""
import json
import subprocess
import sys
import time

from ..config import MIN_FULL_GAME_SECONDS

OFFICIAL_CHANNEL_TABS = [
    "https://www.youtube.com/@MLB/videos",
    "https://www.youtube.com/@MLB/streams",
]


OFFICIAL_FULL_GAMES_PLAYLISTS = {
    2026: "https://www.youtube.com/playlist?list=PLBQzv4jaDkG8",
}


def _run(args, timeout=600):
    out = subprocess.run([sys.executable, "-m", "yt_dlp", "--ignore-errors", "--no-warnings", *args],
                         capture_output=True, text=True, timeout=timeout)
    rows = []
    for line in out.stdout.splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def _slim(v, source):
    return {
        "video_id": v.get("id"),
        "title": v.get("title") or "",
        "channel": v.get("channel") or v.get("uploader") or "",
        "channel_id": v.get("channel_id") or "",
        "upload_date": v.get("upload_date"),
        "duration": v.get("duration") or 0,
        "url": v.get("webpage_url") or f"https://www.youtube.com/watch?v={v.get('id')}",
        "source": source,
    }


def list_listing(url, source, limit=None):
    """Flat listing of a channel tab or playlist."""
    args = ["--flat-playlist", "--dump-json"]
    if limit:
        args += ["--playlist-end", str(limit)]
    return [_slim(v, source) for v in _run([*args, url])]


def search(query, n=5):
    return [_slim(v, "search") for v in _run(["--flat-playlist", "--dump-json", f"ytsearch{n}:{query}"], timeout=120)]


def caption_info(video_id, cookies=None):
    """Which English caption tracks a video has: {'status': manual|auto|none|unknown, 'manual': [...], 'auto': [...]}.

    Full extraction (unlike flat listings) needs a login on datacenter IPs, so pass a cookies.txt if YouTube asks."""
    args = ["--skip-download", "--dump-json", "--js-runtimes", "node"]
    if cookies:
        args += ["--cookies", str(cookies)]
    rows = _run([*args, f"https://www.youtube.com/watch?v={video_id}"], timeout=180)
    if not rows:
        return {"status": "unknown", "manual": [], "auto": []}
    v = rows[0]
    manual = sorted(k for k in (v.get("subtitles") or {}) if k.startswith("en"))
    auto = sorted(k for k in (v.get("automatic_captions") or {}) if k.startswith("en"))
    return {"status": "manual" if manual else "auto" if auto else "none", "manual": manual, "auto": auto}


def has_captions(video_id, cookies=None):
    return caption_info(video_id, cookies)["status"]


def is_long_enough(v):
    # flat listings sometimes omit duration; keep unknowns and filter later
    return not v["duration"] or v["duration"] >= MIN_FULL_GAME_SECONDS


def gather(season, per_game_queries, pause=2.0):
    """Collect candidate full-game videos from official channel tabs, then per-game searches."""
    seen = {}
    if season in OFFICIAL_FULL_GAMES_PLAYLISTS:
        for v in list_listing(OFFICIAL_FULL_GAMES_PLAYLISTS[season], "official_playlist"):
            seen[v["video_id"]] = v
    for url in OFFICIAL_CHANNEL_TABS:
        for v in list_listing(url, "official_channel", limit=300):
            seen[v["video_id"]] = v
    for q in per_game_queries:
        for v in search(q):
            seen.setdefault(v["video_id"], v)
        time.sleep(pause)
    return [v for v in seen.values()
            if str(v.get("upload_date") or str(season))[:4] >= str(season)]


def download_captions(video_id, out_dir, cookies=None):
    """Download the English auto/manual caption track as VTT. Returns the file path, or None."""
    from pathlib import Path
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(out_dir.glob(f"{video_id}.en*.vtt"))
    if existing:
        return existing[0]
    args = ["--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", "en.*", "--sub-format", "vtt",
            "--js-runtimes", "node", "-o", str(out_dir / "%(id)s")]
    if cookies:
        args += ["--cookies", str(cookies)]
    subprocess.run([sys.executable, "-m", "yt_dlp", "--no-warnings", "--ignore-errors", *args,
                    f"https://www.youtube.com/watch?v={video_id}"], capture_output=True, text=True, timeout=300)
    got = sorted(out_dir.glob(f"{video_id}.en*.vtt"))
    for extra in got[1:]:   # keep one: prefer the plain 'en' track over 'en-orig'
        pass
    plain = [p for p in got if p.name == f"{video_id}.en.vtt"]
    return (plain or got or [None])[0]
