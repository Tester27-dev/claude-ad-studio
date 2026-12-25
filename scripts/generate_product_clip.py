#!/usr/bin/env python3
"""One hero photo of a round watch -> two new camera angles -> three moving shots.

Step A: assets/shot1.png            front hero photo (Pollinations first, no HF quota)
Step B: assets/shot2.png, shot3.png FLUX.1-Kontext-Dev edits of shot1.png
Step C: public/shot{1,2,3}.mp4      image-to-video, 1080x1920, 3.5 s each

Free ZeroGPU quota rarely covers a whole run, so every successful AI result is
saved in .gen-cache/ and reused. Running again only generates what is missing.
The run summary and release notes record each success and each exact error.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".gen-cache"
TOKEN = os.environ.get("HF_TOKEN") or None

WIDTH, HEIGHT, SECONDS = 768, 1344, 3.5
GEN_TIMEOUT = int(os.environ.get("HF_TIMEOUT", "300"))
SEED = 7
MASTER = ROOT / "assets" / "shot1.png"
KONTEXT = "black-forest-labs/FLUX.1-Kontext-Dev"

MASTER_PROMPT = (
    "Front view hero photo of a circular round-faced matte-black titanium smartwatch with a "
    "round glowing sapphire dial and dark silicone strap on a dark stone pedestal, dramatic "
    "studio rim lighting. The round screen is a digital OLED display showing large glowing "
    "numerals 10:09 inside thin concentric sapphire-blue rings. One machined side crown. "
    "Photorealistic commercial product photography, whole watch centered, deep black "
    "background, sharp focus, no logos, no people."
)
SHOTS = [
    {
        "name": "shot1",
        "edit": None,
        "motion": "Dynamic cinematic orbital camera sweeping 90 degrees around the watch from "
                  "front to side, dramatic studio rim light gliding across the glowing round "
                  "sapphire glass.",
    },
    {
        "name": "shot2",
        "edit": "Change the camera angle to an extreme macro 45-degree close-up of this exact "
                "same round matte-black titanium smartwatch, focusing tightly on the curved "
                "sapphire glass bezel and machined side crown, keeping the exact same watch "
                "design and dark moody studio lighting.",
        "motion": "Smooth FPV macro dolly camera gliding tightly over the brushed titanium "
                  "bezel and glowing watch face, crisp bokeh and metallic reflections.",
    },
    {
        "name": "shot3",
        "edit": "Rotate the camera 80 degrees to a sleek dramatic side-profile view of this "
                "exact same round matte-black titanium smartwatch on the dark stone pedestal, "
                "showcasing the ultra-thin titanium case and dark strap, keeping the exact "
                "same watch design.",
        "motion": "Sleek low-angle crane shot rising upward and orbiting around the side "
                  "profile of the watch, luxury commercial lighting sweep.",
    },
]
NEGATIVE_PROMPT = (
    "warping, morphing, shape change, square case, deformed, extra watches, text overlay, "
    "watermark, flicker, blurry, hands"
)


def still_path(shot: dict) -> Path:
    return ROOT / "assets" / f"{shot['name']}.png"


def source_image(shot: dict) -> Path:
    """The shot's own keyframe if there is one, otherwise the hero photo."""
    return still_path(shot) if still_path(shot).exists() else MASTER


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


def describe(error: BaseException) -> str:
    """The exact error on one line, with the token removed (release notes are public)."""
    title = getattr(error, "title", "")
    text = f"{type(error).__name__}: {title + ': ' if title and title != 'Error' else ''}{error}"
    if TOKEN:
        text = text.replace(TOKEN, "***")
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(text.split())[:600]


def report(step: str, detail: str, warn: bool = False) -> None:
    line = f"{step}: {detail}"
    log(("::warning::" if warn else "") + line)
    notes = ROOT / "out" / "sources.md"  # becomes the release notes
    notes.parent.mkdir(exist_ok=True)
    for target in (notes, os.environ.get("GITHUB_STEP_SUMMARY")):
        if target:
            with open(target, "a", encoding="utf-8") as handle:
                handle.write(f"- {line}\n")


