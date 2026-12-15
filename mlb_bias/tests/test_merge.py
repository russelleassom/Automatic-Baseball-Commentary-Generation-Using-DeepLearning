from mlb_bias.transcribe import merge


def test_merge_turns_joins_same_speaker_within_gap():
    segs = [
        {"start": 0, "end": 2, "text": "Strike one.", "speaker": "SPK0"},
        {"start": 2.5, "end": 4, "text": "Nice pitch.", "speaker": "SPK0"},
        {"start": 4.5, "end": 6, "text": "Indeed.", "speaker": "SPK1"},
        {"start": 20, "end": 22, "text": "Ball two.", "speaker": "SPK1"},
    ]
    turns = merge.merge_turns(segs)
    assert [t["speaker"] for t in turns] == ["SPK0", "SPK1", "SPK1"]
    assert turns[0]["text"] == "Strike one. Nice pitch."


def test_fmt_time():
    assert merge.fmt_time(3725) == "1:02:05"
