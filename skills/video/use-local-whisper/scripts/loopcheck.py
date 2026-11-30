#!/usr/bin/env python3
"""loopcheck.py FILE... : Whisper loop detector. Run it on every transcript and SRT before you trust it.

Whisper sometimes gets stuck and repeats one line for minutes (real case: one caption line repeated 398 times
in a long-form SRT, and a caption-sync check still passed because each repeat sat on some speech).
FILE = an .srt (cue texts) or a words.json from transcribe.py ([{"w", "s", "e"}], grouped into ~8-word units).

FAIL (exit 1) if any unit repeats more than 3 times in a row, or any 3-8 word phrase occurs more than 20 times
inside one 10-minute window. Fix: re-transcribe that stretch (another backend or model, or split the audio
there); with whisper.cpp, `--max-context 0` stops most loops.
"""
import collections, json, os, re, sys


def srt_units(path):
    out = []
    for b in open(path, encoding="utf-8", errors="replace").read().strip().split("\n\n"):
        l = b.strip().split("\n")
        if len(l) >= 3 and " --> " in l[1]:
            h, m, s = l[1].split(" --> ")[0].replace(",", ".").split(":")
            out.append((int(h) * 3600 + int(m) * 60 + float(s), " ".join(l[2:])))
    return out


def words_units(path, maxw=8):
    d = json.load(open(path))
    words = d.get("words", d) if isinstance(d, dict) else d
    out, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= maxw or re.search(r"[.!?]$", w.get("w", "")):
            out.append((cur[0].get("s", 0.0), " ".join(x.get("w", "") for x in cur))); cur = []
    if cur:
        out.append((cur[0].get("s", 0.0), " ".join(x.get("w", "") for x in cur)))
    return out


def norm(t):
    return re.sub(r"[^a-z0-9 ]", "", t.lower()).strip()


def check(path):
    U = srt_units(path) if path.lower().endswith(".srt") else words_units(path)
    run, worst, at = 1, 1, None
    for i in range(1, len(U)):
        run = run + 1 if norm(U[i][1]) and norm(U[i][1]) == norm(U[i - 1][1]) else 1
        if run > worst:
            worst, at = run, U[i]
    words = [(t, w) for t, txt in U for w in norm(txt).split()]
    end = max([t for t, _ in words] or [0])
    hot = set()
    for n in range(3, 9):
        for w0 in range(0, int(end) + 1, 300):
            seg = [w for t, w in words if w0 <= t < w0 + 600]
            for ph, k in collections.Counter(" ".join(seg[j:j + n]) for j in range(len(seg) - n + 1)).items():
                if k > 20:
                    hot.add((k, ph, w0))
    ok = worst <= 3 and not hot
    msg = f"{'PASS' if ok else 'FAIL'} {os.path.basename(path)}: {len(U)} units, longest identical run {worst}"
    if worst > 3:
        msg += f" at {at[0]:.1f}s '{at[1][:50]}'"
    if hot:
        msg += f"; repeated phrases (count, phrase, window start s): {sorted(hot, reverse=True)[:5]}"
    print(msg)
    return ok


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(0 if all([check(f) for f in sys.argv[1:]]) else 1)
