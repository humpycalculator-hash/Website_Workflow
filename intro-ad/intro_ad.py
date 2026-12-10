#!/usr/bin/env python3
"""Cinematic HumpyCalculator intro ad generator (vertical 9:16)."""
from pathlib import Path
import asyncio
import math
import shutil
import struct
import subprocess
import textwrap
import wave

from PIL import Image, ImageDraw, ImageFont, ImageFilter
from playwright.async_api import async_playwright
from gtts import gTTS

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
ASSETS = OUT / "assets"
W, H, FPS = 1080, 1920, 30
URL = "https://www.humpycalculator.com"
TRANSITION = 0.85

SCENES = [
    ("Meet HumpyCalculator", "A smarter space for everyday calculations.", "hero"),
    ("Everything in one place", "From mathematics and science to finance, health and conversions.", "desktop"),
    ("Mathematics, made clearer", "Work through percentages, fractions, equations and more — with clear steps.", "mobile"),
    ("Explore science", "Find useful physics and chemistry tools for formulas, values and problems.", "desktop"),
    ("Everyday numbers, simplified", "Use finance and health calculators for helpful everyday estimates.", "mobile"),
    ("Convert in seconds", "Move between units, compare values and get to the answer faster.", "desktop"),
    ("Compute Anything.", "Understand Everything. Explore HumpyCalculator today.", "hero"),
]

def run(command):
    subprocess.run(command, check=True)

def probe_duration(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        check=True, capture_output=True, text=True
    )
    return float(result.stdout.strip())

def get_font(size, bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()

async def capture_site():
    ASSETS.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            desktop = await browser.new_page(viewport={"width": 1440, "height": 1500}, device_scale_factor=1)
            await desktop.goto(URL, wait_until="domcontentloaded", timeout=60000)
            await desktop.wait_for_timeout(3500)
            await desktop.screenshot(path=str(ASSETS / "desktop.png"), full_page=False)
            await desktop.screenshot(path=str(ASSETS / "fullpage.png"), full_page=True)

            mobile = await browser.new_page(
                viewport={"width": 430, "height": 1500},
                device_scale_factor=1,
                is_mobile=True,
                has_touch=True,
            )
            await mobile.goto(URL, wait_until="domcontentloaded", timeout=60000)
            await mobile.wait_for_timeout(2500)
            await mobile.screenshot(path=str(ASSETS / "mobile.png"), full_page=False)
            print(f"Captured live website: {URL} | {await desktop.title()}")
        finally:
            await browser.close()

def crop_fit(image, size, focus="center"):
    image = image.convert("RGB")
    target_w, target_h = size
    scale = max(target_w / image.width, target_h / image.height)
    resized = image.resize((int(image.width * scale), int(image.height * scale)), Image.Resampling.LANCZOS)
    left = max(0, (resized.width - target_w) // 2)
    if focus == "top":
        top = 0
    elif focus == "bottom":
        top = max(0, resized.height - target_h)
    else:
        top = max(0, (resized.height - target_h) // 2)
    return resized.crop((left, top, left + target_w, top + target_h))

def rounded_paste(base, image, box, radius=34):
    x1, y1, x2, y2 = box
    image = crop_fit(image, (x2 - x1, y2 - y1))
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, image.width - 1, image.height - 1), radius=radius, fill=255)
    base.paste(image, (x1, y1), mask)

def draw_gradient():
    im = Image.new("RGB", (W, H), "#f5f8ff")
    pixels = im.load()
    top = (248, 251, 255)
    bottom = (224, 234, 251)
    for y in range(H):
        t = y / (H - 1)
        c = tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3))
        for x in range(W):
            pixels[x, y] = c
    return im

