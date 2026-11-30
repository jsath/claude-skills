#!/usr/bin/env python3
"""lipsync_gate.py: the REAL lip-sync gate (longform-edit 1.1).

Checks a FINAL render against the RAW sources (camera originals / raw recordings), segment by segment.
It never compares against an intermediate (an assembly, a previous stage): that is how a course cut once
shipped with audio 52-131 ms late while the older av_sync gate passed (see references/method.md, "Lip sync").

Method (per measurement window, default 5 s):
  picture: the final's frames are matched to the source's frames (temporal-difference images, 160 px gray,
           caption band masked, optional hflip tried). Every frame time is the frame's REAL pts (showinfo, -copyts),
           so seeking cannot skew the result (v1 of the method read frames at a float -ss and could be 1 frame off).
           tau_picture = final_time - source_time of the matched frames.
  audio:   1 kHz log-RMS envelope of the final audio vs the RAW source audio, normalised xcorr with
           parabolic refinement; sample 0's time is the first audio frame's real pts (ashowinfo, -copyts),
           no resampler in the path. tau_audio = final_time - source_time.
  offset = tau_audio - tau_picture.  POSITIVE = AUDIO LATE (lips move before the sound).

Gate: FAIL if any locked segment is > --late-max ms late (default 40) or > --early-max ms early (default 20),
or if less than --min-locked of the measurable duration locked (cannot verify = not verified).

Segments file (JSON list, or {"segments": [...]}), FINAL timeline -> raw source:
  {"out_s": 39.066, "out_e": 127.699, "src": "/abs/raw.mp4", "src_s": 5.62,
   "audio_src": "/abs/raw.mp4", "audio_src_s": 5.62,          # optional, default = src / src_s
   "src_vf": "crop=...,scale=...", "final_vf": "crop=...",     # optional ffmpeg filters before matching
   "mask": [[x0, y0, x1, y1], ...],                             # optional normalised rects ignored in the picture match
   "mirror": "auto" | true | false, "label": "L01#0"}
  final time T <-> source time src_s + (T - out_s). The map only has to be right to +-search seconds (default 1.5).
--upstream map.json composes a second map when the edit's input was itself an assembly: the segments file then maps
final -> assembly, the upstream map maps assembly time -> raw originals (same format, out_* in assembly time).

Exit: 0 PASS, 2 FAIL, 1 error.  Usage:
  lipsync_gate.py FINAL.mp4 --segments segs.json [--upstream up.json] [--json report.json] [--jobs 3]
"""
import argparse, json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np

FFMPEG = os.environ.get("LF_FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("LF_FFPROBE", "ffprobe")
DEFAULTS = {"late_max_ms": 40.0, "early_max_ms": 20.0, "min_locked_frac": 0.25, "window_s": 5.0, "search_s": 1.5,
            "min_segment_s": 1.2, "long_segment_s": 30.0, "max_windows": 150, "jobs": 3, "caption_band": 0.22,
            "pic_r_min": 0.5, "pic_margin_min": 0.12, "audio_r_min": 0.45, "width": 160}

_PROBE = {}


def probe(path):
    if path not in _PROBE:
        r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "stream=codec_type,r_frame_rate,width,height",
                            "-of", "json", path], capture_output=True, text=True, check=True)
        st = json.loads(r.stdout).get("streams", [])
        v = next((s for s in st if s.get("codec_type") == "video"), None)
        fps = None
        if v and v.get("r_frame_rate", "0/0") != "0/0":
            a, b = v["r_frame_rate"].split("/"); fps = float(a) / float(b)
        _PROBE[path] = {"fps": fps, "has_audio": any(s.get("codec_type") == "audio" for s in st)}
    return _PROBE[path]


_PTS = re.compile(r"pts_time:\s*(-?[\d.]+)")
_SIZE = re.compile(r"\ss:(\d+)x(\d+)")


