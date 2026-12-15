import pandas as pd

from mlb_bias.players import labels


def test_refresh_keeps_human_entries_and_adds_new_players(tmp_path):
    path = tmp_path / "l.csv"
    old = pd.DataFrame({"player_id": [1, 2], "name": ["A", "B"], "mentions": [5, 3],
                        "label": ["x", ""], "label_source": ["wiki", ""], "confidence": ["high", ""],
                        "annotator": ["me", ""], "notes": ["", ""]})
    old.to_csv(path, index=False)
    fresh = pd.DataFrame({"player_id": [1, 2, 3], "name": ["A", "B", "C"], "mentions": [9, 4, 2]})
    out = labels.merge_with_existing(fresh, path).set_index("player_id")
    assert out.loc[1, "label"] == "x" and out.loc[1, "label_source"] == "wiki"   # kept
    assert out.loc[1, "mentions"] == 9                                           # refreshed
    assert out.loc[3, "label"] == "" and 3 in out.index                          # new player added blank


def test_annotated_player_no_longer_mentioned_is_not_dropped(tmp_path):
    path = tmp_path / "l.csv"
    pd.DataFrame({"player_id": [1, 9], "name": ["A", "Z"], "mentions": [5, 1], "label": ["x", "y"],
                  "label_source": ["", ""], "confidence": ["", ""], "annotator": ["", ""],
                  "notes": ["", ""]}).to_csv(path, index=False)
    fresh = pd.DataFrame({"player_id": [1], "name": ["A"], "mentions": [5]})
    out = labels.merge_with_existing(fresh, path)
    assert set(out["player_id"]) == {1, 9}