def cache_file(name: str, suffix: str, prompt: str, source: Path | None = None) -> Path:
    """Changing the prompt or the source image gives a new cache entry."""
    digest = hashlib.sha256(prompt.encode())
    if source:
        digest.update(source.read_bytes())
    return CACHE / f"{name}-{digest.hexdigest()[:12]}{suffix}"


def reuse(cached: Path, target: Path, step: str) -> bool:
    if not cached.exists():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(cached, target)
    report(step, "SUCCEEDED in an earlier run, reused from cache")
    return True


def remember(result: Path, cached: Path) -> None:
    CACHE.mkdir(exist_ok=True)
    shutil.copyfile(result, cached)


def check_token() -> None:
    if not TOKEN:
        report("HF_TOKEN", "not set, using anonymous Hugging Face quota", True)
        return
    try:
        from huggingface_hub import whoami

        whoami(token=TOKEN)
        report("HF_TOKEN", "accepted by Hugging Face")
    except Exception as error:
        report("HF_TOKEN", f"check failed: {describe(error)}", True)


# ---------------------------------------------------------------- Step A: hero photo

def save_photo(image: Image.Image, path: Path) -> None:
    image = image.convert("RGB")
    if min(image.size) < 512:
        raise ValueError(f"image too small: {image.size}")
    if not image.getbbox():
        raise ValueError("image is completely black")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG")


def wait_for(job):
    try:
        return job.result(timeout=GEN_TIMEOUT)
    except BaseException:
        job.cancel()
        raise


def save_result_image(result, target: Path) -> None:
    item = result[0] if isinstance(result, (list, tuple)) else result
    if isinstance(item, dict):
        item = item.get("path") or item.get("url")
    with Image.open(item) as image:
        save_photo(image, target)


def master_from_pollinations() -> None:
    """Free FLUX endpoint that does not touch the Hugging Face quota."""
    url = ("https://image.pollinations.ai/prompt/"
           + urllib.parse.quote(MASTER_PROMPT, safe="")
           + "?width=1080&height=1920&model=flux&nologo=true")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 claude-ad-studio"})
    for attempt in (1, 2, 3):
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                data = response.read()
            break
        except (urllib.error.URLError, TimeoutError) as error:
            # Shared runner IPs are often throttled for a short while.
            if attempt == 3:
                raise
            log(f"  Pollinations attempt {attempt} failed ({error}), retrying...")
            time.sleep(30 * attempt)
    with Image.open(io.BytesIO(data)) as image:
        log(f"  Pollinations returned {image.width}x{image.height}")
        save_photo(image, MASTER)


def master_from_space() -> None:
    from gradio_client import Client

    client = Client("black-forest-labs/FLUX.1-schnell", token=TOKEN, verbose=False)
    save_result_image(wait_for(client.submit(
        api_name="/infer", prompt=MASTER_PROMPT, seed=SEED, randomize_seed=False,
        width=WIDTH, height=HEIGHT, num_inference_steps=4,
    )), MASTER)


