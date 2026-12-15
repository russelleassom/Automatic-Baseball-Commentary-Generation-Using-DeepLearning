"""Speech-to-text with faster-whisper (CPU, int8).

Long audio is transcribed in ~10 minute chunks: Whisper's feature extraction on a whole 2.5 h game needs several GB
of RAM (it was OOM-killed on a 7 GB machine), and per-chunk files make a crashed run resumable."""
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from faster_whisper import WhisperModel

from .. import config

SR = 16000
CHUNK = 600.0        # seconds
SEARCH = 5.0         # cut at the quietest 0.5 s within +/- this many seconds of each nominal boundary


def _cut_points(audio, chunk=CHUNK):
    """Chunk boundaries (in samples), each placed at a quiet spot so words are rarely split."""
    n = len(audio)
    cuts, t = [0], chunk
    frame = int(0.5 * SR)
    while t * SR < n - chunk * SR * 0.2:
        lo, hi = int((t - SEARCH) * SR), int((t + SEARCH) * SR)
        seg = audio[lo:hi]
        k = len(seg) // frame
        rms = np.sqrt((seg[:k * frame].reshape(k, frame) ** 2).mean(1))
        cuts.append(lo + int(rms.argmin()) * frame + frame // 2)
        t += chunk
    cuts.append(n)
    return cuts


def _run_chunk(model, audio, prompt, offset):
    segments, _ = model.transcribe(audio, language="en", vad_filter=True, word_timestamps=True,
                                   initial_prompt=prompt, condition_on_previous_text=False)
    out = []
    for s in segments:
        out.append({
            "start": round(s.start + offset, 2), "end": round(s.end + offset, 2), "text": s.text.strip(),
            "words": [{"start": round(w.start + offset, 2), "end": round(w.end + offset, 2), "word": w.word,
                       "p": round(w.probability, 2)} for w in (s.words or [])],
        })
    return out


def transcribe(wav, roster_names=(), model_size=None, offset=0.0, progress=None, chunk_dir=None):
    """Return segments [{start, end, text, words:[{start,end,word,p}]}] with times shifted by offset.

    roster_names go in as an initial prompt so Whisper spells player names correctly.
    chunk_dir: if given, each chunk's result is saved there and reused on a re-run."""
    model = WhisperModel(model_size or config.WHISPER_MODEL, device="cpu",
                         compute_type=config.WHISPER_COMPUTE, cpu_threads=config.CPU_THREADS)
    prompt = ("Baseball broadcast. Players: " + ", ".join(roster_names)[:600]) if roster_names else None
    audio, _ = sf.read(str(wav), dtype="float32")   # 16 kHz mono; avoids PyAV decoding
    cuts = _cut_points(audio)
    if chunk_dir:
        Path(chunk_dir).mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(len(cuts) - 1):
        cache = Path(chunk_dir) / f"chunk{i:03d}.json" if chunk_dir else None
        if cache and cache.exists():
            part = json.load(open(cache))
        else:
            part = _run_chunk(model, audio[cuts[i]:cuts[i + 1]], prompt, offset + cuts[i] / SR)
            if cache:
                json.dump(part, open(cache, "w"))
        out.extend(part)
        if progress:
            progress(out)
    return out
