# Take mapping: transcripts -> videos, hooks, bodies, clean pieces

Read this before writing `pieces.json`. It is how the retakes come out.

## 1. Find the record sheet
- The sheet the creator filmed from (`RECORD-SHEET.md` from reel-ideation, or any script list). Each video on it has
  an id (V1, R6...), 2 or 3 hooks (A/B/C), a body, sometimes endings.
- No sheet? Map from the transcripts alone: a new topic = a new video; short standalone lines before a body = hooks.

## 2. Match by meaning, not by words
- Creators freestyle. Match a take to the sheet by topic and intent, never by exact wording. A video scripted as
  "4 rules for data safety" can come out as "who owns the AI accounts": same video. Note it, and plan the edit from
  what was SAID.
- Slates get skipped and "again" never gets said. Retakes show up as the same opening words repeated within seconds.
- One clip can hold several videos, or one video can span clips. Note the clip for every piece.

## 3. Take rules
- **Keep the LAST clean take** of each line. Earlier takes are dropped, unless an earlier one is clean and worded
  differently enough to be a real hook test: keep it as `hookA-alt`.
- **Drop false starts and restarts.** "The first thing is obviously data. You don't want customers." then "The
  biggest thing is data..." = keep the second.
- A body that opens with a punchy line can also export that line as its own hook (`hookC`).
- **Dead gaps** (no speech, reaching for the camera, settling) stay outside the ranges. Inner silences over 0.36 s
  are compressed to 0.24 s by `cut_pieces.py`, so only exclude what is not part of the take.
- **In and out points within about 0.1 s of the words**: no settling at the head, no reach for the camera at the tail.
  `python3 scripts/silence.py clip.mp4 12.0:14.5` prints the dB envelope so you can place a cut in the real gap.

## 4. Claims: cut, don't ship
- Cut any number that was not measured (cut at word boundaries, or drop the take).
- Flag strong generalisations for the creator ("complete scam"): HOLD until they say yes.
- No client names, no prices, unless the creator confirms they may be public.

## 5. Count the reels (tell the creator early)
Per video: reels possible = recorded hooks (A, B, C, alt) + 1 or 2 cold opens (a strong body line that works as a first
sentence). Say it as: "N videos recorded, M reels possible. Not recorded: <list>." Then list numbering gaps
(`ingest.py` prints them) mapped to the sheet: what to re-record.

## 6. Files you write
`<session>/pieces.json` (source seconds):
```json
[{"name": "V4_hookA", "clip": "0812", "ranges": [[6.46, 11.56]]},
 {"name": "V4_body",  "clip": "0812", "ranges": [[31.46, 83.72]]},
 {"name": "V4_FULL",  "clip": "0812", "ranges": [[6.46, 11.56], [31.46, 83.72]]},
 {"name": "ENDING",   "src": "/abs/path/ending.mp4", "ranges": [[0, 5.14]], "mirror": false}]
```
Names: `<VID>_hookA|hookA-alt|hookB|hookC|body|FULL`. FULL = default hook + body (a reference cut to watch, so you
see the reel in one go before the edit).

Log every take decision (kept / dropped, source seconds, why) in `<session>/LOG.md` and in TAKE-MAP.md.

## 7. Run and prove
```bash
python3 scripts/cut_pieces.py <session> [--mirror]      # every missing piece
python3 scripts/verify_pieces.py <session>              # re-transcribe each piece + silence check; RE-CUT must be none
```
Read every piece's text: the words must be the take you meant, nothing doubled, nothing cut mid-word. A piece with
dead air at the head or tail: adjust its range, delete `pieces/<piece>.mp4`, cut it again.
