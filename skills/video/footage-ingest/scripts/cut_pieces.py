#!/usr/bin/env python3
"""Cut clean pieces (hooks, bodies, endings) out of the raw clips: retakes and false starts out, dead air
compressed, mirrored if you film in selfie view, conformed to one format. This is the "drop the retakes" step.

usage: cut_pieces.py SESSION [piece_name ...] [--mirror] [--fps 30] [--size 1080x1920] [--force]

SESSION/pieces.json (you write it from the transcripts, see references/take-mapping.md):
  [{"name": "V1_hookA", "clip": "0812", "ranges": [[6.46, 11.56]]},
   {"name": "V1_body",  "clip": "0812", "ranges": [[31.46, 83.72]]},
   {"name": "V1_FULL",  "clip": "0812", "ranges": [[6.46, 11.56], [31.46, 83.72]]},
   {"name": "ENDING",   "src": "/abs/path/ending.mp4", "ranges": [[0, 5.14]], "mirror": false}]
  "clip" = any unique part of a file name under SESSION/raw/ (the camera's clip number works);
  "src" = an explicit file instead. Ranges are SOURCE seconds that already exclude the earlier takes, false
  starts and dead gaps. Inside each range, every silence longer than --silence-min is compressed to
  2 x --silence-keep, so the piece has no dead air but keeps a breath.
  Per piece "mirror": true/false overrides --mirror (an ending shot on a phone, a screen clip).

Output: SESSION/pieces/<name>.mp4 (H.264 CRF 18, BT.709 TV range, AAC 48 kHz) and SESSION/work/<name>.edl.json.
After every render: duration == expected, audio == video length, sane size; otherwise it stops.
Safe to re-run: finished pieces are skipped (--force or delete the file to re-cut one).
If the file named by INGEST_PAUSE_FILE exists (for example while you are still recording on this machine), it
waits, and pauses a running encode, until the file is gone.
"""
import argparse, glob, json, os, signal, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from silence import load, env, HOP

PAUSE = os.environ.get("INGEST_PAUSE_FILE")


def paused():
    return bool(PAUSE) and os.path.exists(os.path.expanduser(PAUSE))


def src_of(S, p):
    if p.get("src"):
        return os.path.expanduser(p["src"])
    m = [f for f in glob.glob(f"{S}/raw/**/*", recursive=True)
         if p["clip"] in os.path.basename(f) and f.lower().endswith((".mp4", ".mov"))]
    if len(m) != 1:
        sys.exit(f"clip '{p['clip']}': {len(m)} matching files under {S}/raw (need exactly 1; use \"src\")")
    return m[0]


_env = {}


def tighten(src, ranges, thr, min_run, keep):
    if src not in _env:
        _env[src] = env(load(src))
    e = _env[src]; out = []
    for a, b in ranges:
        i0, i1 = int(round(a / HOP)), min(int(round(b / HOP)), len(e))
        cur, k = a, i0
        while k < i1:
            if e[k] < thr:
                j = k
                while j < i1 and e[j] < thr:
                    j += 1
                s, t = k * HOP, j * HOP
                if t - s > min_run and s > a + 0.05 and t < b - 0.05:
                    out.append((cur, s + keep)); cur = t - keep
                k = j
            else:
                k += 1
        out.append((cur, b))
    return [(round(x, 3), round(y, 3)) for x, y in out if y - x > 0.04]


def render(S, A, name, src, ranges, mirror):
    segs = tighten(src, ranges, A.silence_db, A.silence_min, A.silence_keep)
    exp = sum(y - x for x, y in segs)
    W, H = A.size.split("x")
    args = ["nice", "-n", "15", "ffmpeg", "-v", "error", "-y", "-threads", "4"]
    for x, y in segs:
        args += ["-ss", f"{x}", "-t", f"{y - x:.3f}", "-i", src]
    fc = []
    for i, (x, y) in enumerate(segs):
        d = y - x
        fc.append(f"[{i}:v:0]setpts=PTS-STARTPTS,scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
                  f"crop={W}:{H},format=yuv420p{',hflip' if mirror else ''},fps={A.fps}[v{i}]")
        fc.append(f"[{i}:a:0]asetpts=PTS-STARTPTS,aresample=48000,afade=t=in:d=0.01,"
                  f"afade=t=out:st={max(d - 0.012, 0):.3f}:d=0.012[a{i}]")
    fc.append("".join(f"[v{i}][a{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=1[v][a]")
    D = os.path.join(S, "pieces"); tmp, dst = f"{D}/.{name}.tmp.mp4", f"{D}/{name}.mp4"
    args += ["-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-profile:v", "high", "-pix_fmt", "yuv420p",
             "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
             "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-movflags", "+faststart", tmp]
    while paused():
        time.sleep(30)
    t0 = time.time(); limit = max(180, exp * 12) * 2
    p = subprocess.Popen(args)
    while p.poll() is None:
        time.sleep(1)
        if paused():
            p.send_signal(signal.SIGSTOP); ps = time.time()
            while paused():
                time.sleep(30)
            p.send_signal(signal.SIGCONT); t0 += time.time() - ps
        if time.time() - t0 > limit:
            p.kill(); sys.exit(f"ABORT {name}: over 2x its time budget")
    if p.returncode:
        sys.exit(f"ffmpeg failed on {name}")
    pr = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", tmp],
                                   capture_output=True, text=True).stdout)
    durs = {s["codec_type"]: float(s["duration"]) for s in pr["streams"]}
    size = os.path.getsize(tmp)
    ok = abs(durs["video"] - exp) < 0.15 and abs(durs["video"] - durs["audio"]) < 0.05 and size / 1e6 / (exp / 60) < 300
    if not ok:
        sys.exit(f"CHECK FAIL {name}: expected {exp:.2f}s, got {durs}, {size} bytes")
    os.replace(tmp, dst)
    line = (f"- {time.strftime('%H:%M')} cut {name}.mp4: {len(segs)} segments, {durs['video']:.2f}s (expected {exp:.2f}), "
            f"A/V diff {abs(durs['video'] - durs['audio']):.3f}s, {size / 1e6:.1f} MB, mirror={mirror}")
    print(line, flush=True)
    open(f"{S}/LOG.md", "a").write(line + "\n")
    os.makedirs(f"{S}/work", exist_ok=True)
    json.dump({"name": name, "src": src, "source_ranges": ranges, "kept_segments": segs, "mirror": mirror},
              open(f"{S}/work/{name}.edl.json", "w"), indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session"); ap.add_argument("only", nargs="*")
    ap.add_argument("--mirror", action="store_true", help="flip camera clips (selfie view); never for screen clips")
    ap.add_argument("--fps", type=int, default=30); ap.add_argument("--size", default="1080x1920")
    ap.add_argument("--silence-db", type=float, default=-38.0)
    ap.add_argument("--silence-min", type=float, default=0.36, help="compress silences longer than this (s)")
    ap.add_argument("--silence-keep", type=float, default=0.12, help="keep this much either side of a gap (s)")
    ap.add_argument("--force", action="store_true")
    A = ap.parse_args()
    S = os.path.abspath(os.path.expanduser(A.session))
    pieces = json.load(open(os.path.join(S, "pieces.json")))
    os.makedirs(os.path.join(S, "pieces"), exist_ok=True)
    for p in pieces:
        if A.only and p["name"] not in A.only:
            continue
        if os.path.exists(f"{S}/pieces/{p['name']}.mp4") and not A.force:
            continue
        render(S, A, p["name"], src_of(S, p), p["ranges"], p.get("mirror", A.mirror))
    return 0


if __name__ == "__main__":
    sys.exit(main())
