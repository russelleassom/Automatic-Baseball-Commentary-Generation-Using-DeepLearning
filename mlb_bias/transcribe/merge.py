"""Write transcripts to disk (JSON for analysis, TXT for reading)."""
import json

from .. import config


def fmt_time(s):
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def merge_turns(segments, max_gap=1.5):
    """Join consecutive segments by the same speaker into one turn."""
    turns = []
    for s in segments:
        if turns and turns[-1]["speaker"] == s.get("speaker") and s["start"] - turns[-1]["end"] <= max_gap:
            turns[-1]["end"] = s["end"]
            turns[-1]["text"] += " " + s["text"]
        else:
            turns.append({"speaker": s.get("speaker", "UNK"), "start": s["start"], "end": s["end"], "text": s["text"]})
    return turns


def write(game_pk, meta, segments):
    base = config.TRANSCRIPT_DIR / str(game_pk)
    with open(f"{base}.json", "w") as f:
        json.dump({"meta": meta, "segments": segments}, f, ensure_ascii=False, indent=1)
    with open(f"{base}.txt", "w") as f:
        for t in merge_turns(segments):
            f.write(f"[{fmt_time(t['start'])}] {t['speaker']}: {t['text']}\n")
    return base
