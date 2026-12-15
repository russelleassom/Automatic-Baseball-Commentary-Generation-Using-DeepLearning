# mlb_bias: MLB commentary transcripts for a bias study

Pipeline: find official full-game videos for a season, download audio, transcribe with Whisper, label speakers.

## Setup (Windows, PowerShell)
1. Install Python 3.12 and Node.js (LTS). Node is needed so yt-dlp can solve YouTube's download challenge.
2. From the repo root:
   ```powershell
   py -3.12 -m venv mlb_bias\.venv
   mlb_bias\.venv\Scripts\python -m pip install -r mlb_bias\requirements.txt
   ```
   (This installs CPU PyTorch. Whisper runs on the CPU: faster-whisper can't use AMD GPUs.)
3. Optional: `$env:MLB_CPU_THREADS = 8` to choose how many threads Whisper uses.

## Run
```powershell
# 1. find which 2026 games have official full-game videos (writes mlb_bias\data\inventory\youtube_2026.csv)
mlb_bias\.venv\Scripts\python -m mlb_bias.pipeline inventory --season 2026

# 2. transcribe one game. First try a short slice to check speed and quality:
mlb_bias\.venv\Scripts\python -m mlb_bias.pipeline sample --game-pk 849799 --start 1200 --minutes 10 --browser chrome --keep-audio
# then the whole game (omit --minutes):
mlb_bias\.venv\Scripts\python -m mlb_bias.pipeline sample --game-pk 849799 --browser chrome --keep-audio
```
- `--browser chrome|edge|firefox` reads your YouTube login from that browser (close it first). No cookies file needed.
- Results: `mlb_bias\data\transcripts\<gamePk>.txt` (readable) and `.json` (words, times, speakers).
- Transcription is saved per 10-minute chunk in `mlb_bias\data\cache\`, so a crashed run resumes where it stopped.

## Tests
`mlb_bias\.venv\Scripts\python -m pytest mlb_bias\tests`

## Status
- Only about 12 official 2026 postseason games exist as full YouTube uploads (plus about 13 hand-picked regular-season games).
- Speaker labelling (3 clusters) is a rough first pass: it separates the main voices but makes boundary errors.

## Player groups and labels
- `pipeline cluster` groups hitters (5 k-means clusters on build + performance) and pitchers (starter / middle relief /
  closer, split by Savant fastball velocity). Output: `data/players/clusters_all.csv`, `cluster_report.md`.
- `pipeline labels` writes `labels/player_labels.csv`: one row per player mentioned in the captions, with birth country,
  birth state and draft year as **context for the annotator** (these are not race and are never used as features).
  `nationality_group` (United States / Canada / Latin America & Caribbean / Asia / Europe / Oceania / Africa) and
  `born_outside_us` come from birth country; they describe nationality, not race.
  Allowed `label` values follow the categories in MLB's diversity report: Black, Latino/Hispanic, Asian,
  Pacific Islander/Native Hawaiian, Native American, White, Unknown. Re-running prints any label outside that list
  and any label without a source.
  The columns `label`, `label_source`, `confidence`, `annotator`, `notes` are filled in by a person; re-running the command
  keeps everything already entered. Every label needs a source (e.g. a self-identification or published profile).
  Race is not estimated automatically from names or photos. Neither MLB's API nor Retrosheet has a race/ethnicity field.
- The labels file is git-ignored by default; remove the line from `.gitignore` if you decide to track it.