def master_from_inference_api() -> None:
    from huggingface_hub import InferenceClient

    if not TOKEN:
        raise RuntimeError("HF_TOKEN is not set")
    client = InferenceClient(token=TOKEN, timeout=180)
    save_photo(client.text_to_image(
        MASTER_PROMPT, model="black-forest-labs/FLUX.1-schnell",
        width=WIDTH, height=HEIGHT, num_inference_steps=4, seed=SEED,
    ), MASTER)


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
    img = glow(img, (80, 280, 690, 1000), (18, 40, 92), 110)

    # pedestal
    paint(img, (114, 1010, 654, 1400), 40, (22, 25, 33), (2, 3, 6))
    d = ImageDraw.Draw(img)
    d.ellipse(box(114, 940, 654, 1080), fill=(20, 23, 31), outline=(96, 120, 170), width=2 * s)
    img = glow(img, (230, 985, 538, 1040), (20, 55, 130), 22)

    # strap, round case, crown
    paint(img, (284, 220, 484, 520), 70, (12, 13, 17), (34, 36, 43))
    paint(img, (284, 770, 484, 1010), 60, (34, 36, 43), (8, 9, 12))
    paint(img, (568, 610, 600, 682), 14, (150, 156, 168), (40, 42, 50))
    paint(img, (196, 458, 572, 834), 188, (120, 126, 138), (30, 32, 39))
    paint(img, (205, 467, 563, 825), 179, (40, 43, 51), (14, 15, 20))
    d = ImageDraw.Draw(img)
    d.arc(box(196, 458, 572, 834), 150, 260, fill=(120, 180, 255), width=5 * s)
    d.arc(box(196, 458, 572, 834), 10, 55, fill=(235, 240, 255), width=3 * s)

    # round sapphire dial
    paint(img, (226, 488, 542, 804), 158, (6, 16, 40), (1, 3, 10))
    img = glow(img, (270, 532, 498, 760), (14, 52, 140), 34)
    d = ImageDraw.Draw(img)
    d.arc(box(254, 516, 514, 776), 135, 405, fill=(22, 45, 92), width=13 * s)
    d.arc(box(254, 516, 514, 776), 135, 338, fill=(80, 150, 255), width=13 * s)
    d.arc(box(278, 540, 490, 752), 135, 290, fill=(150, 225, 255), width=7 * s)
    font = ImageFont.load_default(size=62 * s)
    d.text((cx, 640 * s), "10:09", font=font, fill=(244, 248, 255), anchor="mm")
    small = ImageFont.load_default(size=22 * s)
    d.text((cx, 692 * s), "AI ready", font=small, fill=(150, 200, 255), anchor="mm")

    return img.resize((WIDTH, HEIGHT), Image.LANCZOS)


def ensure_master() -> bool:
    """Returns False when only the drawn placeholder is available."""
    step = "shot1 keyframe"
    if MASTER.exists():
        report(step, "using the existing assets/shot1.png")
        return True
    cached = cache_file("shot1", ".png", MASTER_PROMPT)
    if reuse(cached, MASTER, step):
        return True
    for name, function in (("Pollinations FLUX (no HF quota)", master_from_pollinations),
                           ("FLUX.1-schnell Space", master_from_space),
                           ("FLUX.1-schnell Inference API", master_from_inference_api)):
        try:
            log(f"Generating the hero photo with {name}...")
            function()
            remember(MASTER, cached)
            report(step, f"{name} SUCCEEDED")
            return True
        except Exception as error:
            report(step, f"{name} FAILED: {describe(error)}", True)
    save_photo(pillow_render(), MASTER)
    report(step, "drawn placeholder used", True)
    return False


# ---------------------------------------------------------------- Step B: camera angles

def kontext_endpoint(client) -> tuple[str, list[dict]]:
    """Read the Space's live API so parameter names are never guessed."""
    endpoints = client.view_api(return_format="dict", print_info=False)["named_endpoints"]
    for name in sorted(endpoints, key=lambda n: n != "/infer"):
        parameters = endpoints[name]["parameters"]
        names = [p.get("parameter_name") or "" for p in parameters]
        if "prompt" in names and any(p.get("component") == "Image" for p in parameters):
            log(f"Kontext live API: {name}({', '.join(names)})")
            return name, parameters
    raise RuntimeError(f"no image-edit endpoint, found {list(endpoints)}")