def make_scene(index, title, subtitle, visual, site_assets):
    im = draw_gradient()
    d = ImageDraw.Draw(im)

    # Soft brand shapes and blue light accents.
    d.ellipse((760, -240, 1320, 320), fill="#e4edff")
    d.ellipse((-260, 1260, 330, 1850), fill="#e9f0ff")
    d.rounded_rectangle((64, 68, 420, 148), radius=38, fill="#0752c5")
    d.rounded_rectangle((82, 84, 130, 132), radius=13, fill="white")
    d.text((94, 88), "H", font=get_font(32, True), fill="#0752c5")
    d.text((150, 87), "Humpy Calculator", font=get_font(29, True), fill="white")
    d.text((72, 220), f"{index + 1:02d}  /  07", font=get_font(25, True), fill="#4383db")

    title_lines = textwrap.wrap(title, width=21)
    y = 315
    for line in title_lines:
        d.text((70, y), line, font=get_font(76, True), fill="#101828", stroke_width=0)
        y += 95

    y += 22
    for line in textwrap.wrap(subtitle, width=42):
        d.text((76, y), line, font=get_font(34), fill="#526078")
        y += 52

    if visual == "mobile":
        shot = Image.open(site_assets / "mobile.png")
        # Crop away the browser/device chrome: screenshot is a clean Playwright page capture.
        rounded_paste(im, shot, (180, 890, 900, 1740), 40)
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((164, 874, 916, 1756), radius=54, outline="#ffffff", width=12)
        d.rounded_rectangle((164, 874, 916, 1756), radius=54, outline="#c8d8f5", width=3)
    elif visual == "hero":
        shot = Image.open(site_assets / "desktop.png")
        rounded_paste(im, shot, (74, 890, 1006, 1690), 38)
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((60, 876, 1020, 1705), radius=52, outline="#ffffff", width=12)
        d.rounded_rectangle((60, 876, 1020, 1705), radius=52, outline="#c8d8f5", width=3)
    else:
        shot = Image.open(site_assets / "fullpage.png")
        rounded_paste(im, shot, (74, 890, 1006, 1690), 38)
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((60, 876, 1020, 1705), radius=52, outline="#ffffff", width=12)
        d.rounded_rectangle((60, 876, 1020, 1705), radius=52, outline="#c8d8f5", width=3)

    d.text((72, 1815), "www.humpycalculator.com", font=get_font(30, True), fill="#0752c5")
    d.rounded_rectangle((820, 1794, 1005, 1855), radius=28, fill="#0752c5")
    d.text((851, 1808), "EXPLORE", font=get_font(22, True), fill="white")
    return im

def make_voice(text, destination):
    """Use Google TTS for a more natural voice; fall back to local eSpeak if blocked."""
    try:
        gTTS(text=text, lang="en", tld="com", slow=False).save(str(destination))
        print("Voiceover: Google English TTS")
    except Exception as exc:
        fallback = destination.with_suffix(".wav")
        print(f"Google TTS unavailable ({exc}); using local eSpeak fallback.")
        if not shutil.which("espeak-ng"):
            raise RuntimeError("Neither Google TTS nor espeak-ng is available.") from exc
        run(["espeak-ng", "-v", "en-us", "-s", "145", "-a", "165", "-w", str(fallback), text])
        run(["ffmpeg", "-y", "-i", str(fallback), "-codec:a", "libmp3lame", "-q:a", "3", str(destination)])

