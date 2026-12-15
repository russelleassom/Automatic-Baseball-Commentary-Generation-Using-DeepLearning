"""Freely licensed player photos from Wikimedia Commons (via Wikidata's image property).

MLB's own headshots are not an option right now: during the lockout mlb.com serves one identical placeholder for
every player. Commons only hosts freely licensed or public-domain images; the licence and author are recorded for each
file. Photos are stored under data/ (git-ignored) and never committed."""
import re
import time
from urllib.parse import unquote

import pandas as pd
import requests

from .. import config

PHOTO_DIR = config.DATA / "headshots"
PHOTO_DIR.mkdir(parents=True, exist_ok=True)
INDEX = config.DATA / "players" / "photos.csv"
HEADERS = {"User-Agent": "mlb-bias-research/0.1 (academic research script)"}


def commons_files(player_ids):
    """{player_id: Commons file name} using Wikidata: MLB.com player ID (P3541) -> image (P18)."""
    ids = [str(int(i)) for i in player_ids]
    q = "SELECT ?id ?img WHERE { VALUES ?id { %s } ?item wdt:P3541 ?id . ?item wdt:P18 ?img . }" % \
        " ".join(f'"{i}"' for i in ids)
    r = requests.post("https://query.wikidata.org/sparql", data={"query": q},
                      headers={**HEADERS, "Accept": "application/sparql-results+json"}, timeout=120)
    r.raise_for_status()
    out = {}
    for x in r.json()["results"]["bindings"]:
        out.setdefault(int(x["id"]["value"]), unquote(x["img"]["value"].rsplit("/", 1)[-1]))
    return out


def _strip(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html or "")).strip()


def file_metadata(names):
    """{file name: {license, author, date, page}} from the Commons API."""
    meta = {}
    names = list(names)
    for i in range(0, len(names), 40):
        r = requests.get("https://commons.wikimedia.org/w/api.php", headers=HEADERS, timeout=60, params=dict(
            action="query", prop="imageinfo", iiprop="extmetadata|url", format="json",
            titles="|".join("File:" + n for n in names[i:i + 40])))
        for p in r.json()["query"]["pages"].values():
            ii = (p.get("imageinfo") or [{}])[0]
            m = ii.get("extmetadata", {})
            title = p.get("title", "")[5:]
            meta[title] = {"license": m.get("LicenseShortName", {}).get("value", ""),
                           "author": _strip(m.get("Artist", {}).get("value", "")),
                           "photo_date": m.get("DateTimeOriginal", {}).get("value", ""),
                           "page": ii.get("descriptionurl", "")}
    return meta


def fetch(player_ids, width=600, pause=0.4):
    """Download one photo per player (where a Commons image exists); returns/writes the photo index."""
    files = commons_files(player_ids)
    meta = file_metadata(set(files.values()))
    rows = []
    for pid, fname in files.items():
        ext = re.search(r"\.(jpe?g|png|webp|tif+)$", fname, re.I)
        path = PHOTO_DIR / f"{pid}{('.' + ext[1].lower()) if ext else '.jpg'}"
        if not path.exists():
            r = requests.get("https://commons.wikimedia.org/wiki/Special:FilePath/" + requests.utils.quote(fname),
                             params={"width": width}, headers=HEADERS, timeout=60)
            if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image"):
                continue
            path.write_bytes(r.content)
            time.sleep(pause)
        m = meta.get(fname.replace("_", " "), meta.get(fname, {}))
        rows.append({"player_id": pid, "file": path.name, "commons_file": fname, **m})
    df = pd.DataFrame(rows)
    INDEX.parent.mkdir(exist_ok=True)
    df.to_csv(INDEX, index=False)
    return df
