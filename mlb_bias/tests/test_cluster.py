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