def create_original_music(destination, duration):
    """Create a quiet, original ambient bed with a gentle four-chord progression."""
    sample_rate = 22050
    total = int(sample_rate * (duration + 1.0))
    # Cmaj7, G, Am7, Fmaj7; frequencies in Hz.
    chords = [
        (261.63, 329.63, 392.00, 493.88),
        (196.00, 246.94, 293.66, 392.00),
        (220.00, 261.63, 329.63, 392.00),
        (174.61, 220.00, 261.63, 329.63),
    ]
    melody = [523.25, 493.88, 440.00, 392.00, 440.00, 392.00, 329.63, 392.00]
    frames = bytearray()
    for n in range(total):
        t = n / sample_rate
        chord = chords[int(t // 4) % len(chords)]
        # Gentle attack/release and slow movement keep the music behind narration.
        envelope = min(1.0, t / 2.0, max(0.0, (duration + 1.0 - t) / 2.0))
        pad = sum(math.sin(2 * math.pi * f * t) for f in chord) / 4.0
        pad += 0.16 * math.sin(2 * math.pi * melody[int(t * 1.0) % len(melody)] * t)
        pulse = 0.10 * math.sin(2 * math.pi * 110.0 * t) * (0.5 + 0.5 * math.sin(2 * math.pi * 0.5 * t))
        sample = max(-1.0, min(1.0, (pad * 0.65 + pulse) * 0.11 * envelope))
        value = int(sample * 32767)
        frames.extend(struct.pack("<hh", value, value))
    with wave.open(str(destination), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(frames)

async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ASSETS.mkdir(parents=True, exist_ok=True)

    print("Step 1/5: Capturing clean desktop and mobile website views...")
    await capture_site()

    print("Step 2/5: Designing branded scenes and narration...")
    clips, voices, slot_durations = [], [], []
    voice_texts = [
        "Meet Humpy Calculator, a smarter space for everyday calculations.",
        "From mathematics and science to finance, health and unit conversions, useful tools come together in one place.",
        "Work through percentages, fractions, equations and more, with clear steps that help you understand the answer.",
        "Explore physics and chemistry calculators for formulas, values and everyday scientific problems.",
        "Make everyday number work simpler with finance and health calculators, all in one convenient place.",
        "Convert units, compare values and move from question to answer faster.",
        "Humpy Calculator. Compute Anything. Understand Everything. Explore HumpyCalculator dot com today.",
    ]

    for i, (title, subtitle, visual) in enumerate(SCENES):
        scene_path = ASSETS / f"scene_{i+1:02d}.png"
        voice_path = ASSETS / f"voice_{i+1:02d}.mp3"
        clip_path = ASSETS / f"clip_{i+1:02d}.mp4"

        make_scene(i, title, subtitle, visual, ASSETS).save(scene_path, quality=95)
        make_voice(voice_texts[i], voice_path)
        voice_duration = probe_duration(voice_path)
        slot = max(voice_duration + 1.65, 5.2)
        slot_durations.append(slot)
        voices.append(voice_path)

        print(f"Rendering cinematic scene {i+1}/7...")
        run([
            "ffmpeg", "-y", "-loop", "1", "-i", str(scene_path),
            "-t", f"{slot:.3f}",
            "-vf", f"zoompan=z='min(zoom+0.00022,1.045)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},format=yuv420p",
            "-r", str(FPS), "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-pix_fmt", "yuv420p", str(clip_path),
        ])
        clips.append(clip_path)

    print("Step 3/5: Applying smooth cinematic crossfades...")
    inputs = []
    for clip in clips:
        inputs.extend(["-i", str(clip)])
    filter_parts = []
    current = "[0:v]"
    elapsed = slot_durations[0]
    for i in range(1, len(clips)):
        next_label = f"[v{i}]"
        offset = elapsed - TRANSITION * i
        filter_parts.append(
            f"{current}[{i}:v]xfade=transition=fade:duration={TRANSITION}:offset={offset:.3f}{next_label}"
        )
        current = next_label
        elapsed += slot_durations[i]
    video_filter = ";".join(filter_parts)
    silent_video = ASSETS / "visual_track.mp4"
    run(["ffmpeg", "-y", *inputs, "-filter_complex", video_filter,
         "-map", current, "-an", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "21", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(silent_video)])

    print("Step 4/5: Mixing narration with an original ambient soundtrack...")
    voice_inputs = []
    voice_filters = []
    elapsed = 0.0
    for i, (voice, slot) in enumerate(zip(voices, slot_durations)):
        voice_inputs.extend(["-i", str(voice)])
        delay_ms = int(elapsed * 1000)
        voice_filters.append(f"[{i+1}:a]adelay={delay_ms}|{delay_ms},volume=1.35[v{i}]")
        elapsed += slot - TRANSITION
    music_path = ASSETS / "original_music.wav"
    video_duration = sum(slot_durations) - TRANSITION * (len(clips) - 1)
    create_original_music(music_path, video_duration)

    mix_inputs = "".join(f"[v{i}]" for i in range(len(voices)))
    music_index = len(voices) + 1
    audio_filter = ";".join(voice_filters)
    audio_filter += f";[{music_index}:a]volume=0.48[music]"
    audio_filter += f";{mix_inputs}[music]amix=inputs={len(voices)+1}:duration=longest:dropout_transition=2,loudnorm=I=-16:TP=-1.5:LRA=11[aout]"

    final_path = OUT / "humpycalculator_intro_1080x1920.mp4"
    run([
        "ffmpeg", "-y", "-i", str(silent_video), *voice_inputs, "-i", str(music_path),
        "-filter_complex", audio_filter,
        "-map", "0:v", "-map", "[aout]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-shortest", "-movflags", "+faststart", str(final_path),
    ])

    print("Step 5/5: Verifying finished advertisement...")
    if not final_path.exists() or final_path.stat().st_size < 100000:
        raise RuntimeError("The final MP4 was not created correctly.")
    print(f"SUCCESS: {final_path}")
    print(f"File size: {final_path.stat().st_size / (1024*1024):.1f} MB")
    print(f"Duration: {probe_duration(final_path):.1f} seconds")

if __name__ == "__main__":
    asyncio.run(main())