def read_video(path, t0, dur, vf=None, width=160):
    """Gray frames of [t0, t0+dur] and their REAL presentation times (copyts pts, from showinfo)."""
    chain = ([vf] if vf else []) + [f"scale={width}:-2:flags=area", "format=gray", "showinfo"]
    base = [FFMPEG, "-hide_banner", "-nostats", "-loglevel", "info", "-copyts"]
    tail = ["-ss", f"{max(0.0, t0):.6f}", "-t", f"{dur:.6f}", "-i", path, "-map", "0:v:0", "-an", "-sn",
            "-vf", ",".join(chain), "-fps_mode", "passthrough", "-f", "rawvideo", "-"]
    for hw in (["-hwaccel", "videotoolbox"], []):
        r = subprocess.run(base + ["-threads", "2"] + hw + tail, capture_output=True)
        if r.returncode == 0 and r.stdout:
            break
    else:
        raise RuntimeError(f"video read failed {path} @{t0:.3f}: {r.stderr.decode(errors='replace')[-400:]}")
    err = r.stderr.decode(errors="replace")
    lines = [l for l in err.splitlines() if "Parsed_showinfo" in l and "pts_time:" in l]
    pts = np.array([float(_PTS.search(l).group(1)) for l in lines])
    m = _SIZE.search(lines[0]) if lines else None
    if not m:
        raise RuntimeError(f"no showinfo output for {path}")
    w, h = int(m.group(1)), int(m.group(2))
    n = min(len(pts), len(r.stdout) // (w * h))
    fr = np.frombuffer(r.stdout[:n * w * h], np.uint8).reshape(n, h, w).astype(np.float32)
    return fr, pts[:n]


def read_audio(path, t0, dur):
    """Mono float audio of [t0, t0+dur] at the file's native rate, plus the real pts of sample 0 (no resampler)."""
    cmd = [FFMPEG, "-hide_banner", "-nostats", "-loglevel", "info", "-copyts", "-ss", f"{max(0.0, t0):.6f}",
           "-t", f"{dur:.6f}", "-i", path, "-map", "0:a:0", "-vn", "-af", "ashowinfo,aformat=sample_fmts=flt",
           "-f", "f32le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError(f"audio read failed {path} @{t0:.3f}: {r.stderr.decode(errors='replace')[-400:]}")
    err = r.stderr.decode(errors="replace")
    first = next(l for l in err.splitlines() if "Parsed_ashowinfo" in l and "pts_time:" in l)
    pts0 = float(_PTS.search(first).group(1))
    ch = int(re.search(r"channels:(\d+)", first).group(1)) if "channels:" in first else 1
    sr = int(re.search(r"rate:(\d+)", first).group(1))
    x = np.frombuffer(r.stdout, np.float32)
    x = x[: len(x) // ch * ch].reshape(-1, ch).mean(1).astype(np.float64)
    return x, sr, pts0


def env1k(x, sr):
    """log RMS envelope, one value per ms (block edges at k*sr/1000, any sample rate), 4 ms smoothing."""
    n = int(len(x) * 1000 // sr)
    edges = np.floor(np.arange(n + 1) * sr / 1000.0).astype(int)
    c = np.concatenate([[0.0], np.cumsum(x * x)])
    e = np.sqrt((c[edges[1:]] - c[edges[:-1]]) / np.maximum(np.diff(edges), 1) + 1e-12)
    e = np.convolve(e, np.ones(4) / 4, "same")
    return np.log(e + 1e-4)


def ncc_scan(f, s):
    n = len(f)
    f = (f - f.mean()) / (f.std() + 1e-12)
    N = 1 << (len(s) + n).bit_length()
    num = np.fft.irfft(np.fft.rfft(s, N) * np.conj(np.fft.rfft(f, N)), N)[:len(s) - n + 1]
    c1 = np.concatenate([[0], np.cumsum(s)]); c2 = np.concatenate([[0], np.cumsum(s * s)])
    mu = (c1[n:] - c1[:-n]) / n
    sd = np.sqrt(np.maximum((c2[n:] - c2[:-n]) / n - mu ** 2, 1e-12))
    return num / (n * sd)


def _mask(h, w, band, rects):
    m = np.ones((h, w), bool)
    if band:
        m[int(h * (1 - band)):] = False
    for x0, y0, x1, y1 in rects or []:
        m[int(y0 * h):int(np.ceil(y1 * h)), int(x0 * w):int(np.ceil(x1 * w))] = False
    return m


def match_picture(F, fp, S, sp, mask, mirror):
    """Best alignment of final frames (pts fp) onto source frames (pts sp). Returns tau (s), r, r_2nd, flipped."""
    if len(F) < 4 or len(S) < len(F):
        return None
    dF = np.diff(F, axis=0)[:, mask]
    dF = dF - dF.mean()
    nF = np.sqrt((dF * dF).sum()) + 1e-9
    rel = fp - fp[0]
    sdt = float(np.median(np.diff(sp))) if len(sp) > 1 else 1 / 30
    best = None
    for flip in ([False, True] if mirror == "auto" else [bool(mirror)]):
        SS = S[:, :, ::-1] if flip else S
        scores, taus = [], []
        for j in range(len(sp)):
            want = sp[j] + rel
            if want[-1] > sp[-1] + sdt / 2:
                break
            idx = np.clip(np.searchsorted(sp, want - sdt / 2), 0, len(sp) - 1)
            dS = (SS[idx[1:]] - SS[idx[:-1]])[:, mask]
            dS = dS - dS.mean()
            scores.append(float((dF * dS).sum() / (nF * (np.sqrt((dS * dS).sum()) + 1e-9))))
            taus.append(fp[0] - sp[j])
        if not scores:
            continue
        scores = np.array(scores); k = int(np.argmax(scores))
        far = np.abs(np.array(taus) - taus[k]) > 1.5 * sdt
        second = float(scores[far].max()) if far.any() else 0.0
        if best is None or scores[k] > best[1]:
            # tau from the matched frames' real pts (exact when the final frame is a copy of a source frame)
            want = sp[k] + rel
            idx = np.clip(np.searchsorted(sp, want - sdt / 2), 0, len(sp) - 1)
            best = (float(np.median(fp - sp[idx])), float(scores[k]), second, flip)
    return best


def measure_window(final, T0, dur, seg, P):
    s0 = seg["src_s"] + (T0 - seg["out_s"])
    a0 = seg.get("audio_src_s", seg["src_s"]) + (T0 - seg["out_s"])
    srch = P["search_s"]
    F, fp = read_video(final, T0, dur, seg.get("final_vf"), P["width"])
    S, sp = read_video(seg["src"], s0 - srch, dur + 2 * srch, seg.get("src_vf"), P["width"])
    out = {"t": round(T0, 3), "dur": round(dur, 2)}
    if F.shape[1:] != S.shape[1:]:
        out["error"] = f"picture geometry differs {F.shape[1:]} vs {S.shape[1:]} (set src_vf/final_vf)"
        return out
    pm = match_picture(F, fp, S, sp, _mask(F.shape[1], F.shape[2], P["caption_band"], seg.get("mask")),
                       seg.get("mirror", "auto"))
    fa, fsr, fa0 = read_audio(final, T0, dur)
    sa, ssr, sa0 = read_audio(seg.get("audio_src", seg["src"]), a0 - srch, dur + 2 * srch)
    fe, se = env1k(fa, fsr), env1k(sa, ssr)
    if pm is None or len(fe) < 500 or len(se) <= len(fe):
        out["error"] = "window too short"
        return out
    cc = ncc_scan(fe, se); k = int(np.argmax(cc)); frac = 0.0
    if 0 < k < len(cc) - 1:
        den = cc[k - 1] - 2 * cc[k] + cc[k + 1]
        if den < 0:
            frac = 0.5 * (cc[k - 1] - cc[k + 1]) / den
    tau_a = fa0 - (sa0 + (k + frac) / 1000.0)
    tau_v, r, r2, flip = pm
    out.update(tau_picture_ms=round(tau_v * 1000, 1), tau_audio_ms=round(tau_a * 1000, 1),
               offset_ms=round((tau_a - tau_v) * 1000, 1), pic_r=round(r, 3), pic_r_2nd=round(r2, 3),
               audio_r=round(float(cc[k]), 3), flipped=flip)
    out["locked"] = bool(r >= P["pic_r_min"] and r - r2 >= P["pic_margin_min"] and cc[k] >= P["audio_r_min"])
    return out


def compose(outer, inner):
    """final -> assembly (outer) composed with assembly -> raw (inner)."""
    res = []
    for o in outer:
        a0, a1 = o["src_s"], o["src_s"] + (o["out_e"] - o["out_s"])
        for i in inner:
            lo, hi = max(a0, i["out_s"]), min(a1, i["out_e"])
            if hi - lo <= 1e-6:
                continue
            d = dict(i)
            d.update(out_s=o["out_s"] + (lo - a0), out_e=o["out_s"] + (hi - a0), src_s=i["src_s"] + (lo - i["out_s"]),
                     audio_src_s=i.get("audio_src_s", i["src_s"]) + (lo - i["out_s"]),
                     label=f"{o.get('label', '')}>{i.get('label', '')}".strip(">"))
            if o.get("final_vf"):
                d["final_vf"] = o["final_vf"]
            res.append(d)
    return res


def plan_windows(segs, P):
    W = []
    for si, g in enumerate(segs):
        L = g["out_e"] - g["out_s"]
        if L < P["min_segment_s"]:
            continue
        dur = min(P["window_s"], L - 0.4)
        fr = (0.15, 0.5, 0.85) if L > P["long_segment_s"] else (0.5,)
        for f in fr:
            W.append((si, g["out_s"] + 0.2 + (L - 0.4 - dur) * f, dur))
    if len(W) > P["max_windows"]:
        # keep one window per segment first (evenly sampled if even that is too many), then the extra windows
        first = {}
        for w in W:
            first.setdefault(w[0], w)
        base = list(first.values())
        if len(base) > P["max_windows"]:
            base = [base[int(i)] for i in np.linspace(0, len(base) - 1, P["max_windows"])]
        W = base
    return W


def run_gate(final, segs, params=None, log=print):
    P = dict(DEFAULTS); P.update({k: v for k, v in (params or {}).items() if v is not None})
    segs = [dict(s) for s in segs]
    for s in segs:
        for k in ("src", "audio_src"):
            if s.get(k):
                s[k] = os.path.abspath(os.path.expanduser(s[k]))
    W = plan_windows(segs, P)
    log(f"  lipsync: {len(W)} windows over {len(segs)} segments (final vs raw sources)")

    def job(w):
        si, T0, dur = w
        try:
            return si, measure_window(final, T0, dur, segs[si], P)
        except Exception as e:  # a read failure is reported, never silently passed
            return si, {"t": round(T0, 3), "error": str(e)[:300]}

    with ThreadPoolExecutor(max_workers=max(1, int(P["jobs"]))) as ex:
        results = list(ex.map(job, W))
    per = {}
    for si, r in results:
        per.setdefault(si, []).append(r)
    rows, bad, locked_s, meas_s = [], [], 0.0, 0.0
    for si, g in enumerate(segs):
        L = g["out_e"] - g["out_s"]
        ws = per.get(si)
        row = {"seg": si, "label": g.get("label", str(si)), "out_s": round(g["out_s"], 3), "out_e": round(g["out_e"], 3),
               "src": os.path.basename(g["src"])}
        if not ws:
            row["status"] = "short" if L < P["min_segment_s"] else "sampled-out"
            rows.append(row); continue
        meas_s += L
        ok = [w["offset_ms"] for w in ws if w.get("locked")]
        row["windows"] = ws
        if not ok:
            row["status"] = "unlocked"
        else:
            locked_s += L
            off = float(np.median(ok))
            row.update(offset_ms=round(off, 1), spread_ms=round(max(ok) - min(ok), 1))
            if off > P["late_max_ms"]:
                row["status"] = "FAIL-late"
            elif off < -P["early_max_ms"]:
                row["status"] = "FAIL-early"
            else:
                row["status"] = "ok"
            if row["status"] != "ok":
                bad.append(row)
        rows.append(row)
    frac = locked_s / meas_s if meas_s else 0.0
    offs = [r["offset_ms"] for r in rows if "offset_ms" in r]
    inconclusive = frac < P["min_locked_frac"] or not offs
    passed = not bad and not inconclusive
    why = []
    if bad:
        why.append(f"{len(bad)} segment(s) out of bounds (late > {P['late_max_ms']:g} ms or early > {P['early_max_ms']:g} ms): "
                   + ", ".join(f"{r['label']} {r['offset_ms']:+.1f}" for r in bad[:8]))
    if inconclusive:
        why.append(f"only {frac * 100:.0f}% of measured duration locked (need {P['min_locked_frac'] * 100:.0f}%): not verified")
    detail = (f"{len(offs)}/{len(rows)} segments locked ({frac * 100:.0f}% of duration); audio vs picture "
              + (f"min {min(offs):+.1f} / median {np.median(offs):+.1f} / max {max(offs):+.1f} ms (+ = audio late)"
                 if offs else "not measurable")
              + f"; bounds +{P['late_max_ms']:g}/-{P['early_max_ms']:g} ms" + ("; " + "; ".join(why) if why else ""))
    return {"name": "lipsync", "pass": passed, "detail": detail, "segments": rows, "locked_frac": round(frac, 3),
            "max_late_ms": max(offs) if offs else None, "max_early_ms": min(offs) if offs else None,
            "params": {k: P[k] for k in ("late_max_ms", "early_max_ms", "min_locked_frac", "window_s", "search_s")}}


def load_segments(path):
    d = json.load(open(os.path.expanduser(path)))
    return d["segments"] if isinstance(d, dict) else d


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("final")
    ap.add_argument("--segments", required=True, help="final -> raw (or final -> assembly with --upstream)")
    ap.add_argument("--upstream", help="assembly -> raw originals map, composed with --segments")
    ap.add_argument("--json", help="write the full report here")
    for k, v in DEFAULTS.items():
        ap.add_argument("--" + k.replace("_ms", "").replace("_", "-"), dest=k, type=type(v), default=None)
    a = ap.parse_args(argv)
    segs = load_segments(a.segments)
    if a.upstream:
        segs = compose(segs, load_segments(a.upstream))
    g = run_gate(os.path.expanduser(a.final), segs, {k: getattr(a, k) for k in DEFAULTS})
    print(f"\n{'segment':28s} {'final':>17s}  {'offset ms':>9s}  {'spread':>6s}  {'pic r':>5s}  status")
    for r in g["segments"]:
        ws = r.get("windows") or [{}]
        pr = max((w.get("pic_r", 0) for w in ws), default=0)
        print(f"{r['label'][:28]:28s} {r['out_s']:8.2f}-{r['out_e']:8.2f}  "
              f"{(format(r['offset_ms'], '+9.1f') if 'offset_ms' in r else '        -')}  "
              f"{(format(r['spread_ms'], '6.1f') if 'spread_ms' in r else '     -')}  {pr:5.2f}  {r['status']}")
    print(f"\nlipsync gate: {'PASS' if g['pass'] else 'FAIL'}: {g['detail']}")
    if a.json:
        json.dump(g, open(a.json, "w"), indent=1)
    return 0 if g["pass"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("lipsync gate ERROR:", e, file=sys.stderr)
        sys.exit(1)
