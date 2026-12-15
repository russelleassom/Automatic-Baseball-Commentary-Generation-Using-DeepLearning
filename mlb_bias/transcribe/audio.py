"""Download audio with yt-dlp and convert to 16 kHz mono WAV."""
import subprocess
import sys

import imageio_ffmpeg

from .. import config

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def download_audio(url, video_id, cookies=None, browser=None):
    """Download the best audio-only stream. Returns the file path."""
    cached = [p for p in config.AUDIO_DIR.glob(f"{video_id}.*") if p.suffix != ".wav"]
    if cached:
        return cached[0]
    out_tpl = str(config.AUDIO_DIR / f"{video_id}.%(ext)s")
    cmd = [sys.executable, "-m", "yt_dlp", "-f", "bestaudio", "--no-playlist", "--no-warnings",
           "--js-runtimes", "node", "-o", out_tpl]
    if cookies:  # a cookies.txt exported from your own logged-in browser
        cmd += ["--cookies", str(cookies)]
    if browser:  # e.g. "chrome", "edge", "firefox": read the login straight from your own browser
        cmd += ["--cookies-from-browser", browser]
    subprocess.run([*cmd, url], check=True)
    files = [p for p in config.AUDIO_DIR.glob(f"{video_id}.*") if p.suffix != ".wav"]
    if not files:
        raise FileNotFoundError(f"yt-dlp produced no audio for {video_id}")
    return files[0]


def to_wav(src, dst, start=0, minutes=None):
    cmd = [FFMPEG, "-y", "-loglevel", "error", "-ss", str(start)]
    if minutes:
        cmd += ["-t", str(int(minutes * 60))]
    cmd += ["-i", str(src), "-ac", "1", "-ar", "16000", str(dst)]
    subprocess.run(cmd, check=True)
    return dst


def prepare(url, video_id, start=0, minutes=None, keep_source=False, cookies=None, audio_file=None, browser=None):
    """Get a 16 kHz WAV for a video: from a local audio_file if given, else download it."""
    src = audio_file or download_audio(url, video_id, cookies, browser)
    keep_source = keep_source or bool(audio_file)
    wav = config.AUDIO_DIR / f"{video_id}.wav"
    to_wav(src, wav, start, minutes)
    if not keep_source:
        src.unlink(missing_ok=True)
    return wav
