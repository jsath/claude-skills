#!/usr/bin/env python3
"""extcam_sync.py: sync a camera file recorded ON the camera (DJI Osmo Pocket, GoPro, mirrorless: 4K onboard,
its own scratch audio) to your main recording, over the whole take, with clock-drift correction.

Typical setup: a screen recorder captures the screen, your mic and a low-res webcam; the camera records 4K on its own
card at the same time. The camera file is the better picture, but it starts at a different moment and its clock runs
a little fast or slow (tens of ms over 20 minutes, enough to break lip sync at the end of a long take).

  1. sync: GCC-PHAT of the camera audio against the reference audio. One coarse window searched wide (+-4 min: the
     camera is usually started seconds to minutes before the recorder), then N windows spread over the whole take,
     each searched +-1.5 s around the coarse offset. A straight line through the window offsets gives
         cam_t = a + (1 + b) * ref_t        (a = offset, b = clock drift, usually a few ppm)
     The worst window is dropped once if it is far off (a repeated phrase can fool one window).
  2. conform: one decode of the camera file into an intermediate in REFERENCE time: offset removed, drift removed
     (video PTS scaled, audio asetrate) when it adds up to >= 8 ms, constant frame rate, padded or trimmed to the
     reference length, long side scaled to --long-side (2560 = sharp 1080p output with room to crop and push in).
     Every later stage sees a normal camera track with offset 0 and no drift.
  3. verify: the intermediate's audio is synced again at the same windows; every window must sit within
     --max-residual-ms (20). Exit 2 if not.
If the coarse sync is not confident (z < 4) the camera file is probably from another take: exit 2, nothing written.

usage:
  extcam_sync.py REF.mov CAMERA.MP4 --out camera_synced.mov [--fps 30] [--long-side 2560] [--encoder x264]
  extcam_sync.py REF.mov CAMERA.MP4 --sync-only --json sync.json      # just measure offset + drift
REF = whatever holds the master timeline and voice: the screen recording export, or the mic WAV.
Then use camera_synced.mov as the camera track (longform-edit: drop it in the inbox folder as the video and pass
the mic or screen audio with --mic; or use it in your own scene compositor at offset 0).
Needs ffmpeg/ffprobe and numpy. Exit 0 = synced and verified, 2 = not confident / verify failed, 1 = error.
"""
import argparse, json, os, subprocess, sys, tempfile, wave
import numpy as np

FFMPEG = os.environ.get("LF_FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("LF_FFPROBE", "ffprobe")
SR = 8000
DEF = {"coarse_window_s": 60.0, "coarse_search_s": 240.0, "sync_windows": 8, "sync_window_s": 30.0,
       "fine_search_s": 1.5, "resample_min_ms": 8.0, "max_residual_ms": 20.0, "min_confidence": 4.0}


def run(cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"command failed: {' '.join(map(str, cmd))[:300]}\n{(r.stderr or '')[-1500:]}")
    return r


def probe(path):
    d = json.loads(run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path]).stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    info = {"duration": float(d["format"].get("duration") or 0), "video": None}
    if v:
        n, k = (v.get("avg_frame_rate") or "0/1").split("/")
        info["video"] = {"width": v.get("width"), "height": v.get("height"), "codec": v.get("codec_name"),
                         "fps": float(n) / float(k) if float(k) else 0.0}
    return info


