"""Speaker labelling.

1. Slide a 1.5 s window over every speech region (from Whisper word timestamps) and embed it (ECAPA).
2. Cluster all window embeddings into n speakers.
3. Give each word the majority label of the windows covering it, smooth tiny runs, and
   re-cut segments wherever the speaker changes (so a turn can start mid-segment).
"""
import numpy as np
import soundfile as sf
from sklearn.cluster import KMeans

SR = 16000
WIN, HOP = 1.5, 0.5
MIN_RUN_WORDS = 3   # a run of fewer words than this is absorbed by its neighbours


def _speech_spans(segments):
    """Merge word times into continuous speech spans (gap < 0.4 s)."""
    spans = []
    for s in segments:
        for w in s["words"]:
            if spans and w["start"] - spans[-1][1] < 0.4:
                spans[-1][1] = max(spans[-1][1], w["end"])
            else:
                spans.append([w["start"], w["end"]])
    return spans


def embed_windows(wav, segments, offset=0.0):
    """Return (starts, embeddings) for sliding windows over speech. Times are in game time."""
    import torch
    from speechbrain.inference.speaker import EncoderClassifier
    enc = EncoderClassifier.from_hparams(source="speechbrain/spkrec-ecapa-voxceleb",
                                         savedir="mlb_bias/data/ecapa", run_opts={"device": "cpu"})
    audio, sr = sf.read(str(wav), dtype="float32")
    assert sr == SR, "expected 16 kHz mono wav"
    starts = []
    for a, b in _speech_spans(segments):
        t = a
        while t + WIN <= b + 1e-6:
            starts.append(t); t += HOP
        if b - a < WIN and b - a >= 0.8:   # short span: one window, centred
            starts.append(max(0.0, (a + b) / 2 - WIN / 2))
    embs = []
    for i in range(0, len(starts), 32):
        chunk = []
        for t in starts[i:i + 32]:
            lo = int(max(0, t - offset) * SR)
            x = audio[lo:lo + int(WIN * SR)]
            chunk.append(np.pad(x, (0, int(WIN * SR) - len(x))))
        with torch.no_grad():
            embs.append(enc.encode_batch(torch.from_numpy(np.stack(chunk))).squeeze(1).numpy())
    X = np.concatenate(embs) if embs else np.zeros((0, 192))
    X /= np.linalg.norm(X, axis=1, keepdims=True) + 1e-9
    return np.array(starts), X


def clean_mask(wav, segments, starts, offset=0.0):
    """Pre-filter: keep windows with dense speech (>= 2 words/s) and above-median-ish loudness (> 20th pct).

    Windows that are mostly crowd noise, music or silence carry no usable voice information."""
    audio, _ = sf.read(str(wav), dtype="float32")
    rms = np.array([np.sqrt((audio[int(max(0, t - offset) * SR):int((max(0, t - offset) + WIN) * SR)] ** 2).mean() + 1e-12)
                    for t in starts])
    wt = np.sort(np.array([(w["start"] + w["end"]) / 2 for s in segments for w in s["words"]]))
    wps = (np.searchsorted(wt, starts + WIN) - np.searchsorted(wt, starts)) / WIN
    return (rms > np.percentile(rms, 20)) & (wps >= 2.0)


def cluster(X, n_speakers, keep=None):
    """Mean-centre (removes the shared stadium/channel component), cluster the clean windows with k-means,
    then give every other window the nearest centroid. Average-linkage clustering chained everything into one cluster."""
    keep = np.ones(len(X), bool) if keep is None else keep
    Xc = X - X[keep].mean(0)
    Xc /= np.linalg.norm(Xc, axis=1, keepdims=True) + 1e-9
    km = KMeans(n_speakers, n_init=10, random_state=0).fit(Xc[keep])
    return km.predict(Xc)


def assign(segments, starts, labels):
    """Label words from window votes, smooth, and re-cut segments at speaker changes. Returns new segments."""
    talk = {}
    for l in labels:
        talk[l] = talk.get(l, 0) + 1
    rank = {l: f"SPK{r}" for r, l in enumerate(sorted(talk, key=talk.get, reverse=True))}
    words = [w for s in segments for w in s["words"]]
    mids = np.array([(w["start"] + w["end"]) / 2 for w in words])
    for w, m in zip(words, mids):
        cover = (starts <= m) & (m <= starts + WIN)
        if cover.any():
            vals, counts = np.unique(labels[cover], return_counts=True)
            w["speaker"] = rank[vals[counts.argmax()]]
        else:  # no window covers it: nearest window
            w["speaker"] = rank[labels[np.abs(starts + WIN / 2 - m).argmin()]]
    _smooth(words)
    return _regroup(segments)


def _runs(words):
    runs, i = [], 0
    while i < len(words):
        j = i
        while j + 1 < len(words) and words[j + 1]["speaker"] == words[i]["speaker"]:
            j += 1
        runs.append((i, j)); i = j + 1
    return runs


def _smooth(words):
    changed = True
    while changed:
        changed = False
        runs = _runs(words)
        if len(runs) < 2:
            return
        for k, (i, j) in enumerate(runs):
            if j - i + 1 < MIN_RUN_WORDS:
                nb = runs[k - 1] if k else runs[k + 1]
                if 0 < k < len(runs) - 1 and runs[k - 1][1] - runs[k - 1][0] < runs[k + 1][1] - runs[k + 1][0]:
                    nb = runs[k + 1]
                for w in words[i:j + 1]:
                    w["speaker"] = words[nb[0]]["speaker"]
                changed = True
                break


def _regroup(segments):
    out = []
    for s in segments:
        cur = None
        for w in s["words"]:
            if cur is None or w["speaker"] != cur["speaker"]:
                cur = {"start": w["start"], "end": w["end"], "speaker": w["speaker"], "words": [], "text": ""}
                out.append(cur)
            cur["words"].append(w); cur["end"] = w["end"]; cur["text"] += w["word"]
        # (segment ends always start a new piece: next segment begins a fresh cur)
    for o in out:
        o["text"] = o["text"].strip()
    return out


def diarize(wav, segments, n_speakers=3, offset=0.0, cache=None):
    """cache: optional .npz path; saves/loads the window embeddings so labelling can be redone cheaply."""
    import os
    if cache and os.path.exists(cache):
        z = np.load(cache); starts, X = z["starts"], z["X"]
    else:
        starts, X = embed_windows(wav, segments, offset)
        if cache:
            np.savez(cache, starts=starts, X=X)
    if len(X) < n_speakers:
        for s in segments:
            s["speaker"] = "SPK0"
        return segments
    keep = clean_mask(wav, segments, starts, offset)
    return assign(segments, starts, cluster(X, n_speakers, keep))
