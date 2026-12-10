#!/usr/bin/env python3
"""Fast-paced, conversion-focused HumpyCalculator vertical advertisement."""
from pathlib import Path
import math
import asyncio
import shutil
import struct
import subprocess
import wave

from PIL import Image, ImageDraw, ImageFont, ImageFilter
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
ASSETS = OUT / "assets"
W, H, FPS = 1080, 1920, 30
BASE = "https://www.humpycalculator.com"
VOICE_TEXT = (
    "Stop opening five different websites just to solve everyday problems. "
    "Meet Humpy Calculator. Math, physics, chemistry, finance, health, and unit converters, "
    "all in one place. Get your answer and see the steps behind it. "
    "Whether you are studying, checking a number, or converting units, get it done faster. "
    "Stop searching. Start solving. Visit HumpyCalculator dot com now."
)
# Actual public category routes from the live HumpyCalculator website.
PAGES = [
    ("HOOK", "One website. So many answers.", "/", "home"),
    ("MATH", "Percentages. Algebra. GPA.", "/calculators/math/", "math"),
    ("PHYSICS", "Force. Energy. Speed.", "/calculators/physics/", "physics"),
    ("CHEMISTRY", "Molarity. pH. Gas laws.", "/calculators/chemistry/", "chemistry"),
    ("FINANCE", "EMI. Interest. Discounts.", "/calculators/finance/", "finance"),
    ("HEALTH", "BMI. Calories. Hydration.", "/calculators/health/", "health"),
    ("CONVERTERS", "Length. Weight. Temperature.", "/calculators/conversion/", "conversion"),
    ("YOUR TURN", "Stop searching. Start solving.", "/", "cta"),
]
SCENE_SECONDS = 3.6
XFADE = 0.32

def run(cmd):
    subprocess.run(cmd, check=True)

def duration(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True
    )
    return float(r.stdout.strip())

def font(size, bold=False):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    for p in paths:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

async def capture_pages():
    ASSETS.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": 1440, "height": 1100}, device_scale_factor=1)
            for label, _, path, key in PAGES:
                await page.goto(BASE + path, wait_until="domcontentloaded", timeout=60000)
                await page.wait_for_timeout(900)
                # Capture the real page itself, not a mockup.
                await page.screenshot(path=str(ASSETS / f"{key}.png"), full_page=False)
                print(f"Captured {label}: {BASE + path}")
        finally:
            await browser.close()

def crop_cover(img, size):
    tw, th = size
    scale = max(tw / img.width, th / img.height)
    img = img.resize((int(img.width * scale), int(img.height * scale)), Image.Resampling.LANCZOS)
    x = (img.width - tw) // 2
    y = (img.height - th) // 2
    return img.crop((x, y, x + tw, y + th))

def rounded_crop(img, size, radius=34):
    img = crop_cover(img.convert("RGB"), size)
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0]-1, size[1]-1), radius=radius, fill=255)
    return img, mask