def audio8k(src, dst):
    run([FFMPEG, "-v", "error", "-y", "-i", src, "-vn", "-map", "0:a:0", "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", dst])
    with wave.open(dst, "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float64) / 32768.0


def gcc(ref, trk, max_lag):
    """Lag (samples, sub-sample) of trk relative to ref, and a peak z-score."""
    n = len(ref) + len(trk)
    nfft = 1 << (n - 1).bit_length()
    X = np.fft.rfft(trk, nfft) * np.conj(np.fft.rfft(ref, nfft))
    X /= np.abs(X) + 1e-9
    cc = np.fft.irfft(X, nfft)
    max_lag = min(max_lag, nfft // 2 - 1)   # short takes: a wide search must not wrap the circular correlation
    cc = np.concatenate([cc[-max_lag:], cc[:max_lag + 1]])
    k = int(np.argmax(cc))
    z = (cc[k] - cc.mean()) / (cc.std() + 1e-12)
    frac = 0.0
    if 0 < k < len(cc) - 1:
        y0, y1, y2 = cc[k - 1], cc[k], cc[k + 1]
        den = y0 - 2 * y1 + y2
        frac = 0.5 * (y0 - y2) / den if abs(den) > 1e-12 else 0.0
    return (k - max_lag) + frac, float(z)


def loudest(a, t0, t1, W):
    seg = a[int(t0 * SR): int(t1 * SR)]
    if len(seg) <= W * SR:
        return t0
    e = np.sqrt(np.convolve(seg[::80] ** 2, np.ones(max(1, int(W * SR / 80))), "valid"))
    return t0 + float(np.argmax(e)) * 80 / SR


def window(ref, trk, a, W, guess, search):
    r = ref[int(a * SR): int((a + W) * SR)]
    if len(r) < W * SR * 0.9:
        return None
    b0 = max(0, int((a + guess - search) * SR))
    b1 = min(len(trk), int((a + guess + W + search) * SR))
    if b1 - b0 < len(r) * 0.9:
        return None
    lag, z = gcc(r, trk[b0:b1], max(1, int((a + guess + search) * SR) - b0 + 1))
    return (b0 + lag) / SR - a, z


def sync(ref, trk, P):
    dur = len(ref) / SR
    Wc = min(P["coarse_window_s"], dur * 0.5)
    a0 = loudest(ref, 0, dur, Wc)
    S = P["coarse_search_s"]
    r = ref[int(a0 * SR): int((a0 + Wc) * SR)]
    b0 = max(0, int((a0 - S) * SR)); b1 = min(len(trk), int((a0 + Wc + S) * SR))
    if b1 - b0 < len(r) // 2:
        return {"ok": False, "why": "camera audio does not overlap the reference"}
    lag, zc = gcc(r, trk[b0:b1], max(1, int((a0 + S) * SR) - b0 + 1))
    off0 = (b0 + lag) / SR - a0
    res = {"ok": False, "coarse": [round(off0, 4), round(zc, 1)], "duration": round(dur, 3)}
    if zc < P["min_confidence"]:
        res["why"] = f"coarse sync not confident (z={zc:.1f}): the camera file is probably from another take"
        return res
    n = int(P["sync_windows"]); W = min(P["sync_window_s"], dur / max(2, n))
    wins = []
    for k in range(n):
        a = loudest(ref, dur * k / n, dur * (k + 1) / n, W)
        w = window(ref, trk, a, W, off0, P["fine_search_s"])
        if w:
            wins.append([a + W / 2, w[0], w[1]])
    good = [w for w in wins if w[2] >= P["min_confidence"]]
    if len(good) < 2:
        res.update(why=f"only {len(good)} confident sync windows", windows=wins)
        return res
    T = np.array([w[0] for w in good]); O = np.array([w[1] for w in good])
    b, a = np.polyfit(T, O, 1)
    rs = O - (a + b * T)
    if len(good) >= 4 and np.max(np.abs(rs)) > 0.004:
        keep = np.abs(rs) < np.max(np.abs(rs))
        b, a = np.polyfit(T[keep], O[keep], 1)
    for w in wins:
        w.append((w[1] - (a + b * w[0])) * 1000)
    res.update(ok=True, a=float(a), b=float(b), ppm=round(b * 1e6, 2), drift_ms_over_take=round(b * dur * 1000, 1),
               z=round(float(np.median([w[2] for w in good])), 1),
               max_resid_ms=round(max(abs(w[3]) for w in wins if w[2] >= P["min_confidence"]), 2),
               windows=[[round(w[0], 1), round(w[1], 5), round(w[2], 1), round(w[3], 2)] for w in wins])
    return res


def conform(cam, fit, duration, fps, long_side, encoder, out, P):
    b = fit["b"] if abs(fit["b"] * duration * 1000) >= P["resample_min_ms"] else 0.0
    a, s = fit["a"], 1.0 + b
    ss = ["-ss", f"{a:.6f}"] if a > 0 else []
    lead = (-a / s) if a < 0 else 0.0
    pre_v = f"setpts=(PTS+{-a:.6f}/TB)/{s:.9f}" if a < 0 else f"setpts=PTS/{s:.9f}"
    L = int(long_side)
    scale = f"scale='if(gte(iw,ih),min({L},iw),-2)':'if(gte(iw,ih),-2,min({L},ih))':flags=lanczos"
    vf = (f"[0:v]{pre_v},fps=fps={fps}:start_time=0,{scale},format=yuv420p,"
          f"tpad=stop_mode=clone:stop_duration={duration + 2:.3f},trim=duration={duration:.6f},setpts=PTS-STARTPTS[v]")
    af = (f"[0:a]asetrate={48000 * s:.6f},aresample=48000" + (f",adelay={int(round(lead * 1000))}:all=1" if lead else "")
          + f",apad,atrim=duration={duration:.6f}[a]")
    enc = (["-c:v", "h264_videotoolbox", "-b:v", "30M", "-profile:v", "high", "-allow_sw", "1"] if encoder == "videotoolbox"
           else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "14"])
    tmp = out + ".tmp.mov"
    run([FFMPEG, "-v", "error", "-y"] + ss + ["-i", cam, "-filter_complex", vf + ";" + af, "-map", "[v]", "-map", "[a]"]
        + enc + ["-pix_fmt", "yuv420p", "-g", "60", "-c:a", "pcm_s24le", "-ar", "48000", "-r", str(fps),
                 "-video_track_timescale", "90000", tmp])
    os.replace(tmp, out)
    return b


def main():
    ap = argparse.ArgumentParser(description="Sync and conform an external camera file to a reference recording.")
    ap.add_argument("ref"); ap.add_argument("camera")
    ap.add_argument("--out"); ap.add_argument("--json")
    ap.add_argument("--sync-only", action="store_true")
    ap.add_argument("--fps", default="30", help="output frame rate (e.g. 30, 30000/1001, 25)")
    ap.add_argument("--long-side", type=int, default=2560)
    ap.add_argument("--encoder", choices=["x264", "videotoolbox"], default="x264")
    for k, v in DEF.items():
        ap.add_argument("--" + k.replace("_", "-"), type=type(v), default=v)
    A = ap.parse_args()
    P = {k: getattr(A, k) for k in DEF}
    if not A.sync_only and not A.out:
        ap.error("--out is required unless --sync-only")
    with tempfile.TemporaryDirectory() as td:
        ref = audio8k(A.ref, os.path.join(td, "ref.wav"))
        trk = audio8k(A.camera, os.path.join(td, "cam.wav"))
        fit = sync(ref, trk, P)
        report = {"ref": A.ref, "camera": A.camera, "sync": fit}
        if not fit["ok"]:
            print("NOT SYNCED:", fit.get("why"))
            if A.json:
                json.dump(report, open(A.json, "w"), indent=1)
            return 2
        for w in fit["windows"]:
            print(f"  window @ {w[0]:7.1f}s: offset {w[1]:+.4f}s z={w[2]:5.1f} residual {w[3]:+.2f} ms")
        print(f"sync: offset {fit['a']:+.4f}s, drift {fit['ppm']:+.2f} ppm = {fit['drift_ms_over_take']:+.1f} ms over "
              f"{fit['duration']:.0f}s, max residual {fit['max_resid_ms']} ms, median z {fit['z']}")
        s = 1 + fit["b"]
        cov0, cov1 = max(0.0, -fit["a"] / s), (probe(A.camera)["duration"] - fit["a"]) / s
        if cov0 > 0.5 or cov1 < fit["duration"] - 0.5:
            print(f"WARNING: the camera covers reference {cov0:.1f}-{min(fit['duration'], cov1):.1f}s of {fit['duration']:.1f}s; "
                  "outside that the first/last camera frame is held (start the camera before the recorder, stop it after)")
        rc = 0
        if not A.sync_only:
            dur = probe(A.ref)["duration"]
            b_used = conform(A.camera, fit, dur, A.fps, A.long_side, A.encoder, A.out, P)
            con = audio8k(A.out, os.path.join(td, "con.wav"))
            W = min(P["sync_window_s"], fit["duration"] / max(2, int(P["sync_windows"])))
            check = []
            for w in fit["windows"]:
                r = window(ref, con, w[0] - W / 2, W, 0.0, 0.25)
                if r and r[1] >= P["min_confidence"]:
                    check.append([round(w[0], 1), round(r[0] * 1000, 2), round(r[1], 1)])
            worst = max((abs(c[1]) for c in check), default=None)
            report.update(out=A.out, drift_resampled=bool(b_used), verify=check, verify_worst_ms=worst)
            print("verify (conformed vs reference): " + ", ".join(f"{c[0]:.0f}s {c[1]:+.1f}ms" for c in check)
                  + f"; worst {worst} ms")
            if worst is None or worst > P["max_residual_ms"]:
                print(f"FAIL: worst verify window {worst} ms > {P['max_residual_ms']} ms: lip sync may be off in places")
                rc = 2
            else:
                print(f"OK: {A.out}")
        if A.json:
            json.dump(report, open(A.json, "w"), indent=1)
        return rc


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("extcam_sync ERROR:", e, file=sys.stderr)
        sys.exit(1)