def kontext_edit(shot: dict) -> None:
    from gradio_client import Client, handle_file

    client = Client(KONTEXT, token=TOKEN, verbose=False)
    api_name, parameters = kontext_endpoint(client)
    wanted = {"prompt": shot["edit"], "seed": SEED, "randomize_seed": False,
              "guidance_scale": 2.5, "steps": 28}
    arguments = {}
    for p in parameters:
        name = p.get("parameter_name")
        if p.get("component") == "Image":
            arguments[name] = handle_file(str(MASTER))
        elif name in wanted:
            arguments[name] = wanted[name]
        elif not p.get("parameter_has_default", False):
            arguments[name] = None
    save_result_image(wait_for(client.submit(api_name=api_name, **arguments)), still_path(shot))


def make_keyframes() -> None:
    for shot in SHOTS[1:]:
        step = f"{shot['name']} keyframe"
        if still_path(shot).exists():
            report(step, f"using the existing assets/{shot['name']}.png")
            continue
        cached = cache_file(shot["name"], ".png", shot["edit"], MASTER)
        if reuse(cached, still_path(shot), step):
            continue
        try:
            log(f"Editing shot1.png into {shot['name']}.png with FLUX.1-Kontext-Dev...")
            kontext_edit(shot)
            remember(still_path(shot), cached)
            report(step, "FLUX.1-Kontext-Dev SUCCEEDED")
        except Exception as error:
            report(step, f"FLUX.1-Kontext-Dev FAILED, animating shot1.png: {describe(error)}", True)


# ---------------------------------------------------------------- Step C: video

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
            arguments[name] = handle_file(str(source_image(shot)))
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
    name, own_still = shot["name"], still_path(shot).exists()
    zoom, focus_x, focus_y = {
        "shot1": (f"1+0.14*{ease}", f"(0.44+0.12*{ease})", "0.5"),            # push and drift
        "shot2": (f"1+0.12*{ease}" if own_still else f"1.3+0.6*{ease}",       # into the face
                  "0.5", "0.5" if own_still else "0.47"),
        "shot3": ("1.35", f"(0.38+0.24*{ease})", "0.55"),                     # lateral pan
    }[name]
    ffmpeg("-i", str(source_image(shot)), "-vf",
           "scale=2160:3840:force_original_aspect_ratio=increase:flags=lanczos,crop=2160:3840,"
           f"zoompan=z='{zoom}':x='iw*{focus_x}-iw/zoom/2':y='ih*{focus_y}-ih/zoom/2'"
           f":d={frames}:s=1080x1920:fps=60,setsar=1",
           "-frames:v", str(frames), *ENCODE, str(clip_path(shot)))


def make_clip(shot: dict, dead: set[str], real_photo: bool) -> None:
    """`dead` carries Spaces that already failed for good, so later shots skip them."""
    clip_path(shot).parent.mkdir(parents=True, exist_ok=True)
    step = f"{shot['name']} video"
    cached = cache_file(shot["name"], ".mp4", shot["motion"], source_image(shot))
    if reuse(cached, clip_path(shot), step):
        return
    # Never spend GPU quota animating the drawn placeholder.
    for space in VIDEO_SPACES if real_photo else []:
        if space in dead:
            continue
        for attempt in (1, 2):
            try:
                log(f"Animating {shot['name']} with {space} (attempt {attempt})...")
                video_from_space(space, shot)
                remember(clip_path(shot), cached)
                report(step, f"{space} SUCCEEDED")
                return
            except Exception as error:
                message = describe(error)
                report(step, f"{space} FAILED: {message}", True)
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
    report(step, "still-image camera move (no AI motion)", True)


def main() -> None:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        sys.exit("ffmpeg and ffprobe are required")
    check_token()
    real_photo = ensure_master()
    if real_photo:
        make_keyframes()
    dead: set[str] = set()
    for shot in SHOTS:
        make_clip(shot, dead, real_photo)
        log(f"Done: {clip_path(shot)} ({duration_of(clip_path(shot)):.2f}s)")


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    os._exit(0)  # do not wait on a stuck gradio_client worker thread
