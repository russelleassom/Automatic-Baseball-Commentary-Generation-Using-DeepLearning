import duckdb
import pytest

from bbdb import mlb, retrosheet


def pitch(n, balls, strikes, outs=0):
    return dict(isPitch=True, index=n, pitchNumber=n, type="pitch", details={"call": {"code": "B"}},
                count=dict(balls=balls, strikes=strikes, outs=outs))


def feed(events, double_header="N", number=1):
    side = lambda i, a, c: dict(id=i, abbreviation=a, teamCode=c)
    return dict(
        gamePk=1,
        gameData=dict(
            game=dict(season="2024", type="R", doubleHeader=double_header, gameNumber=number),
            datetime=dict(officialDate="2024-06-28"), venue=dict(name="Citi Field"), weather={},
            teams=dict(away=side(117, "HOU", "hou"), home=side(121, "NYM", "nyn")),
            players=dict(ID5=dict(id=5, fullName="A Batter"), ID6=dict(id=6, fullName="A Pitcher"))),
        liveData=dict(
            linescore=dict(teams=dict(away={"runs": 1}, home={"runs": 0})),
            plays=dict(allPlays=[dict(
                about=dict(atBatIndex=0, inning=1, halfInning="top"), result={}, playEvents=events,
                matchup=dict(batter={"id": 5}, pitcher={"id": 6}),
                count=dict(balls=1, strikes=1, outs=0))])))


def test_count_is_before_the_pitch():
    rows = mlb.parse_game(feed([pitch(1, 1, 0), pitch(2, 1, 1), pitch(3, 1, 2)]))["pitches"]
    assert [(r["balls"], r["strikes"]) for r in rows] == [(0, 0), (1, 0), (1, 1)]


@pytest.mark.parametrize("dh,number,gid", [("N", 1, "NYN202406280"), ("Y", 2, "NYN202406282"), ("S", 1, "NYN202406281")])
def test_retro_game_id(dh, number, gid):
    assert mlb.parse_game(feed([], dh, number))["games"][0]["retro_gid"] == gid


def test_reinserting_a_game_does_not_duplicate():
    con = duckdb.connect()
    mlb.create_tables(con)
    for _ in range(2):
        mlb.insert(con, [mlb.parse_game(feed([pitch(1, 1, 0), pitch(2, 1, 1)]))])
    assert con.execute("SELECT count(*) FROM mlb.pitches").fetchall() == [(2,)]
    assert con.execute("SELECT count(*) FROM mlb.players").fetchall() == [(2,)]


def test_fetch_refuses_more_than_the_cap(monkeypatch, tmp_path):
    games = [dict(gamePk=i, season="2024", status={"codedGameState": "F"}) for i in range(3)]
    calls = []
    def get(url):
        calls.append(url)
        return __import__("json").dumps({"dates": [{"date": "2024-01-01", "games": games}]}).encode()
    monkeypatch.setattr(mlb, "http_get", get)
    monkeypatch.setattr(mlb, "RAW", tmp_path)
    with pytest.raises(SystemExit):
        mlb.fetch("2024-01-01", "2024-01-02", max_games=2)
    assert len(calls) == 1


def test_plays_unknown_count_becomes_null_and_bad_number_fails(tmp_path):
    con = duckdb.connect()
    con.execute("CREATE SCHEMA retro")
    f = tmp_path / "p.csv"
    f.write_text("gid,event,balls,batter,date\nSDN202403200,W,?,bettm001,20240320\n")
    retrosheet.load_csv(con, "plays", f)
    assert con.execute("SELECT season, balls, batter, date::VARCHAR FROM retro.plays").fetchall() == [
        (2024, None, "bettm001", "2024-03-20")]
    f.write_text("gid,event,balls,batter,date\nSDN202403200,W,oops,bettm001,20240320\n")
    with pytest.raises(duckdb.Error):
        retrosheet.load_csv(con, "plays", f)


def test_backfill_runs_newest_day_first_survives_a_bad_game_and_resumes(monkeypatch, tmp_path):
    import json
    from bbdb import common
    game = lambda pk: dict(gamePk=pk, season="2024", status={"codedGameState": "F"})
    sched = {"dates": [dict(date="2024-05-01", games=[game(1), game(2)]), dict(date="2024-05-02", games=[game(3), game(1)])]}
    fetched = []
    def get(url):
        if "schedule" in url:
            return json.dumps(sched).encode()
        pk = int(url.split("/game/")[1].split("/")[0])
        fetched.append(pk)
        f = feed([pitch(1, 1, 0)])
        f["gamePk"] = pk
        if pk == 2 and fetched.count(2) == 1:
            raise OSError("boom")
        return json.dumps(f).encode()
    monkeypatch.setattr(mlb, "http_get", get)
    monkeypatch.setattr(mlb, "RAW", tmp_path / "mlb" / "raw")
    monkeypatch.setattr(mlb, "DATA", tmp_path)
    monkeypatch.setattr(common, "DATA", tmp_path)
    monkeypatch.setattr(common, "DB_PATH", tmp_path / "t.duckdb")
    # Day two has games 3 and 1; day one then has only game 2 left, which fails once.
    mlb.backfill(2024, 2024, workers=1, delay=0)
    assert fetched == [3, 1, 2]
    assert "2024-05-01 2 OSError" in (tmp_path / "mlb" / "failures.log").read_text()
    mlb.backfill(2024, 2024, workers=1, delay=0)
    assert fetched == [3, 1, 2, 2]
    with common.connect() as con:
        assert con.execute("SELECT count(*) FROM mlb.pitches").fetchall() == [(3,)]


def test_impossible_count_on_a_note_is_ignored():
    note = dict(isPitch=False, index=9, type="action", details={}, count=dict(balls=1, strikes=3, outs=0))
    rows = mlb.parse_game(feed([pitch(1, 1, 0), note, pitch(2, 1, 1)]))["pitches"]
    assert (rows[1]["balls"], rows[1]["strikes"]) == (1, 0)
