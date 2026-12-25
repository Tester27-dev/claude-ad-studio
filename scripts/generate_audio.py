#!/usr/bin/env python3
"""Download a studio-produced royalty-free track and cut public/bgm.mp3 from it.

No AI and no synthesized audio. If every download fails, the build fails.
"""
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "public" / "bgm.mp3"
START, LENGTH = 15, 10
BROWSER = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36")

# Mixkit Stock Music Free License: https://mixkit.co/license/#musicFree
TRACKS = [
    ("Mixkit #130 Tech House vibes, Alejandro Magaña", "https://assets.mixkit.co/music/130/130.mp3"),
    ("Mixkit #1168 Coffee or Tea, Michael Ramir C.", "https://assets.mixkit.co/music/1168/1168.mp3"),
    ("Mixkit #132 Hazy After Hours, Alejandro Magaña", "https://assets.mixkit.co/music/132/132.mp3"),
    # Different host, listed as CC0, in case the Mixkit CDN refuses the runner.
    ("Horizons, Corporate Music Zone (CC0)",
     "https://raw.githubusercontent.com/Arnav12S/music-files/918e2244af2a5eaa16149ad0966143496aa0ae06/"
     "02%20Chill%20House%20%26%20Lounge/Corporate%20Music%20Zone%20-%20Horizons.mp3"),
]


def log(message):
    print(message, flush=True)


def report(source, is_fallback):
    line = f"Music: {source}"
    log(("::warning::" if is_fallback else "") + line)
    notes = ROOT / "out" / "sources.md"
    notes.parent.mkdir(exist_ok=True)
    for target in (notes, os.environ.get("GITHUB_STEP_SUMMARY")):
        if target:
            with open(target, "a", encoding="utf-8") as handle:
                handle.write(f"- {line}{' (backup)' if is_fallback else ''}\n")


def download(url, target):
    request = urllib.request.Request(url, headers={"User-Agent": BROWSER, "Accept": "audio/*,*/*"})
    with urllib.request.urlopen(request, timeout=90) as response:
        data = response.read()
    if len(data) <= 200_000:
        raise ValueError(f"file too small: {len(data)} bytes")
    target.write_bytes(data)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
         "stream=codec_name:format=duration", "-of", "default=nw=1:nk=1", str(target)],
        check=True, capture_output=True, text=True,
    ).stdout.split()
    if probe[0] != "mp3" or float(probe[1]) < START + LENGTH:
        raise ValueError(f"not a long enough MP3: {probe}")


def cut(source):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", str(START), "-t", str(LENGTH),
         "-i", str(source), "-vn", "-af",
         "loudnorm=I=-14:TP=-1.5:LRA=11,afade=t=in:d=0.5,"
         f"afade=t=out:st={LENGTH - 1}:d=1",
         "-ar", "44100", "-ac", "2", "-b:a", "192k", str(OUT)],
        check=True,
    )


def main():
    OUT.unlink(missing_ok=True)
    for index, (title, url) in enumerate(TRACKS):
        try:
            log(f"Downloading {title}...")
            with tempfile.TemporaryDirectory() as tmp:
                track = Path(tmp) / "track.mp3"
                download(url, track)
                cut(track)
            report(title, index > 0)
            return
        except Exception as error:
            log(f"  failed: {type(error).__name__}: {str(error)[:300]}")
    sys.exit("No music download worked.")


if __name__ == "__main__":
    main()
