#!/usr/bin/env python3
"""Hands-free product photos -> three 3.5 s vertical product shots.

Step A: assets/shot{1,2,3}.png  (each kept if it already exists)
Step B: public/shot{1,2,3}.mp4  (1080x1920, exactly 3.5 s each)

Every remote step has a fallback, and the run summary says which one was used.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
TOKEN = os.environ.get("HF_TOKEN") or None

WIDTH, HEIGHT, SECONDS = 768, 1344, 3.5
GEN_TIMEOUT = int(os.environ.get("HF_TIMEOUT", "300"))
SEED = 7

# Repeated word for word in every prompt. Text-to-image cannot guarantee the identical
# object across three pictures, so the description is kept as specific as possible.
WATCH = (
    "one premium AI smartwatch with a rounded-square matte-black titanium case, brushed "
    "titanium bezel, a single knurled digital crown on the right side, curved sapphire glass "
    "over a full digital OLED screen showing thin glowing sapphire-blue concentric rings and "
    "white digits, no analog hands, plain dark black silicone strap"
)
STYLE = (
    "photorealistic commercial studio product photography, deep black background, cool blue "
    "and soft white rim lighting, sharp focus, vertical composition, no text, no logos, no people"
)
KEEP = "the watch stays rigid and unchanged, premium studio commercial"
SHOTS = [
    {
        "name": "shot1",
        "photo": f"Dramatic wide hero shot of {WATCH}, standing on a dark reflective stone "
                 f"pedestal, seen from the front with generous space around it, {STYLE}",
        "motion": f"slow cinematic camera push-in, rim light glides across the case, {KEEP}",
    },
    {
        "name": "shot2",
        "photo": f"Extreme macro close-up of the glowing sapphire glass dial and brushed titanium "
                 f"bezel of {WATCH}, the screen fills most of the frame, shallow depth of field, {STYLE}",
        "motion": f"very slow macro camera drift, a soft reflection moves over the glass, {KEEP}",
    },
    {
        "name": "shot3",
        "photo": f"Sleek three-quarter side-profile shot of {WATCH}, highlighting the machined crown, "
                 f"the thin case and the dark strap, {STYLE}",
        "motion": f"slow gentle camera orbit of a few degrees, light runs along the thin side, {KEEP}",
    },
]
NEGATIVE_PROMPT = (
    "warping, morphing, deformed, analog hands, extra objects, text, watermark, flicker, "
    "blurry, hands, lens flare, light streaks"
)


def photo_path(shot: dict) -> Path:
    return ROOT / "assets" / f"{shot['name']}.png"


def clip_path(shot: dict) -> Path:
    return ROOT / "public" / f"{shot['name']}.mp4"


# The first Space is the Wan 2.2 A14B one that works. Only add Spaces you trust:
# your HF token is sent to the Space being called.
VIDEO_SPACES = [
    "zerogpu-aoti/wan2-2-fp8da-aoti-faster",
    "Lightricks/ltx-video-distilled",
]


def log(message: str) -> None:
    print(message, flush=True)


def report(step: str, source: str, is_fallback: bool) -> None:
    line = f"{step}: {source}"
    log(("::warning::" if is_fallback else "") + line)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(f"- {line}{' (fallback)' if is_fallback else ''}\n")


# ---------------------------------------------------------------- Step A: photos

def save_photo(image: Image.Image, path: Path) -> None:
    image = image.convert("RGB")
    if min(image.size) < 512:
        raise ValueError(f"image too small: {image.size}")
    if not image.getbbox():
        raise ValueError("image is completely black")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG")


def photo_from_space(shot: dict) -> None:
    from gradio_client import Client

    client = Client("black-forest-labs/FLUX.1-schnell", token=TOKEN, verbose=False)
    job = client.submit(
        prompt=shot["photo"], seed=SEED, randomize_seed=False,
        width=WIDTH, height=HEIGHT, num_inference_steps=4, api_name="/infer",
    )
    try:
        result = job.result(timeout=GEN_TIMEOUT)
    except BaseException:
        job.cancel()
        raise
    item = result[0] if isinstance(result, (list, tuple)) else result
    if isinstance(item, dict):
        item = item.get("path") or item.get("url")
    with Image.open(item) as image:
        save_photo(image, photo_path(shot))


def photo_from_inference_api(shot: dict) -> None:
    from huggingface_hub import InferenceClient

    if not TOKEN:
        raise RuntimeError("HF_TOKEN is not set")
    client = InferenceClient(token=TOKEN, timeout=180)
    save_photo(client.text_to_image(
        shot["photo"], model="black-forest-labs/FLUX.1-schnell",
        width=WIDTH, height=HEIGHT, num_inference_steps=4, seed=SEED,
    ), photo_path(shot))


def pillow_render() -> Image.Image:
    """Offline studio-style render, drawn at 2x and downsampled for clean edges."""
    s = 2
    w, h = WIDTH * s, HEIGHT * s
    cx = w // 2

    def box(x0, y0, x1, y1):
        return [int(x0 * s), int(y0 * s), int(x1 * s), int(y1 * s)]

    def glow(img, bbox, color, blur):
        layer = Image.new("RGB", (w, h), (0, 0, 0))
        ImageDraw.Draw(layer).ellipse(box(*bbox), fill=color)
        return ImageChops.screen(img, layer.filter(ImageFilter.GaussianBlur(blur * s)))

    def gradient(top, bottom):
        ramp = Image.new("RGB", (1, 256))
        for i in range(256):
            ramp.putpixel((0, i), tuple(int(a + (b - a) * i / 255) for a, b in zip(top, bottom)))
        return ramp.resize((w, h))

    def paint(img, bbox, radius, top, bottom):
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle(box(*bbox), radius=radius * s, fill=255)
        y0, y1 = int(bbox[1] * s), int(bbox[3] * s)
        fill = Image.new("RGB", (w, h), top)
        fill.paste(gradient(top, bottom).resize((w, y1 - y0)), (0, y0))
        img.paste(fill, (0, 0), mask)

    img = gradient((3, 5, 10), (10, 13, 22))
    img = glow(img, (80, 180, 690, 900), (18, 40, 92), 110)

    # pedestal
    paint(img, (114, 1010, 654, 1400), 40, (22, 25, 33), (2, 3, 6))
    d = ImageDraw.Draw(img)
    d.ellipse(box(114, 940, 654, 1080), fill=(20, 23, 31), outline=(96, 120, 170), width=2 * s)
    img = glow(img, (230, 985, 538, 1040), (20, 55, 130), 22)

    # strap
    paint(img, (284, 190, 484, 500), 70, (12, 13, 17), (34, 36, 43))
    paint(img, (284, 780, 484, 1010), 60, (34, 36, 43), (8, 9, 12))

    # case, rim lights, crown
    paint(img, (196, 420, 572, 862), 112, (120, 126, 138), (30, 32, 39))
    paint(img, (205, 429, 563, 853), 104, (40, 43, 51), (14, 15, 20))
    paint(img, (568, 560, 600, 660), 14, (150, 156, 168), (40, 42, 50))
    d = ImageDraw.Draw(img)
    d.arc(box(196, 420, 420, 644), 180, 270, fill=(120, 180, 255), width=5 * s)
    d.line(box(198, 532, 198, 750), fill=(120, 180, 255), width=4 * s)
    d.line(box(570, 680, 570, 750), fill=(235, 240, 255), width=3 * s)

    # sapphire display
    paint(img, (226, 450, 542, 832), 86, (6, 16, 40), (1, 3, 10))
    img = glow(img, (270, 530, 498, 758), (14, 52, 140), 34)
    d = ImageDraw.Draw(img)
    d.arc(box(264, 521, 504, 761), 135, 405, fill=(22, 45, 92), width=13 * s)
    d.arc(box(264, 521, 504, 761), 135, 338, fill=(80, 150, 255), width=13 * s)
    d.arc(box(288, 545, 480, 737), 135, 290, fill=(150, 225, 255), width=7 * s)
    font = ImageFont.load_default(size=66 * s)
    d.text((cx, 638 * s), "10:09", font=font, fill=(244, 248, 255), anchor="mm")
    small = ImageFont.load_default(size=22 * s)
    d.text((cx, 692 * s), "AI ready", font=small, fill=(150, 200, 255), anchor="mm")

    # glass reflection
    shine = Image.new("RGB", (w, h), (0, 0, 0))
    ImageDraw.Draw(shine).polygon(
        [(250 * s, 470 * s), (390 * s, 455 * s), (240 * s, 690 * s)], fill=(26, 30, 40))
    img = ImageChops.screen(img, shine.filter(ImageFilter.GaussianBlur(5 * s)))
    img = glow(img, (60, 500, 150, 820), (16, 45, 110), 45)
    img = glow(img, (630, 420, 700, 760), (40, 45, 60), 45)

    return img.resize((WIDTH, HEIGHT), Image.LANCZOS)


def photo_from_pillow(shot: dict) -> None:
    """Three framings of the drawn watch: full, dial close-up, crown side."""
    crops = {"shot1": (0, 0, 768, 1344), "shot2": (224, 431, 544, 991), "shot3": (330, 365, 730, 1065)}
    image = pillow_render().crop(crops[shot["name"]]).resize((WIDTH, HEIGHT), Image.LANCZOS)
    save_photo(image, photo_path(shot))


def ensure_photo(shot: dict) -> None:
    step = f"{shot['name']} photo"
    if photo_path(shot).exists():
        report(step, "existing file", False)
        return
    attempts = [
        ("FLUX.1-schnell Space", photo_from_space, False),
        ("FLUX.1-schnell Inference API", photo_from_inference_api, False),
        ("Pillow drawn render", photo_from_pillow, True),
    ]
    for name, function, is_fallback in attempts:
        try:
            log(f"Generating {step} with {name}...")
            function(shot)
            report(step, name, is_fallback)
            return
        except Exception as error:  # any remote failure moves on to the next option
            log(f"  {name} failed: {type(error).__name__}: {str(error)[:300]}")
    raise RuntimeError(f"could not create {step}")


# ---------------------------------------------------------------- Step B: video

def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def duration_of(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    return float(out)


ENCODE = ["-an", "-c:v", "libx264", "-preset", "medium", "-crf", "17",
          "-pix_fmt", "yuv420p", "-movflags", "+faststart"]


def normalize(source: Path, target: Path) -> None:
    """Cover-crop to 1080x1920, 30 fps, exactly 3.5 s (holds the last frame if short)."""
    if duration_of(source) < 1.0:
        raise ValueError("generated video is shorter than 1 second")
    ffmpeg("-i", str(source), "-vf",
           "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
           f"crop=1080:1920,setsar=1,fps=30,tpad=stop_mode=clone:stop_duration={SECONDS}",
           "-t", str(SECONDS), *ENCODE, str(target))


def build_arguments(parameters: list[dict], shot: dict) -> dict:
    """Match whatever inputs the Space currently exposes, by name."""
    from gradio_client import handle_file

    arguments: dict = {}
    image_used = False
    for p in parameters:
        name = p.get("parameter_name") or ""
        low = name.lower()
        has_default = p.get("parameter_has_default", False)
        if not image_used and p.get("component") == "Image" and "last" not in low:
            arguments[name] = handle_file(str(photo_path(shot)))
            image_used = True
        elif "negative" in low:
            arguments[name] = NEGATIVE_PROMPT
        elif "prompt" in low:
            arguments[name] = shot["motion"]
        elif "duration" in low:
            arguments[name] = SECONDS
        elif low == "height_ui":
            arguments[name] = 1024
        elif low == "width_ui":
            arguments[name] = 576
        elif low == "mode":
            arguments[name] = "image-to-video"
        elif low in ("randomize_seed", "randomize"):
            arguments[name] = False
        elif low in ("seed", "seed_ui"):
            arguments[name] = 42
        elif not has_default:
            arguments[name] = None
    if not image_used:
        raise RuntimeError("endpoint has no image input")
    return arguments


def find_video(value) -> Path | None:
    if isinstance(value, str) and value.lower().endswith((".mp4", ".webm", ".mov")):
        return Path(value) if Path(value).exists() else None
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, (list, tuple)):
        for item in value:
            found = find_video(item)
            if found:
                return found
    return None


def video_from_space(space: str, shot: dict) -> None:
    from gradio_client import Client

    with tempfile.TemporaryDirectory() as downloads:
        client = Client(space, token=TOKEN, verbose=False, download_files=downloads)
        endpoints = client.view_api(return_format="dict", print_info=False)["named_endpoints"]
        preferred = ["/generate_video", "/image_to_video"]
        api_name = next((n for n in preferred if n in endpoints), None)
        if not api_name:
            raise RuntimeError(f"no known video endpoint, found {list(endpoints)}")
        job = client.submit(api_name=api_name, **build_arguments(endpoints[api_name]["parameters"], shot))
        try:
            result = job.result(timeout=GEN_TIMEOUT)
        except BaseException:
            job.cancel()
            raise
        video = find_video(result)
        if not video:
            raise RuntimeError(f"no video in result: {str(result)[:200]}")
        normalize(video, clip_path(shot))


def video_from_ffmpeg(shot: dict) -> None:
    """Eased 60 fps camera move on the still. Upscales first so zoompan does not jitter."""
    frames = int(SECONDS * 60)
    t = f"(on/{frames - 1})"
    ease = f"{t}*{t}*(3-2*{t})"
    centre_x, centre_y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    zoom, x = {
        "shot1": (f"1+0.12*{ease}", centre_x),                      # push in
        "shot2": (f"1.14-0.12*{ease}", centre_x),                   # pull back
        "shot3": ("1.10", f"(iw-iw/zoom)*(0.2+0.6*{ease})"),        # slide across
    }[shot["name"]]
    ffmpeg("-i", str(photo_path(shot)), "-vf",
           "scale=2160:3840:force_original_aspect_ratio=increase:flags=lanczos,crop=2160:3840,"
           f"zoompan=z='{zoom}':x='{x}':y='{centre_y}':d={frames}:s=1080x1920:fps=60,setsar=1",
           "-frames:v", str(frames), *ENCODE, str(clip_path(shot)))


def make_clip(shot: dict, dead: set[str]) -> None:
    """`dead` carries Spaces that already failed for good, so later shots skip them."""
    clip_path(shot).parent.mkdir(parents=True, exist_ok=True)
    step = f"{shot['name']} video"
    for space in VIDEO_SPACES:
        if space in dead:
            continue
        for attempt in (1, 2):
            try:
                log(f"Animating {shot['name']} with {space} (attempt {attempt})...")
                video_from_space(space, shot)
                report(step, space, False)
                return
            except Exception as error:
                message = f"{type(error).__name__}: {str(error)[:300]}"
                log(f"  failed: {message}")
                low = message.lower()
                if "quota" in low or "runs limit" in low:
                    dead.update(VIDEO_SPACES)  # the quota is per account, not per Space
                    break
                # A retry only helps with dropped sessions.
                if attempt == 2 or any(k in low for k in ("not found", "repository", "404", "timeout")):
                    dead.add(space)
                    break
                time.sleep(5)
    video_from_ffmpeg(shot)
    report(step, "ffmpeg camera move (no AI motion)", True)


def main() -> None:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        sys.exit("ffmpeg and ffprobe are required")
    if not TOKEN:
        log("::warning::HF_TOKEN is not set, using anonymous Hugging Face quota")
    for shot in SHOTS:
        ensure_photo(shot)
    dead: set[str] = set()
    for shot in SHOTS:
        make_clip(shot, dead)
        log(f"Done: {clip_path(shot)} ({duration_of(clip_path(shot)):.2f}s)")


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    os._exit(0)  # do not wait on a stuck gradio_client worker thread