def make_scene(i, item):
    label, headline, _, key = item
    im = Image.new("RGB", (W, H), "#f5f8ff")
    d = ImageDraw.Draw(im)

    # Clean Humpy blue identity, with energetic graphic slashes.
    d.rectangle((0, 0, W, 22), fill="#0752c5")
    d.ellipse((760, -230, 1320, 330), fill="#e4edff")
    d.polygon([(0, 770), (1080, 620), (1080, 760), (0, 910)], fill="#edf3ff")
    d.rounded_rectangle((62, 64, 455, 150), radius=38, fill="#0752c5")
    d.rounded_rectangle((82, 82, 132, 132), radius=13, fill="white")
    d.text((96, 84), "H", font=font(34, True), fill="#0752c5")
    d.text((151, 86), "Humpy Calculator", font=font(29, True), fill="white")

    # Hook and CTA are text-led. Category scenes show the corresponding real page.
    if key == "home":
        d.text((66, 245), "STOP SCROLLING.", font=font(74, True), fill="#101828")
        d.text((66, 340), "START SOLVING.", font=font(82, True), fill="#0752c5")
        d.text((72, 470), "Why use five different websites?", font=font(34), fill="#53627a")
    elif key == "cta":
        d.text((66, 260), "YOUR NEXT", font=font(80, True), fill="#101828")
        d.text((66, 355), "ANSWER IS HERE.", font=font(76, True), fill="#0752c5")
        d.text((72, 500), "One place. A whole lot less hassle.", font=font(32), fill="#53627a")
    else:
        d.text((72, 238), label, font=font(32, True), fill="#0752c5")
        d.text((66, 305), headline, font=font(67, True), fill="#101828")

    # Real live site screenshot in a large floating panel.
    shot = Image.open(ASSETS / f"{key}.png").convert("RGB")
    if key in ("home", "cta"):
        # Keep the homepage hero and categories visible in the capture.
        panel_size = (944, 850)
    else:
        panel_size = (944, 850)
    panel, mask = rounded_crop(shot, panel_size, 34)
    panel = panel.filter(ImageFilter.UnsharpMask(radius=1.2, percent=130, threshold=3))
    im.paste(panel, (68, 820), mask)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((52, 804, 1028, 1686), radius=48, outline="white", width=14)
    d.rounded_rectangle((52, 804, 1028, 1686), radius=48, outline="#c7d9f7", width=3)

    if key == "cta":
        d.rounded_rectangle((70, 1730, 1010, 1855), radius=55, fill="#0752c5")
        text = "VISIT HUMPYCALCULATOR.COM"
        bbox = d.textbbox((0, 0), text, font=font(34, True))
        d.text(((W - (bbox[2]-bbox[0])) // 2, 1767), text, font=font(34, True), fill="white")
    else:
        d.text((72, 1740), "www.humpycalculator.com", font=font(33, True), fill="#0752c5")
        d.rounded_rectangle((785, 1718, 1008, 1790), radius=34, fill="#0752c5")
        d.text((820, 1737), "TRY IT", font=font(25, True), fill="white")
    return im

def make_voice(path):
    # Prefer natural online English voice; fallback keeps the workflow running offline.
    try:
        from gtts import gTTS
        gTTS(text=VOICE_TEXT, lang="en", tld="com", slow=False).save(str(path))
        print("Narration generated with Google TTS.")
    except Exception as exc:
        print(f"Online TTS unavailable ({exc}); using offline eSpeak voice.")
        wav = path.with_suffix(".wav")
        if not shutil.which("espeak-ng"):
            raise RuntimeError("Install gTTS or espeak-ng to create narration.")
        run(["espeak-ng", "-v", "en-us", "-s", "168", "-a", "175", "-w", str(wav), VOICE_TEXT])
        run(["ffmpeg", "-y", "-i", str(wav), "-codec:a", "libmp3lame", "-q:a", "3", str(path)])

def make_music(path, seconds):
    # Original upbeat electronic pulse; no copyrighted song or external download.
    sr = 22050
    frames = bytearray()
    chords = [(261.63, 329.63, 392.00), (196.00, 246.94, 293.66),
              (220.00, 261.63, 329.63), (174.61, 220.00, 261.63)]
    for n in range(int(sr * seconds)):
        t = n / sr
        chord = chords[int(t * 2) % 4]
        pad = sum(math.sin(2 * math.pi * f * t) for f in chord) / 3
        beat = math.sin(2 * math.pi * 65 * t) * (0.5 + 0.5 * math.sin(2 * math.pi * 2 * t))
        tick = math.sin(2 * math.pi * 1400 * t) if (t % 0.5) < 0.035 else 0
        fade = min(1.0, t / 0.5, max(0.0, (seconds - t) / 0.7))
        sample = max(-1, min(1, (0.45 * pad + 0.18 * beat + 0.035 * tick) * 0.20 * fade))
        v = int(sample * 32767)
        frames.extend(struct.pack("<hh", v, v))
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes(frames)

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ASSETS.mkdir(parents=True, exist_ok=True)
    print("STEP 1/5: Capturing real HumpyCalculator pages...")
    asyncio.run(capture_pages())

    print("STEP 2/5: Creating fast, branded scenes...")
    clips = []
    for i, item in enumerate(PAGES):
        scene = ASSETS / f"scene_{i:02d}.png"
        clip = ASSETS / f"clip_{i:02d}.mp4"
        make_scene(i, item).save(scene)
        # A fast, subtle push-in on every scene.
        run([
            "ffmpeg", "-y", "-loop", "1", "-i", str(scene), "-t", str(SCENE_SECONDS),
            "-vf", f"zoompan=z='min(zoom+0.0010,1.035)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},format=yuv420p",
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-r", str(FPS), str(clip)
        ])
        clips.append(clip)

    print("STEP 3/5: Cutting scenes with punchy crossfades...")
    args = []
    for c in clips:
        args += ["-i", str(c)]
    filters = []
    current = "[0:v]"
    elapsed = SCENE_SECONDS
    for i in range(1, len(clips)):
        out = f"[v{i}]"
        offset = elapsed - XFADE * i
        filters.append(f"{current}[{i}:v]xfade=transition=fade:duration={XFADE}:offset={offset:.3f}{out}")
        current = out
        elapsed += SCENE_SECONDS
    silent = ASSETS / "video_no_audio.mp4"
    run(["ffmpeg", "-y", *args, "-filter_complex", ";".join(filters),
         "-map", current, "-an", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "20", "-pix_fmt", "yuv420p", str(silent)])

    print("STEP 4/5: Adding energetic narration and original background music...")
    voice = ASSETS / "narration.mp3"
    music = ASSETS / "music.wav"
    make_voice(voice)
    video_seconds = duration(silent)
    make_music(music, video_seconds + 1)
    final = OUT / "humpycalculator_intro_1080x1920.mp4"
    # Duck music under voice; narration starts immediately.
    run([
        "ffmpeg", "-y", "-i", str(silent), "-i", str(voice), "-i", str(music),
        "-filter_complex",
        "[1:a]volume=1.25,apad=pad_dur=2[voice];"
        "[2:a]volume=0.23[music];"
        "[voice][music]amix=inputs=2:duration=first:dropout_transition=1,loudnorm=I=-16:TP=-1.5:LRA=11[a]",
        "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-t", f"{video_seconds:.3f}", "-movflags", "+faststart", str(final)
    ])

    print("STEP 5/5: Verifying output...")
    if not final.exists() or final.stat().st_size < 100000:
        raise RuntimeError("Final video was not created.")
    print(f"SUCCESS: {final}")
    print(f"Duration: {duration(final):.1f} seconds")
    print(f"Size: {final.stat().st_size / 1024 / 1024:.1f} MB")

if __name__ == "__main__":
    main()
