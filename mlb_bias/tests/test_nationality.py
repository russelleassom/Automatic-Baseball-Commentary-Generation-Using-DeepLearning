import pandas as pd

from mlb_bias.players import labels, nationality as N


def test_groups_and_us_birth():
    assert N.nationality_group("USA") == "United States" and N.born_outside_us("USA") is False
    assert N.nationality_group("Puerto Rico") == "Latin America & Caribbean" and N.born_outside_us("Puerto Rico") is True
    assert N.nationality_group("Republic of Korea") == "Asia"
    assert N.nationality_group(None) == "Unknown" and N.born_outside_us(float("nan")) is None
    assert N.nationality_group("Atlantis") == "Other"


def test_label_validation():
    df = pd.DataFrame([
        {"player_id": 1, "name": "A", "label": "Black", "label_source": "published profile"},
        {"player_id": 2, "name": "B", "label": "Latino/Hispanic", "label_source": ""},
        {"player_id": 3, "name": "C", "label": "Latino", "label_source": "x"},
        {"player_id": 4, "name": "D", "label": "", "label_source": ""},
        {"player_id": 5, "name": "E", "label": "Unknown", "label_source": ""}])
    msgs = labels.problems(df)
    assert len(msgs) == 2 and "no label_source" in msgs[0] and "not one of" in msgs[1]
