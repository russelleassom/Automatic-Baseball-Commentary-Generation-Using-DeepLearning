"""`pipeline cluster`: fetch data, group hitters (k-means) and pitchers (role x velocity), write tables and a report."""
import csv
import glob

import pandas as pd

from .. import config
from . import cluster as C
from . import fetch

OUT = config.DATA / "players"
NAMES = {}


def mention_counts():
    """player_id -> number of caption mentions across all games (names kept in NAMES)."""
    n = {}
    for f in glob.glob(str(config.DATA / "mentions" / "*.csv")):
        for r in csv.DictReader(open(f)):
            if r["player_id"] and r["role"] == "player":
                n[int(r["player_id"])] = n.get(int(r["player_id"]), 0) + 1
                NAMES[int(r["player_id"])] = r["name"]
    return n


def run(k_hitters=None, refresh=False):
    hit, pit = fetch.season_stats("hitting", refresh=refresh), fetch.season_stats("pitching", refresh=refresh)
    vel = fetch.savant_velocity(refresh=refresh)
    ppl = fetch.people(set(hit["id"]) | set(pit["id"]), refresh=refresh)

    feat = C.hitter_features(hit, ppl)
    feat = feat[feat["position"] != "P"]               # drop pitchers' incidental batting lines
    hitters, hinfo = C.fit_group(feat, C.HITTER_FEATURES, "hitter", k_hitters or C.HITTER_K)
    pitchers = C.pitcher_groups(pit, ppl, vel)
    hitters.to_csv(OUT / "clusters_hitters.csv", index=False)
    pitchers.to_csv(OUT / "clusters_pitchers.csv", index=False)

    h = hitters.assign(player_type="hitter", group_id=hitters["cluster"].map(lambda c: f"hitter-{c}"),
                       group_label=hitters["cluster_label"])
    p = pitchers.assign(player_type="pitcher", group_id=pitchers["group"], group_label=pitchers["group"])
    cols = ["id", "name", "team", "position", "player_type", "group_id", "group_label", "low_sample"]
    pd.concat([h[cols], p[cols]], ignore_index=True).to_csv(OUT / "clusters_all.csv", index=False)
    report(hitters, hinfo, pitchers, mention_counts())
    print("wrote", OUT / "cluster_report.md")


def report(hitters, hinfo, pitchers, mentions):
    L = ["# Player groups (2026 regular season)", "",
         "Hitters: k-means on build and performance. Pitchers: role x fastball velocity band. "
         "No birthplace or demographic data is used anywhere.", ""]
    feats = hinfo["features"]
    L += [f"## Hitters: {hinfo['n_core']} players (100+ PA) define {hinfo['k']} clusters; {len(hitters)} assigned, "
          f"{int(hitters['low_sample'].sum())} with small samples", "",
          "Silhouette by k: " + ", ".join(f"k={k}: {s}" for k, (s, _) in hinfo["scores"].items()) + ".", "",
          "| cluster | players | caption mentions | profile | closest examples |", "|---|---|---|---|---|"]
    for c in range(hinfo["k"]):
        m = hitters[hitters["cluster"] == c]
        ex = ", ".join(m.sort_values("dist")["name"].head(5))
        L.append(f"| {c} | {len(m)} | {int(m['id'].map(mentions).fillna(0).sum())} | {hinfo['labels'][c]} | {ex} |")
    L += ["", "Cluster averages (original units):", "", hitters.groupby("cluster")[feats].mean().round(3).to_markdown(), ""]

    L += [f"## Pitchers: {len(pitchers)} (starter = started 50%+ of appearances; closer = {C.CLOSER_MIN_SAVES}+ saves "
          "and not a starter; middle relief = all other relievers)", "",
          "| group | players | caption mentions | avg mph | K% | BB% | WHIP | examples (most mentioned) |",
          "|---|---|---|---|---|---|---|---|"]
    pitchers = pitchers.assign(mentions=pitchers["id"].map(mentions).fillna(0).astype(int))
    bands = [b for _, _, b in C.VELOCITY_BANDS] + ["no velocity data"]
    for role in C.ROLES:
        for band in bands:
            m = pitchers[(pitchers["role"] == role) & (pitchers["velocity_band"] == band)]
            if m.empty:
                continue
            ex = ", ".join(m.sort_values("mentions", ascending=False)["name"].head(4))
            L.append(f"| {role}, {band} | {len(m)} | {m['mentions'].sum()} | {m['mph'].mean():.1f} | "
                     f"{m['k_pct'].mean():.3f} | {m['bb_pct'].mean():.3f} | {m['whip'].mean():.2f} | {ex} |")
    L += ["", f"{int(pitchers['low_sample'].sum())} pitchers threw under {C.MIN['pitcher']:.0f} innings (flagged low_sample).", ""]

    clustered = set(hitters["id"]) | set(pitchers["id"])
    miss = {p: n for p, n in mentions.items() if p not in clustered}
    L += ["## Mentioned players in no group (no 2026 stats, too little playing time, or missing measurements)", ""]
    L += [f"- {NAMES.get(p, p)} [{p}]: {n} mentions" for p, n in sorted(miss.items(), key=lambda x: -x[1])[:40]] or ["- none"]
    open(OUT / "cluster_report.md", "w").write("\n".join(L) + "\n")
