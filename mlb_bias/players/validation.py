"""Check the model against a person: a blind review sample, then accuracy statistics.

Workflow: `validate --make-sheet` writes a shuffled sheet WITHOUT the model's answer. A reviewer fills `reviewer_label`
(from sources, using the MLB categories) and `reviewer_source`. `validate --score` compares them with the model."""
import pandas as pd

from .. import config
from .labels import LABEL_VALUES, LABELS_DIR

SHEET = LABELS_DIR / "validation_sample.csv"
REPORT = LABELS_DIR / "validation_report.md"
MODEL_CATS = ["Black", "White", "Latino/Hispanic", "Asian", "Unmapped (Middle Eastern)"]


def stratified_sample(est, n=100, min_per=10, seed=0):
    """Sample usable estimates so every model category is represented (>= min_per where available)."""
    ok = est[est["status"] == "ok"]
    parts, left = [], n
    groups = {c: g for c, g in ok.groupby("model_estimate")}
    for c, g in groups.items():                       # first guarantee a floor per category
        take = min(len(g), min_per)
        parts.append(g.sample(take, random_state=seed)); left -= take
    rest = ok.drop(pd.concat(parts).index) if parts else ok
    if left > 0 and len(rest):
        parts.append(rest.sample(min(left, len(rest)), random_state=seed))
    return pd.concat(parts).sample(frac=1, random_state=seed)      # shuffled: order does not hint at the estimate


def birth_country_sample(est, lab, exclude, n=30, seed=0):
    """Players born in Latin America / the Caribbean with a usable estimate, not already sampled. They are drawn by birth
    region, not by the model's answer, so the sheet shows where the model puts players it may miss."""
    ids = lab.loc[lab["nationality_group"] == "Latin America & Caribbean", "player_id"]
    pool = est[(est["status"] == "ok") & est["player_id"].isin(ids) & ~est["player_id"].isin(exclude)]
    return pool.sample(min(n, len(pool)), random_state=seed)


def make_sheet(n=100, n_birth_country=30):
    est = pd.read_csv(config.DATA / "players" / "estimates.csv")
    photos = pd.read_csv(config.DATA / "players" / "photos.csv")
    lab = pd.read_csv(LABELS_DIR / "player_labels.csv")
    main = stratified_sample(est, n)[["player_id"]].assign(sample="model-stratified")
    extra = birth_country_sample(est, lab, set(main["player_id"]), n_birth_country)[["player_id"]] \
        .assign(sample="birth-country")
    s = pd.concat([main, extra]).merge(photos[["player_id", "file", "page"]], on="player_id")
    s = s.merge(lab[["player_id", "name", "team", "birth_country"]], on="player_id", how="left")
    s["reviewer_label"], s["reviewer_source"], s["reviewer"] = "", "", ""
    s = s.sample(frac=1, random_state=1)          # shuffle the two samples together
    s[["player_id", "name", "team", "birth_country", "sample", "file", "page", "reviewer_label", "reviewer_source",
       "reviewer"]].to_csv(SHEET, index=False)
    return len(s)


def score(sheet, est):
    """Accuracy statistics for the model vs reviewer labels on the rows the reviewer has filled in."""
    d = sheet[sheet["reviewer_label"].astype(str).str.strip().isin([v for v in LABEL_VALUES if v != "Unknown"])]
    d = d.merge(est[["player_id", "model_estimate", "confidence"]], on="player_id")
    out = {"n": len(d)}
    if not len(d):
        return out, d
    d = d.assign(correct=d["reviewer_label"] == d["model_estimate"])
    out["accuracy"] = d["correct"].mean()
    out["by_reviewer_label"] = d.groupby("reviewer_label")["correct"].agg(["mean", "size"]).rename(
        columns={"mean": "recall", "size": "n"})
    out["by_model_estimate"] = d.groupby("model_estimate")["correct"].agg(["mean", "size"]).rename(
        columns={"mean": "precision", "size": "n"})
    if "sample" in d.columns:                      # the birth-country rows are oversampled, so report them apart
        out["by_sample"] = d.groupby("sample")["correct"].agg(["mean", "size"]).rename(
            columns={"mean": "agreement", "size": "n"})
    out["confusion"] = pd.crosstab(d["reviewer_label"], d["model_estimate"])
    bw = d[d["reviewer_label"].isin(["Black", "White"]) & d["model_estimate"].isin(["Black", "White"])]
    out["black_vs_white_accuracy"] = bw["correct"].mean() if len(bw) else None
    out["black_vs_white_n"] = len(bw)
    d["conf_band"] = pd.cut(d["confidence"], [0, .6, .8, 1.01], labels=["<0.6", "0.6-0.8", ">0.8"])
    out["by_confidence"] = d.groupby("conf_band", observed=True)["correct"].agg(["mean", "size"])
    return out, d


def write_report():
    sheet = pd.read_csv(SHEET, dtype=str).fillna("")
    sheet["player_id"] = sheet["player_id"].astype(int)
    est = pd.read_csv(config.DATA / "players" / "estimates.csv")
    m, _ = score(sheet, est)
    L = ["# Model vs reviewer: validation", "", f"Reviewed rows: {m['n']}", ""]
    if m["n"]:
        L += [f"Overall agreement: {m['accuracy']:.1%}", "",
              f"Black vs White only ({m['black_vs_white_n']} players where both say Black or White): "
              f"{m['black_vs_white_accuracy']:.1%}" if m["black_vs_white_accuracy"] is not None else "",
              "", "Recall by reviewer label:", "", m["by_reviewer_label"].round(3).to_markdown(), "",
              "Precision by model estimate:", "", m["by_model_estimate"].round(3).to_markdown(), "",
              "Confusion matrix (rows = reviewer, columns = model):", "", m["confusion"].to_markdown(), "",
              "Agreement by model confidence:", "", m["by_confidence"].round(3).to_markdown(), ""]
    else:
        L.append("No reviewer labels filled in yet.")
    REPORT.write_text("\n".join(L) + "\n")
    return m
