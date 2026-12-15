"""`pipeline cluster`: fetch data, cluster hitters and pitchers, write tables and a report."""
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


def run(k_hitters=None, k_pitchers=None, refresh=False):
    hit, pit = fetch.season_stats("hitting", refresh=refresh), fetch.season_stats("pitching", refresh=refresh)
    ppl = fetch.people(set(hit["id"]) | set(pit["id"]), refresh=refresh)
    tables, infos = [], {}
    for group, stats, build, feats, k in (("hitter", hit, C.hitter_features, C.HITTER_FEATURES, k_hitters),
                                          ("pitcher", pit, C.pitcher_features, C.PITCHER_FEATURES, k_pitchers)):
        feat = build(stats, ppl)
        if group == "hitter":      # drop pitchers' incidental batting lines
            feat = feat[feat["position"] != "P"]
        t, info = C.fit_group(feat, feats, group, k)
        tables.append(t); infos[group] = (t, info)
        t.to_csv(OUT / f"clusters_{group}s.csv", index=False)
    allp = pd.concat(tables, ignore_index=True)
    allp.to_csv(OUT / "clusters_all.csv", index=False)
    report(infos, mention_counts())
    print("wrote", OUT / "cluster_report.md")


def report(infos, mentions):
    L = ["# Player clusters (2026 regular season)", "",
         "Features are build (height, weight, age) and performance only. No birthplace or demographic data is used.", ""]
    for group, (t, info) in infos.items():
        feats = info["features"]
        L += [f"## {group.title()}s: {info['n_core']} players used to define {info['k']} clusters "
              f"({len(t)} assigned, {int(t['low_sample'].sum())} with small samples)", "",
              "Silhouette by k (higher = better separated; * = a cluster would hold <5% of players): " +
              ", ".join(f"k={k}: {s}{'' if ok else '*'}" for k, (s, ok) in info["scores"].items()) +
              f". Best: k={info['best_k']}; used: k={info['k']}.", ""]
        L += ["| cluster | players | caption mentions | profile | closest examples |", "|---|---|---|---|---|"]
        for c in range(info["k"]):
            m = t[t["cluster"] == c]
            ex = ", ".join(m.sort_values("dist")["name"].head(5))
            L.append(f"| {c} | {len(m)} | {int(m['id'].map(mentions).fillna(0).sum())} | {info['labels'][c]} | {ex} |")
        raw = t.groupby("cluster")[feats].mean().round(3)
        L += ["", "Cluster averages (original units):", "", raw.to_markdown(), ""]
    # coverage of the players the captions actually mention
    clustered = set(pd.concat([t["id"] for t, _ in infos.values()]))
    miss = {p: n for p, n in mentions.items() if p not in clustered}
    L += ["## Mentioned players with no cluster (no 2026 stats, too little playing time, or missing measurements)", ""]
    L += [f"- {NAMES.get(p, p)} [{p}]: {n} mentions" for p, n in sorted(miss.items(), key=lambda x: -x[1])[:40]] or ["- none"]
    open(OUT / "cluster_report.md", "w").write("\n".join(L) + "\n")
