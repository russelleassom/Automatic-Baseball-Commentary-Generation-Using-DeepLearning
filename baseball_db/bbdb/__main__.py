"""Command line entry point: python -m bbdb <command>."""
import argparse
from pathlib import Path

from . import mlb, people, retrosheet
from .common import connect


def create_views(con):
    con.execute(Path(__file__).with_name("views.sql").read_text())


def show(con, sql, params=None, limit=50):
    cur = con.execute(sql, params or [])
    names, rows = [d[0] for d in cur.description], cur.fetchmany(limit + 1)
    cells = [names] + [["" if v is None else str(v) for v in r] for r in rows[:limit]]
    widths = [max(len(r[i]) for r in cells) for i in range(len(names))]
    for r in cells:
        print("  ".join(v.ljust(w) for v, w in zip(r, widths)).rstrip())
    print(f"({len(rows)} rows)" if len(rows) <= limit else f"(first {limit} rows; use --limit for more)")


def main():
    ap = argparse.ArgumentParser(prog="bbdb")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("retrosheet", help="download and load all Retrosheet data and player ids")
    m = sub.add_parser("mlb", help="fetch and load MLB pitch data for a date range")
    m.add_argument("start")
    m.add_argument("end", nargs="?")
    m.add_argument("--max-games", type=int, default=50)
    b = sub.add_parser("mlb-backfill", help="fetch and load whole seasons, one day at a time, newest first")
    b.add_argument("first", type=int, help="most recent season")
    b.add_argument("last", type=int, help="oldest season")
    r = sub.add_parser("mlb-load", help="load cached MLB feeds without downloading")
    r.add_argument("--reload", action="store_true", help="re-parse every cached game")
    p = sub.add_parser("player", help="find a player by name")
    p.add_argument("name")
    q = sub.add_parser("sql", help="run a read-only query")
    q.add_argument("query")
    q.add_argument("--limit", type=int, default=50)
    a = ap.parse_args()

    if a.cmd == "retrosheet":
        retrosheet.download()
        people.download()
        with connect() as con:
            retrosheet.load(con)
            people.load(con)
            mlb.create_tables(con)
            create_views(con)
    elif a.cmd == "mlb-backfill":
        mlb.backfill(a.first, a.last)
    elif a.cmd in ("mlb", "mlb-load"):
        if a.cmd == "mlb":
            mlb.fetch(a.start, a.end or a.start, a.max_games)
        with connect() as con:
            mlb.load(con, reload=getattr(a, "reload", False))
    elif a.cmd == "player":
        with connect(read_only=True) as con:
            show(con, """SELECT * FROM ref.player_ids WHERE mlb_first IS NOT NULL
                 AND strip_accents(first_name || ' ' || last_name) ILIKE '%' || strip_accents(?) || '%'
                 ORDER BY mlb_last DESC, last_name""", [a.name])
    else:
        with connect(read_only=True) as con:
            show(con, a.query, limit=a.limit)


if __name__ == "__main__":
    main()
