"""Group players by physical build and 2026 performance (k-means on standardised features).

Hitters and pitchers are clustered separately because they are described by different statistics.
Only height, weight, age and on-field statistics are used. No birthplace, name or demographic attribute is a feature."""
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

HITTER_FEATURES = ["avg", "obp", "iso", "k_pct", "bb_pct", "hr_pa", "sb_600", "go_ao", "height_in", "weight_lb", "age"]
PITCHER_FEATURES = ["k_pct", "bb_pct", "hr_9", "whip", "go_ao", "gs_share", "ip_per_g", "height_in", "weight_lb", "age"]
MIN = {"hitter": 100, "pitcher": 20}        # PA / IP needed to define the clusters
MIN_ASSIGN = {"hitter": 20, "pitcher": 5}   # smaller samples are assigned afterwards and flagged low_sample


def _num(s):
    return pd.to_numeric(s, errors="coerce")


def innings(s):
    """'12.1' means 12 and 1/3 innings."""
    def one(x):
        whole, _, frac = str(x).partition(".")
        return int(whole) + (int(frac or 0) / 3 if frac in ("0", "1", "2", "") else 0)
    return s.map(one)


def hitter_features(stats, ppl):
    d = stats.drop(columns=["age"], errors="ignore").merge(ppl, on="id", how="inner")
    pa = _num(d["plateAppearances"])
    out = pd.DataFrame({"id": d["id"], "name": d["name"], "team": d["team"], "position": d["position"], "n": pa})
    out["avg"], out["obp"], slg = _num(d["avg"]), _num(d["obp"]), _num(d["slg"])
    out["iso"] = slg - out["avg"]
    out["k_pct"], out["bb_pct"] = _num(d["strikeOuts"]) / pa, _num(d["baseOnBalls"]) / pa
    out["hr_pa"], out["sb_600"] = _num(d["homeRuns"]) / pa, _num(d["stolenBases"]) / pa * 600
    out["go_ao"] = _num(d["groundOuts"]) / _num(d["airOuts"]).clip(lower=1)
    for c in ("height_in", "weight_lb", "age"):
        out[c] = _num(d[c])
    return out.replace([np.inf, -np.inf], np.nan)


def pitcher_features(stats, ppl):
    d = stats.drop(columns=["age"], errors="ignore").merge(ppl, on="id", how="inner")
    ip, bf = innings(d["inningsPitched"]), _num(d["battersFaced"])
    out = pd.DataFrame({"id": d["id"], "name": d["name"], "team": d["team"], "position": d["position"], "n": ip})
    out["k_pct"], out["bb_pct"] = _num(d["strikeOuts"]) / bf, _num(d["baseOnBalls"]) / bf
    out["hr_9"] = _num(d["homeRuns"]) / ip * 9
    out["whip"] = _num(d["whip"])
    out["go_ao"] = _num(d["groundOuts"]) / _num(d["airOuts"]).clip(lower=1)
    g = _num(d["gamesPitched"]).clip(lower=1)
    out["gs_share"], out["ip_per_g"] = _num(d["gamesStarted"]) / g, ip / g
    for c in ("height_in", "weight_lb", "age"):
        out[c] = _num(d[c])
    return out.replace([np.inf, -np.inf], np.nan)


def choose_k(Z, ks=range(3, 8), min_share=0.05, seed=0):
    """Silhouette score for each k; the best k whose smallest cluster still holds >= min_share of players."""
    scores = {}
    for k in ks:
        lab = KMeans(k, n_init=20, random_state=seed).fit_predict(Z)
        small = np.bincount(lab).min() / len(lab)
        scores[k] = (round(float(silhouette_score(Z, lab)), 3), small >= min_share)
    ok = [k for k, (_, good) in scores.items() if good] or list(scores)
    return max(ok, key=lambda k: scores[k][0]), scores


def describe(centroid_z, features, top=3, thresh=0.5):
    """Plain-language label from the features where a cluster's centre is furthest from the average."""
    order = sorted(zip(features, centroid_z), key=lambda t: -abs(t[1]))
    parts = [f"{'high' if z > 0 else 'low'} {f}" for f, z in order[:top] if abs(z) >= thresh]
    return ", ".join(parts) or "near-average profile"


def fit_group(feat, features, group, k=None, seed=0):
    """Cluster players with enough playing time; assign the rest. Returns (table, info)."""
    d = feat.dropna(subset=features).copy()
    core = d[d["n"] >= MIN[group]]
    scaler = StandardScaler().fit(core[features])
    Z = scaler.transform(core[features])
    best, scores = choose_k(Z, seed=seed)
    k = k or best
    km = KMeans(k, n_init=20, random_state=seed).fit(Z)
    d = d[d["n"] >= MIN_ASSIGN[group]].copy()
    Zall = scaler.transform(d[features])
    d["cluster"] = km.predict(Zall)
    d["dist"] = np.linalg.norm(Zall - km.cluster_centers_[d["cluster"]], axis=1)
    d["low_sample"] = d["n"] < MIN[group]
    labels = {c: describe(km.cluster_centers_[c], features) for c in range(k)}
    d["cluster_label"] = d["cluster"].map(labels)
    d["group"] = group
    # cluster ids are arbitrary; number them by size so reruns read consistently
    info = {"k": k, "best_k": best, "scores": scores, "labels": labels, "scaler": scaler, "km": km,
            "features": features, "n_core": len(core)}
    return d, info
