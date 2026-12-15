"""Build/refresh the player labels file that a human fills in.

One row per player mentioned in the captions. Birth country and draft year are context for the annotator, not labels.
Re-running adds new players and never touches columns a person has already filled in."""
import pandas as pd

from .. import config
from . import fetch
from .run import mention_counts, NAMES

LABELS_DIR = config.ROOT / "labels"
LABELS = LABELS_DIR / "player_labels.csv"
HUMAN_COLS = ["label", "label_source", "confidence", "annotator", "notes"]
AUTO_COLS = ["player_id", "name", "team", "position", "birth_country", "birth_state", "draft_year", "mentions",
             "group_id"]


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


def run():
    LABELS_DIR.mkdir(exist_ok=True)
    df = build()
    df.to_csv(LABELS, index=False)
    done = int((df["label"].astype(str).str.strip() != "").sum())
    print(f"wrote {LABELS}: {len(df)} players, {done} labelled")
