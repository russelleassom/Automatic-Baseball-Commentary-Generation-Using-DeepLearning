"""Build/refresh the player labels file that a human fills in.

One row per player mentioned in the captions. Birth country and draft year are context for the annotator, not labels.
Re-running adds new players and never touches columns a person has already filled in."""
import pandas as pd

from .. import config
from . import fetch
from .nationality import born_outside_us, nationality_group
from .run import mention_counts, NAMES

LABELS_DIR = config.ROOT / "labels"
LABELS = LABELS_DIR / "player_labels.csv"
HUMAN_COLS = ["label", "label_source", "confidence", "annotator", "notes"]
AUTO_COLS = ["player_id", "name", "team", "position", "birth_country", "birth_state", "nationality_group",
             "born_outside_us", "draft_year", "mentions", "group_id", "model_estimate", "model_confidence",
             "photo_page", "photo_license"]

# Categories MLB uses in its annual diversity report (mlb.com/news/diversity-in-mlb-expanding-in-2023).
# "White" is the remainder category there; "Unknown" means nobody has found a sourced label yet.
LABEL_VALUES = ["Black", "Latino/Hispanic", "Asian", "Pacific Islander/Native Hawaiian", "Native American",
                "White", "Unknown"]


def build():
    mentions = mention_counts()
    ppl = fetch.people(mentions.keys())
    groups = pd.read_csv(config.DATA / "players" / "clusters_all.csv") if (config.DATA / "players" / "clusters_all.csv").exists() \
        else pd.DataFrame(columns=["id", "team", "group_id"])
    df = pd.DataFrame({"player_id": list(mentions), "mentions": list(mentions.values())})
    df["name"] = df["player_id"].map(NAMES)
    df = df.merge(ppl.rename(columns={"id": "player_id"})[["player_id", "position", "birth_country", "birth_state",
                                                          "draft_year"]], on="player_id", how="left")
    df = df.merge(groups.rename(columns={"id": "player_id"})[["player_id", "team", "group_id"]].drop_duplicates("player_id"),
                  on="player_id", how="left")
    est, photos = config.DATA / "players" / "estimates.csv", config.DATA / "players" / "photos.csv"
    for c in ("model_estimate", "model_confidence", "photo_page", "photo_license"):
        df[c] = ""
    if est.exists() and photos.exists():     # model estimates are leads for the annotator, kept apart from `label`
        e = pd.read_csv(est).query("status == 'ok'")[["player_id", "model_estimate", "confidence"]]
        ph = pd.read_csv(photos)[["player_id", "page", "license"]]
        df = df.drop(columns=["model_estimate", "model_confidence", "photo_page", "photo_license"])
        df = df.merge(e.rename(columns={"confidence": "model_confidence"}), on="player_id", how="left") \
               .merge(ph.rename(columns={"page": "photo_page", "license": "photo_license"}), on="player_id", how="left")
    df["nationality_group"] = df["birth_country"].map(nationality_group)
    df["born_outside_us"] = df["birth_country"].map(born_outside_us)
    df["draft_year"] = pd.to_numeric(df["draft_year"], errors="coerce").astype("Int64")
    df = df[AUTO_COLS].sort_values("mentions", ascending=False)
    return merge_with_existing(df, LABELS)


def merge_with_existing(fresh, path):
    """Keep every human-entered value; refresh the automatic columns; add new players at the end."""
    for c in HUMAN_COLS:
        fresh[c] = ""
    if path.exists():
        old = pd.read_csv(path, dtype=str).fillna("")
        keep = old[["player_id"] + HUMAN_COLS].astype({"player_id": "int64"})
        fresh = fresh.drop(columns=HUMAN_COLS).merge(keep, on="player_id", how="left")
        fresh[HUMAN_COLS] = fresh[HUMAN_COLS].fillna("")
        gone = old[~old["player_id"].astype("int64").isin(fresh["player_id"])]   # annotated, no longer mentioned
        if len(gone):
            fresh = pd.concat([fresh, gone.astype({"player_id": "int64"})[list(fresh.columns)]], ignore_index=True)
    return fresh


def problems(df):
    """Human-entry mistakes: a label outside the scheme, or a label with no source."""
    out = []
    lab = df["label"].astype(str).str.strip()
    for _, r in df[(lab != "") & (lab != "nan")].iterrows():
        if r["label"] not in LABEL_VALUES:
            out.append(f"{r['name']} [{r['player_id']}]: label '{r['label']}' is not one of {LABEL_VALUES}")
        elif r["label"] != "Unknown" and not str(r["label_source"]).strip().strip("nan"):
            out.append(f"{r['name']} [{r['player_id']}]: label '{r['label']}' has no label_source")
    return out


def run():
    LABELS_DIR.mkdir(exist_ok=True)
    df = build()
    df.to_csv(LABELS, index=False)
    lab = df["label"].astype(str).str.strip()
    print(f"wrote {LABELS}: {len(df)} players, {int((lab != '').sum())} labelled")
    other = sorted(set(df.loc[df["nationality_group"] == "Other", "birth_country"]))
    if other:
        print("birth countries missing from players/nationality.py REGIONS:", other)
    for p in problems(df):
        print("PROBLEM:", p)
