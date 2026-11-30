#!/bin/sh
# watchdog.sh SESSION_DIR cmd...
# Runs a long job (copy, transcribe, cut, a batch of edits) and restarts it if it stalls: no ffmpeg/whisper
# process AND no file under SESSION_DIR changed for 10 minutes. At most 3 restarts. Every script in this skill
# skips finished files, so a restart resumes where it stopped. Real lesson: two queued jobs each waited for the
# other's ffmpeg to finish and both sat dead for 15 minutes.
# While the file named by INGEST_PAUSE_FILE exists (you are recording), the stall check is skipped.
S=$1; shift; LOG=$S/LOG.md; n=0
while true; do
  "$@" & pid=$!
  echo "- $(date +%H:%M) watchdog: started pid $pid: $*" >> "$LOG"
  while kill -0 $pid 2>/dev/null; do
    sleep 60
    if [ -n "${INGEST_PAUSE_FILE:-}" ] && [ -e "$INGEST_PAUSE_FILE" ]; then continue; fi
    busy=$(pgrep -f "ffmpeg|whisper|cut_pieces.py|transcribe.py" | wc -l | tr -d ' ')
    fresh=$(find "$S" -type f -mmin -10 ! -name LOG.md 2>/dev/null | head -1)
    if [ "$busy" -eq 0 ] && [ -z "$fresh" ]; then
      echo "- $(date +%H:%M) watchdog: STALL (no encoder, no new file for 10 min), killing $pid" >> "$LOG"
      pkill -P $pid 2>/dev/null; kill $pid 2>/dev/null; break
    fi
  done
  wait $pid 2>/dev/null; rc=$?
  [ $rc -eq 0 ] && { echo "- $(date +%H:%M) watchdog: job done" >> "$LOG"; exit 0; }
  n=$((n+1))
  [ $n -gt 3 ] && { echo "- $(date +%H:%M) watchdog: gave up after 3 restarts (rc $rc)" >> "$LOG"; exit 1; }
  echo "- $(date +%H:%M) watchdog: restart $n (rc $rc)" >> "$LOG"; sleep 5
done
