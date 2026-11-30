#!/usr/bin/env python3
"""Find YouTube outlier videos for a niche (public data via yt-dlp, no login).

Usage: outliers.py OUTDIR "query one" "query two" ... [--per 15] [--min 3]
Writes OUTDIR/outliers.json and OUTDIR/OUTLIERS.md, downloads thumbnails to OUTDIR/refs/.
Outlier = video views / median views of that channel's 20 most recent long-form uploads.
"""
import json, statistics, subprocess, sys, pathlib, urllib.request

def ytdlp(args):
    r = subprocess.run(["yt-dlp", "--quiet", "--no-warnings", "-J", *args], capture_output=True, text=True, timeout=180)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None

def main():
    a = sys.argv[1:]
    per, mn = 15, 3.0
    if "--per" in a: i = a.index("--per"); per = int(a[i+1]); del a[i:i+2]
    if "--min" in a: i = a.index("--min"); mn = float(a[i+1]); del a[i:i+2]
    out = pathlib.Path(a[0]); queries = a[1:]
    (out / "refs").mkdir(parents=True, exist_ok=True)
    seen, medians, rows = set(), {}, []
    for q in queries:
        res = ytdlp(["--flat-playlist", f"ytsearch{per}:{q}"]) or {}
        for e in res.get("entries") or []:
            vid = e.get("id"); ch = e.get("channel_id") or e.get("uploader_id")
            if not vid or vid in seen or not ch: continue
            seen.add(vid)
            v = ytdlp([f"https://www.youtube.com/watch?v={vid}"])
            if not v or (v.get("duration") or 0) < 90: continue
            if ch not in medians:
                pl = ytdlp(["--flat-playlist", "--playlist-end", "20", f"https://www.youtube.com/channel/{ch}/videos"]) or {}
                views = [x.get("view_count") for x in pl.get("entries") or [] if x.get("view_count")]
                medians[ch] = (statistics.median(views), len(views)) if len(views) >= 5 else (None, len(views))
            med, n = medians[ch]
            if not med: continue
            mult = (v.get("view_count") or 0) / med
            rows.append(dict(id=vid, title=v.get("title"), channel=v.get("channel"), subs=v.get("channel_follower_count"),
                             views=v.get("view_count"), median=med, n=n, multiple=round(mult, 1),
                             uploaded=v.get("upload_date"), url=f"https://www.youtube.com/watch?v={vid}", query=q))
            print(f"{mult:5.1f}x  {v.get('view_count'):>10,}  {v.get('channel')}: {v.get('title')}", flush=True)
            if mult >= mn:
                try: urllib.request.urlretrieve(f"https://i.ytimg.com/vi/{vid}/maxresdefault.jpg", out / "refs" / f"{vid}.jpg")
                except Exception: pass
    rows.sort(key=lambda r: -r["multiple"])
    (out / "outliers.json").write_text(json.dumps(rows, indent=1))
    keep = [r for r in rows if r["multiple"] >= mn]
    md = ["| Multiple | Views | Channel median (n) | Channel (subs) | Title | Uploaded | URL |", "|---|---|---|---|---|---|---|"]
    md += [f"| {r['multiple']}x | {r['views']:,} | {int(r['median']):,} ({r['n']}) | {r['channel']} ({r['subs'] or '?'}) | {r['title']} | {r['uploaded']} | {r['url']} |" for r in keep]
    (out / "OUTLIERS.md").write_text("# Outliers\n\n" + "\n".join(md) + "\n")
    print(f"\n{len(keep)} outliers >= {mn}x of {len(rows)} checked -> {out}/OUTLIERS.md")

if __name__ == "__main__":
    main()
