import numpy as np
import pandas as pd

from mlb_bias.players import cluster as C


def test_innings_thirds():
    assert list(C.innings(pd.Series(["12.0", "12.1", "12.2", "3"]))) == [12, 12 + 1 / 3, 12 + 2 / 3, 3]


def test_describe_picks_largest_deviations():
    z = np.array([2.0, -1.5, 0.1, 0.9])
    assert C.describe(z, ["a", "b", "c", "d"], top=3) == "high a, low b, high d"
    assert C.describe(np.zeros(2), ["a", "b"]) == "near-average profile"


def test_fit_group_recovers_two_clear_groups():
    rng = np.random.default_rng(0)
    n = 60
    feat = pd.DataFrame({"id": range(2 * n), "name": "x", "team": "t", "position": "1B", "n": 300,
                         "f1": np.r_[rng.normal(0, .2, n), rng.normal(5, .2, n)],
                         "f2": np.r_[rng.normal(0, .2, n), rng.normal(5, .2, n)]})
    feat.loc[0, "n"] = 50          # below the core threshold: assigned, flagged low_sample
    t, info = C.fit_group(feat, ["f1", "f2"], "hitter", k=2)
    assert info["best_k"] == 2 or info["k"] == 2
    assert t["cluster"].nunique() == 2
    assert t.loc[t["id"] == 0, "low_sample"].item() is True or bool(t.loc[t["id"] == 0, "low_sample"].item())
    assert t.groupby(t["id"] >= n)["cluster"].nunique().max() == 1      # each true group is one cluster


def test_hitter_features_rates():
    stats = pd.DataFrame([{"id": 1, "name": "A", "team": "T", "plateAppearances": 100, "avg": ".250", "obp": ".350",
                           "slg": ".450", "strikeOuts": 20, "baseOnBalls": 10, "homeRuns": 5, "stolenBases": 10,
                           "groundOuts": 40, "airOuts": 20, "age": 99}])
    ppl = pd.DataFrame([{"id": 1, "position": "SS", "height_in": 72, "weight_lb": 190, "age": 27}])
    f = C.hitter_features(stats, ppl).iloc[0]
    assert round(f["iso"], 3) == 0.2 and f["k_pct"] == 0.2 and f["sb_600"] == 60 and f["go_ao"] == 2 and f["age"] == 27


def test_pitcher_roles():
    assert C.pitcher_role(gs=25, g=30, sv=0) == "Starter"
    assert C.pitcher_role(gs=0, g=60, sv=30) == "Closer"
    assert C.pitcher_role(gs=0, g=60, sv=7) == "Middle relief"
    assert C.pitcher_role(gs=4, g=30, sv=9) == "Closer"          # converted starter now closing
    assert C.pitcher_role(gs=3, g=6, sv=0) == "Starter"          # exactly half of appearances


def test_velocity_bands_edges():
    assert C.velocity_band(92.99) == "under 93 mph" and C.velocity_band(93.0) == "93-95.4 mph"
    assert C.velocity_band(95.4) == "93-95.4 mph" and C.velocity_band(95.5) == "95.5+ mph"
    assert C.velocity_band(float("nan")) == "no velocity data"


def test_pitcher_groups_combines_role_and_velocity():
    stats = pd.DataFrame([{"id": 1, "name": "A", "team": "T", "inningsPitched": "60.1", "gamesPitched": 60,
                           "gamesStarted": 0, "saves": 30, "battersFaced": 250, "strikeOuts": 80, "baseOnBalls": 20,
                           "homeRuns": 5, "whip": "1.00", "age": 30},
                          {"id": 2, "name": "PositionPlayer", "team": "T", "inningsPitched": "1.0", "gamesPitched": 1,
                           "gamesStarted": 0, "saves": 0, "battersFaced": 4, "strikeOuts": 0, "baseOnBalls": 1,
                           "homeRuns": 0, "whip": "2.00", "age": 28}])
    ppl = pd.DataFrame([{"id": 1, "position": "P", "height_in": 75, "weight_lb": 220, "age": 31},
                        {"id": 2, "position": "SS", "height_in": 72, "weight_lb": 190, "age": 28}])
    vel = pd.DataFrame([{"id": 1, "fastball_mph": 98.2}, {"id": 2, "fastball_mph": 80.0}])
    g = C.pitcher_groups(stats, ppl, vel)
    assert list(g["id"]) == [1] and g.iloc[0]["group"] == "Closer" and g.iloc[0]["velocity_band"] == "95.5+ mph"
