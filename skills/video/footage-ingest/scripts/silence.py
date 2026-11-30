"""Shared helpers: decode audio to 16 kHz mono and a 20 ms dB envelope. Run as a script to print the envelope:
    silence.py clip.mp4 12.0:14.5 [30:31]     dB per 20 ms in each range (find the exact gap before a retake)
"""
import subprocess, sys
import numpy as np

HOP = 0.02


def load(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768


def env(x, hop=HOP):
    n = int(16000 * hop); m = len(x) // n
    r = np.sqrt((x[:m * n].reshape(m, n) ** 2).mean(1) + 1e-12)
    return 20 * np.log10(r)


def silent_runs(e, thr_db, hop=HOP):
    """[(start_s, end_s)] of every run below thr_db."""
    runs, k = [], 0
    while k < len(e):
        if e[k] < thr_db:
            j = k
            while j < len(e) and e[j] < thr_db:
                j += 1
            runs.append((k * hop, j * hop)); k = j
        else:
            k += 1
    return runs


if __name__ == "__main__":
    e = env(load(sys.argv[1]))
    for spec in sys.argv[2:]:
        a, b = map(float, spec.split(":"))
        print(f"--- {a}-{b}")
        for i in range(int(a / HOP), int(b / HOP), 5):
            print(f"{i * HOP:6.2f} " + " ".join(f"{v:4.0f}" for v in e[i:i + 5]))
