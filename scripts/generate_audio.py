#!/usr/bin/env python3
"""Synthesize public/bgm.mp3: 10 s, 120 BPM electronic beat with whooshes on the cuts.

Standard library only (plus ffmpeg for the MP3). Output is deterministic.
"""
import math
import random
import subprocess
import sys
import tempfile
import wave
from array import array
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "public" / "bgm.mp3"
RATE = 44100
SECONDS = 10.0
BEAT = 0.5  # 120 BPM
CUTS = (3.0, 5.0, 7.0)  # frames 90, 150, 210 in src/AdVideo.tsx
N = int(RATE * SECONDS)
TAU = 2 * math.pi

rng = random.Random(7)
drums = [0.0] * N
music = [0.0] * N


def add(track, start, length, fn):
    first = int(start * RATE)
    for i in range(int(length * RATE)):
        j = first + i
        if 0 <= j < N:
            track[j] += fn(i / RATE)


def kick(t0):
    phase = [0.0]

    def fn(t):
        phase[0] += TAU * (48 + 110 * math.exp(-t * 32)) / RATE
        return 0.9 * math.sin(phase[0]) * math.exp(-t * 11)

    add(drums, t0, 0.35, fn)


def noise(t0, length, gain, decay):
    last = [0.0]

    def fn(t):
        white = rng.uniform(-1, 1)
        high = white - last[0]  # crude high-pass
        last[0] = white
        return gain * high * math.exp(-t * decay)

    add(drums, t0, length, fn)


def bass(t0, freq):
    def fn(t):
        tone = math.sin(TAU * freq * t) + 0.35 * math.sin(TAU * 2 * freq * t)
        return 0.30 * math.tanh(1.8 * tone) * min(1, t * 200) * math.exp(-t * 5)

    add(music, t0, 0.24, fn)


def pluck(t0, freq):
    def fn(t):
        saw = sum(math.sin(TAU * freq * k * t) / k for k in range(1, 6))
        return 0.09 * saw * min(1, t * 300) * math.exp(-t * 14)

    add(music, t0, 0.25, fn)


def whoosh(peak):
    state = [0.0, 0.0]

    def fn(t):
        x = t - 0.45  # 0 at the cut
        env = math.exp(x * 9) if x < 0 else math.exp(-x * 20)
        cutoff = 400 + 7600 * min(1.0, t / 0.45) ** 2
        a = 1 - math.exp(-TAU * cutoff / RATE)
        state[0] += a * (rng.uniform(-1, 1) - state[0])
        state[1] += a * (state[0] - state[1])
        return 1.1 * env * state[1]

    add(drums, peak - 0.45, 0.65, fn)


roots = [55.0, 43.65, 65.41, 49.0]  # A, F, C, G
chords = [(440, 523.25, 659.25), (349.23, 440, 523.25),
          (392, 523.25, 659.25), (392, 493.88, 587.33)]

for beat in range(int(SECONDS / BEAT)):
    t = beat * BEAT
    bar = (beat // 4) % 4
    kick(t)
    noise(t + BEAT / 2, 0.08, 0.22, 55)
    noise(t + BEAT / 4, 0.03, 0.08, 120)
    noise(t + 3 * BEAT / 4, 0.03, 0.08, 120)
    if beat % 2 == 1:
        noise(t, 0.16, 0.30, 26)  # clap
    bass(t + BEAT / 4, roots[bar])
    bass(t + BEAT / 2, roots[bar] * 2)
    for step in range(4):
        pluck(t + step * BEAT / 4, chords[bar][(beat * 4 + step) % 3] * (2 if step == 3 else 1))

for cut in CUTS:
    whoosh(cut)

mix = []
for i in range(N):
    since_beat = (i / RATE) % BEAT
    duck = 1 - 0.65 * math.exp(-since_beat * 14)  # sidechain pump
    fade = min(1.0, i / (0.02 * RATE), (N - i) / (0.6 * RATE))
    mix.append(math.tanh(drums[i] + music[i] * duck) * fade)

peak = max(abs(v) for v in mix) or 1.0
pcm = array("h", (int(v / peak * 0.92 * 32767) for v in mix))
if sys.byteorder == "big":
    pcm.byteswap()

OUT.parent.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    wav = Path(tmp) / "bgm.wav"
    with wave.open(str(wav), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        handle.writeframes(pcm.tobytes())
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav),
                    "-ac", "2", "-b:a", "192k", str(OUT)], check=True)
print(f"Wrote {OUT}")
