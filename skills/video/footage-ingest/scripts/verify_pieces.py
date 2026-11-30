#!/usr/bin/env python3
"""Prove every cut piece: re-transcribe it and measure its silences. A piece passes when its words are the take you
meant (read them) and it has no dead air: max inner silence <= 0.40 s, head and tail <= 0.15 s.

usage: verify_pieces.py SESSION [--force] [--silence-db -38]
-> SESSION/transcripts/pieces/<piece>.words.json / .txt (use-local-whisper's transcribe.py; set TRANSCRIBE to
   another path if it is not at ~/.claude/skills/use-local-whisper/scripts/transcribe.py), one line per piece,
   and a final "RE-CUT: ..." list. Exit 1 if anything needs a re-cut: adjust its range in pieces.json, delete
   pieces/<piece>.mp4 and run cut_pieces.py again.
"""
import argparse, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from silence import load, env, silent_runs, HOP

TRANSCRIBE = os.environ.get("TRANSCRIBE", os.path.expanduser("~/.claude/skills/use-local-whisper/scripts/transcribe.py"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session"); ap.add_argument("--force", action="store_true")
    ap.add_argument("--silence-db", type=float, default=-38.0)
    A = ap.parse_args()
    S = os.path.abspath(os.path.expanduser(A.session))
    D, T = os.path.join(S, "pieces"), os.path.join(S, "transcripts", "pieces")
    os.makedirs(T, exist_ok=True)
    if not os.path.exists(TRANSCRIBE):
        sys.exit(f"transcribe.py not found at {TRANSCRIBE}: install use-local-whisper or set TRANSCRIBE")
    bad = []
    for f in sorted(os.listdir(D)):
        if not f.endswith(".mp4") or f.startswith("."):
            continue
        n = f[:-4]; words_p = os.path.join(T, n + ".words.json")
        if A.force or not os.path.exists(words_p):
            subprocess.run(["nice", "-n", "15", sys.executable, TRANSCRIBE, os.path.join(D, f), "--out", T],
                           check=True, capture_output=True)
        text = open(os.path.join(T, n + ".txt")).read().strip() if os.path.exists(os.path.join(T, n + ".txt")) else ""
        e = env(load(os.path.join(D, f)))
        L = len(e) * HOP
        runs = silent_runs(e, A.silence_db)
        inner = [(a, b) for a, b in runs if a > 0.1 and b < L - 0.1]
        mx = max([b - a for a, b in inner], default=0)
        head = runs[0][1] if runs and runs[0][0] == 0 else 0
        tail = L - runs[-1][0] if runs and runs[-1][1] >= L - HOP else 0
        flag = "" if mx <= 0.40 and head <= 0.15 and tail <= 0.15 else "  <-- RE-CUT"
        if flag:
            bad.append(n)
        print(f"{f:32s} {L:6.2f}s  max inner silence {mx:.2f}s  head {head:.2f}s  tail {tail:.2f}s{flag}\n    \"{text[:160]}\"")
    print("RE-CUT:", bad if bad else "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
