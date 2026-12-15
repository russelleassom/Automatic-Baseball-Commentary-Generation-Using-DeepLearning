import os
from pathlib import Path

SEASON = 2026
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
INVENTORY_DIR = DATA / "inventory"
AUDIO_DIR = DATA / "raw_audio"
TRANSCRIPT_DIR = DATA / "transcripts"
MANIFEST = DATA / "manifest.csv"

GAME_TYPES = "R,F,D,L,W"
WHISPER_MODEL = "small"
WHISPER_COMPUTE = "int8"
# Whisper threads: MLB_CPU_THREADS overrides; default is about the physical core count (half of logical CPUs, min 2)
CPU_THREADS = int(os.environ.get("MLB_CPU_THREADS", max(2, (os.cpu_count() or 4) // 2)))
DEFAULT_SPEAKERS = 3
MIN_FULL_GAME_SECONDS = 2 * 3600

for d in (INVENTORY_DIR, AUDIO_DIR, TRANSCRIPT_DIR):
    d.mkdir(parents=True, exist_ok=True)
