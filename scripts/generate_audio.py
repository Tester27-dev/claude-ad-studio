#!/usr/bin/env python3
"""Make public/bgm.mp3: a 10 s luxury-tech music bed with fades.

First choice is AI music from a Hugging Face Space. If that fails, a real CC0
track is downloaded. Nothing is synthesized locally: if both fail, the build fails.
"""
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "public" / "bgm.mp3"
TOKEN = os.environ.get("HF_TOKEN") or None
TIMEOUT = int(os.environ.get("HF_TIMEOUT", "300"))
LENGTH = 10
PROMPT = (
    "instrumental, modern minimal electronic, deep sub bass, crisp clean drums, soft warm "
    "synth pads, sleek luxury tech commercial, polished studio mix, steady groove, 120 bpm"
)
MUSIC_SPACES = ["ACE-Step/ACE-Step", "ACE-Step/Ace-Step-v1.5", "facebook/MusicGen"]
ENDPOINTS = ["/__call__", "/generate", "/text2music", "/generate_music", "/predict_batched", "/predict"]

# Listed as CC0 1.0 in the source repo's catalog/tracks.csv. Pinned by commit and checksum.
REPO = "Arnav12S/music-files"
COMMIT = "918e2244af2a5eaa16149ad0966143496aa0ae06"
FOLDER = "02%20Chill%20House%20%26%20Lounge"
TRACKS = [
    # title, file, start second, sha256
    ("Corporate Music Zone - Horizons", "Corporate%20Music%20Zone%20-%20Horizons.mp3", 90,
     "a9952e80c1bb5c11a3948d0317d93e6929762a3069914cc7f295469625505459"),
    ("HoliznaCC0 - Advertisements", "HoliznaCC0%20-%20Advertisements.mp3", 20,
     "a64f13ec7490732c91da837d555916c7f0107889ee8fe2421de4882a8e5530fd"),
]
MIRRORS = [
    f"https://raw.githubusercontent.com/{REPO}/{COMMIT}",
    f"https://cdn.jsdelivr.net/gh/{REPO}@{COMMIT}",
]


def log(message):
    print(message, flush=True)


def report(source, is_fallback):
    line = f"Music: {source}"
    log(("::warning::" if is_fallback else "") + line)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(f"- {line}{' (fallback)' if is_fallback else ''}\n")


def check_audio(path):
    """Reject files that are too short or close to silent."""
    probe = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"],
        check=True, capture_output=True, text=True,
    ).stderr
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", probe).groups()
    seconds = int(h) * 3600 + int(m) * 60 + float(s)
    mean = float(re.search(r"mean_volume: (-?[\d.]+) dB", probe).group(1))
    if seconds < LENGTH or mean < -40:
        raise ValueError(f"unusable audio: {seconds:.1f}s, mean {mean} dB")


def master(source, start):
    """Cut 10 s, level it, fade in and out."""
    OUT.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", str(start), "-t", str(LENGTH),
         "-i", str(source), "-vn", "-af",
         "loudnorm=I=-16:TP=-1.5:LRA=11,afade=t=in:d=0.5,"
         f"afade=t=out:st={LENGTH - 1.5}:d=1.5",
         "-ar", "44100", "-ac", "2", "-b:a", "192k", str(OUT)],
        check=True,
    )


def build_arguments(parameters):
    arguments, has_prompt = {}, False
    for p in parameters:
        name = p.get("parameter_name") or ""
        low = name.lower()
        if "lyric" in low and "scale" not in low and p.get("component") in ("Textbox", "Code"):
            arguments[name] = "[instrumental]"
        elif low in ("prompt", "caption", "captions", "tags", "text", "texts", "description"):
            arguments[name], has_prompt = PROMPT, True
        elif low in ("audio_duration", "duration", "duration_seconds"):
            arguments[name] = 12
        elif low == "instrumental":
            arguments[name] = True
        elif not p.get("parameter_has_default", False):
            arguments[name] = None
    if not has_prompt:
        raise RuntimeError("endpoint has no prompt input")
    return arguments


def find_audio(value):
    if isinstance(value, str):
        is_media = value.lower().endswith((".wav", ".mp3", ".flac", ".ogg", ".m4a", ".mp4"))
        return value if is_media and Path(value).exists() else None
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, (list, tuple)):
        for item in value:
            found = find_audio(item)
            if found:
                return found
    return None


def music_from_space(space):
    from gradio_client import Client

    with tempfile.TemporaryDirectory() as downloads:
        client = Client(space, token=TOKEN, verbose=False, download_files=downloads)
        endpoints = client.view_api(return_format="dict", print_info=False)["named_endpoints"]
        api_name = next((n for n in ENDPOINTS if n in endpoints), None)
        if not api_name:
            raise RuntimeError(f"no known music endpoint, found {list(endpoints)[:10]}")
        job = client.submit(api_name=api_name, **build_arguments(endpoints[api_name]["parameters"]))
        try:
            result = job.result(timeout=TIMEOUT)
        except BaseException:
            job.cancel()
            raise
        audio = find_audio(result)
        if not audio:
            raise RuntimeError(f"no audio in result: {str(result)[:200]}")
        check_audio(audio)
        master(audio, 0)


def music_from_download(url, start, sha256):
    request = urllib.request.Request(url, headers={"User-Agent": "claude-ad-studio"})
    with urllib.request.urlopen(request, timeout=90) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError("checksum mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        track = Path(tmp) / "track.mp3"
        track.write_bytes(data)
        check_audio(track)
        master(track, start)


def main():
    OUT.unlink(missing_ok=True)
    for space in MUSIC_SPACES:
        try:
            log(f"Generating music with {space}...")
            music_from_space(space)
            report(f"AI music from {space}", False)
            return
        except Exception as error:
            log(f"  failed: {type(error).__name__}: {str(error)[:300]}")
    for title, name, start, sha256 in TRACKS:
        for mirror in MIRRORS:
            try:
                log(f"Downloading {title}...")
                music_from_download(f"{mirror}/{FOLDER}/{name}", start, sha256)
                report(f"CC0 track {title}", True)
                return
            except Exception as error:
                log(f"  failed: {type(error).__name__}: {str(error)[:300]}")
    sys.exit("No music source worked; refusing to synthesize a substitute.")


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    os._exit(0)  # do not wait on a stuck gradio_client worker thread
