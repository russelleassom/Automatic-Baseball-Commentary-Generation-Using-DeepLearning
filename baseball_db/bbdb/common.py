"""Paths, HTTP and database helpers shared by all loaders."""
import calendar
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

DATA = Path(os.environ.get("BBDB_DATA", Path(__file__).resolve().parent.parent / "data"))
DB_PATH = DATA / "baseball.duckdb"
USER_AGENT = "Mozilla/5.0 (compatible; bbdb/0.1)"


def connect(read_only=False):
    DATA.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(DB_PATH), read_only=read_only)


def _open(url, method="GET"):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=60)


def http_get(url, tries=4):
    """GET with backoff. 4xx errors other than 429 are not retried."""
    for attempt in range(tries):
        try:
            with _open(url) as r:
                body = r.read()
                size = r.headers.get("Content-Length")
                if size and int(size) != len(body):
                    raise OSError(f"short read: {len(body)} of {size} bytes")
                return body
        except urllib.error.HTTPError as e:
            if (e.code < 500 and e.code != 429) or attempt == tries - 1:
                raise
        except OSError:
            if attempt == tries - 1:
                raise
        time.sleep(2 ** (attempt + 1))


def write_atomic(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(body)
    tmp.replace(path)


def download(url, dest):
    """Download unless the local copy has the remote size and is no older. Returns True if fetched."""
    if dest.exists():
        with _open(url, "HEAD") as r:
            size, modified = r.headers.get("Content-Length"), r.headers.get("Last-Modified")
        if size and modified:
            remote = calendar.timegm(time.strptime(modified, "%a, %d %b %Y %H:%M:%S %Z"))
            if dest.stat().st_size == int(size) and dest.stat().st_mtime >= remote:
                return False
    write_atomic(dest, http_get(url))
    return True


def download_all(jobs, workers=4):
    """jobs: [(url, dest)]. Finished files survive a failure, so re-running resumes."""
    with ThreadPoolExecutor(workers) as pool:
        fetched = sum(pool.map(lambda j: download(*j), jobs))
    print(f"{fetched} downloaded, {len(jobs) - fetched} already current", flush=True)
