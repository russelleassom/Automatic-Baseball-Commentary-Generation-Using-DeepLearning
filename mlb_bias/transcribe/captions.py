"""Parse YouTube auto-caption VTT files into clean text segments.

YouTube's auto captions are 'rolling': each cue repeats the previous line and adds new words, and word-level
timing is embedded as <00:00:01.234><c> word</c> tags. We use the word tags to rebuild one word list with times."""
import html
import re

_TS = re.compile(r"(\d+):(\d\d):(\d\d)\.(\d{3})")
_CUE = re.compile(r"^(\d+:\d\d:\d\d\.\d{3}) --> (\d+:\d\d:\d\d\.\d{3})")
_TAG = re.compile(r"<(\d+:\d\d:\d\d\.\d{3})><c>(.*?)</c>")


def _secs(ts):
    h, m, s, ms = map(int, _TS.match(ts).groups())
    return h * 3600 + m * 60 + s + ms / 1000


def parse_vtt(path):
    """Return a list of {start, word} in time order, de-duplicated."""
    words, last_end, pending_turn = [], -1.0, False
    lines = open(path, encoding="utf-8").read().splitlines()
    i = 0
    while i < len(lines):
        m = _CUE.match(lines[i])
        if not m:
            i += 1
            continue
        start, end = _secs(m[1]), _secs(m[2])
        i += 1
        text = []
        while i < len(lines) and lines[i].strip():
            text.append(lines[i]); i += 1
        # the line carrying <c> tags holds the new words with their start times
        for ln in text:
            if "<c>" in ln:
                first = re.sub(r"<.*", "", ln).strip()       # untagged first word of the cue
                items = [(start, first)] if first else []
                items += [(_secs(t), w.strip()) for t, w in _TAG.findall(ln)]
                for t, w in items:
                    if w and t > last_end - 1e-6:
                        w = html.unescape(w)
                        turn = w.startswith(">>")          # YouTube marks a change of speaker with ">>"
                        if turn:
                            w = w[2:].strip()
                            pending_turn = True
                        if not w:
                            continue
                        entry = {"start": round(t, 2), "word": w}
                        if pending_turn:
                            entry["turn"] = True; pending_turn = False
                        words.append(entry); last_end = t + 1e-3
    return words


def to_segments(words, gap=1.0, max_len=25.0):
    """Group words into segments split at pauses > gap seconds."""
    segs, cur = [], None
    for w in words:
        if cur and (w["start"] - cur["end"] > gap or w["start"] - cur["start"] > max_len):
            segs.append(cur); cur = None
        if not cur:
            cur = {"start": w["start"], "end": w["start"], "text": ""}
        cur["text"] += (" " if cur["text"] else "") + w["word"]
        cur["end"] = w["start"] + 0.4
    if cur:
        segs.append(cur)
    return segs
