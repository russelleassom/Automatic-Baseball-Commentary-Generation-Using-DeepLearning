# MLB commentary bias study

Does the language MLB broadcasters use differ between groups of players? This project collects broadcast
commentary text, links it to individual players, and (later) groups players by physical and statistical profile
to compare the descriptive words used for each group.

All code is in [`mlb_bias/`](mlb_bias/). See [`mlb_bias/README.md`](mlb_bias/README.md) for setup and commands.

## Plan
1. **Transcripts** - official full-game videos on YouTube (2026 season). YouTube's auto-captions give the text in
   seconds; Whisper plus speaker labelling is available where speaker identity or better accuracy is needed.
2. **Player linking** - every mention of a player, manager or umpire is matched to an MLB Stats API id using that
   game's rosters, including mis-heard spellings (confirmed in `mlb_bias/aliases.json`).
3. **Player groups** - cluster players on height, weight, age and performance data (Stats API / pybaseball).
4. **Language analysis** - POS tagging and dependency parsing to find words describing each player, a bias
   lexicon, frequency and sentiment comparison, and significance tests across groups.

## Status
Steps 1 and 2 are built for the 2026 postseason. Only 14 of the 40 postseason games have an official full-game
upload on YouTube, so this is a proof of concept; a full analysis needs another source of transcripts.

## History
This repository began as a fork of a KBO (Korean baseball) automatic-commentary project. That code
(video models, relay-text templates, NAO robot client) was removed; it remains in the git history.
