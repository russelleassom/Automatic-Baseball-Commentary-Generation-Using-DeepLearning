# Baseball database

Retrosheet history (1890s to today) and MLB pitch-level data in one searchable
[DuckDB](https://duckdb.org) file: `data/baseball.duckdb`. `data/` is not committed; the commands below rebuild it.

## Setup

```bash
cd baseball_db
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m bbdb retrosheet                 # download and load everything from Retrosheet
.venv/bin/python -m bbdb mlb 2024-07-04 2024-07-05  # MLB pitch data for a date range
.venv/bin/python -m bbdb mlb-backfill 2026 2007     # whole seasons, a day at a time, newest first (hours)
```

The backfill can be stopped and restarted at any time, and the database can be queried while it runs. Games that
fail are listed in `data/mlb/failures.log` and tried again on the next run. It covers regular season, All-Star and
postseason games, not spring training.

Both commands can be re-run. Unchanged Retrosheet files and cached MLB games are not downloaded again; the player id
register (about 70 MB) is. A full Retrosheet load takes about 7 minutes and 10 GB of free disk is plenty.

## Searching

```bash
.venv/bin/python -m bbdb player "aaron judge"
.venv/bin/python -m bbdb sql "SELECT * FROM retro.batting_seasons WHERE hr >= 60 ORDER BY season"
.venv/bin/python -m bbdb sql "SELECT pitcher_name, pitch_name, count(*) n, round(avg(start_speed), 1) mph
  FROM mlb.pitches_named GROUP BY ALL ORDER BY n DESC" --limit 20
```

## What is in it

| Schema | Tables and views |
|---|---|
| `retro` | `plays`, `gameinfo`, `teamstats`, `batting`, `pitching`, `fielding`, `allplayers`, `people`, `teams`, `ballparks`, `managers`, `coaches`, `umpires`, `relatives`, `ejections`; views `plays_named`, `batting_seasons`, `pitching_seasons` |
| `mlb` | `games`, `plate_appearances`, `pitches`, `actions`, `players`; view `pitches_named` |
| `ref` | `player_ids`: links Retrosheet, MLB, Baseball-Reference and FanGraphs ids |

The two sources join on `mlb.games.retro_gid = retro.gameinfo.gid` for games and on `ref.player_ids` for players.

## Things to know

- **Filter `stattype = 'value'`** when summing `retro.batting`, `pitching`, `fielding` or `teamstats`. Those tables
  also hold `official`, `lower` and `upper` versions of some lines. The season views already do this.
- Retrosheet includes Negro Leagues, exhibition, All-Star and postseason games. Use `gametype` to choose.
- Older seasons have gaps. Unknown numbers are NULL, but `gameinfo` keeps Retrosheet's own markers
  (`temp = 0`, `windspeed = -1` and `unknown`).
- In `mlb.pitches`, `balls`, `strikes` and `outs` are the count *before* the pitch.
- Raw MLB feeds are cached in `data/mlb/raw`; `python -m bbdb mlb-load --reload` re-parses them without downloading.

## Data terms

> The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties
> may contact Retrosheet at "www.retrosheet.org".

Player ids come from the [Chadwick Register](https://github.com/chadwickbureau/register) (ODC-BY).

MLB data is subject to [MLBAM's terms](http://gdx.mlb.com/components/copyright.txt), which allow only individual,
non-commercial, non-bulk use without written authorization. `bbdb mlb` therefore sends one request at a time and
stops if a run would fetch more than 50 games. `--max-games` raises that limit.
`bbdb mlb-backfill` has no limit, so use it only if your use is permitted.

## Tests

`.venv/bin/python -m pytest`
