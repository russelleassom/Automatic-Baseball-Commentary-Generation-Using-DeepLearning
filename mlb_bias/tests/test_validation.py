import pandas as pd

from mlb_bias.players import estimate, validation


def test_category_mapping():
    assert estimate.to_mlb_category("black") == "Black" and estimate.to_mlb_category("latino hispanic") == "Latino/Hispanic"
    assert estimate.to_mlb_category("indian") == "Asian" and estimate.to_mlb_category("zzz") == "Unmapped"


def test_summarize_picks_largest_face_and_flags_multiple():
    faces = [{"region": {"w": 20, "h": 20}, "dominant_race": "white", "race": {"white": 90, "black": 10}},
             {"region": {"w": 80, "h": 90}, "dominant_race": "black", "race": {"white": 20, "black": 80}}]
    s = estimate.summarize(faces)
    assert s["status"] == "multiple_faces" and s["model_estimate"] == "Black" and s["confidence"] == 0.8
    assert estimate.summarize([])["status"] == "no_face"


def test_stratified_sample_has_every_category_and_is_shuffled():
    est = pd.DataFrame({"player_id": range(100), "status": "ok",
                        "model_estimate": ["White"] * 70 + ["Black"] * 20 + ["Asian"] * 5 + ["Latino/Hispanic"] * 5})
    s = validation.stratified_sample(est, n=30, min_per=5)
    assert len(s) == 30 and set(s["model_estimate"]) == {"White", "Black", "Asian", "Latino/Hispanic"}
    assert (s["model_estimate"] == "Asian").sum() == 5


def test_score_counts_only_reviewed_rows():
    sheet = pd.DataFrame({"player_id": [1, 2, 3, 4], "reviewer_label": ["Black", "White", "", "Unknown"]})
    est = pd.DataFrame({"player_id": [1, 2, 3, 4], "model_estimate": ["Black", "Black", "White", "White"],
                        "confidence": [0.9, 0.7, 0.5, 0.5]})
    m, _ = validation.score(sheet, est)
    assert m["n"] == 2 and m["accuracy"] == 0.5 and m["black_vs_white_accuracy"] == 0.5


def test_birth_country_sample_excludes_already_sampled_and_other_regions():
    est = pd.DataFrame({"player_id": range(6), "status": "ok"})
    lab = pd.DataFrame({"player_id": range(6), "nationality_group": ["Latin America & Caribbean"] * 4 + ["United States"] * 2})
    s = validation.birth_country_sample(est, lab, exclude={0}, n=10)
    assert set(s["player_id"]) == {1, 2, 3}
