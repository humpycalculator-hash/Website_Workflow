#!/usr/bin/env python3
"""Standalone HumpyCalculator introduction video generator."""
from pathlib import Path
import asyncio
import subprocess
import textwrap

from PIL import Image, ImageDraw, ImageFont
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
ASSETS = OUT / "assets"
W, H = 1080, 1920
URL = "https://www.humpycalculator.com"
FPS = 30

SCRIPT = [
    ("HumpyCalculator", "A smarter way to calculate, learn, and solve everyday problems."),
    ("One place. Many answers.", "From quick calculations to useful tools, HumpyCalculator brings practical calculators together in one simple place."),
    ("Mathematics", "Solve mathematical problems with tools designed to make calculations easier."),
    ("Physics & Chemistry", "Explore science calculators that help you work through important values and formulas."),
    ("Finance & Health", "Make everyday number work simpler, from finance calculations to health-related tools."),
    ("Converters & more", "Convert units, compare values, and find the tool you need without the hassle."),
    ("Compute Anything.", "HumpyCalculator. Compute Anything. Understand Everything. Visit HumpyCalculator dot com."),
]


def run(cmd):
    subprocess.run(cmd, check=True)


def font(size, bold=False):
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
        page = await browser.new_page(
            viewport={"width": 1440, "height": 1100},
            device_scale_factor=1,
        )
        try:
            await page.goto(URL, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(5000)
            await page.screenshot(
                path=str(ASSETS / "website.png"),
                full_page=True,
            )
            print(f"Captured website: {URL} | Page title: {await page.title()}")
        except Exception as exc:
            raise RuntimeError(
                f"Could not capture {URL}. Confirm the site is public and reachable. "
                f"Browser error: {exc}"
            ) from exc
        finally:
            await browser.close()


def fit_image(img, size):
    img = img.convert("RGB")
    img.thumbnail(size, Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", size, "#eef5ff")
    canvas.paste(img, ((size[0] - img.width) // 2, (size[1] - img.height) // 2))
    return canvas


def make_scene(index, title, subtitle, site_img):
    im = Image.new("RGB", (W, H), "#071b45")
    draw = ImageDraw.Draw(im)

    for y in range(H):
        t = y / H
        color = (int(7 + 10 * t), int(27 + 35 * t), int(69 + 75 * t))
        draw.line((0, y, W, y), fill=color)

    draw.ellipse((760, -180, 1320, 380), fill="#123d83")
    draw.ellipse((-240, 1320, 360, 1920), fill="#0c3476")
    draw.rounded_rectangle((64, 70, 440, 145), radius=32, fill="#ffffff")
    draw.text((90, 88), "HumpyCalculator", font=font(34, True), fill="#123b83")
    draw.text((70, 235), f"{index + 1:02d}  /  07", font=font(27, True), fill="#91c7ff")

    y = 340
    for line in textwrap.wrap(title, width=22):
        draw.text((70, y), line, font=font(78, True), fill="white", stroke_width=1)
        y += 100

    y += 30
    for line in textwrap.wrap(subtitle, width=36):
        draw.text((74, y), line, font=font(35), fill="#d8eaff")
        y += 52

    preview = fit_image(site_img, (900, 740))
    mask = Image.new("L", preview.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 899, 739), radius=30, fill=255)
    im.paste(preview, (90, 1000), mask)
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((70, 980, 1010, 1760), radius=48, outline="#8cc8ff", width=5)
    draw.text((72, 1810), "www.humpycalculator.com", font=font(34, True), fill="white")
    return im


def make_voice(text, destination):
    # Use a locally installed voice so the build does not depend on
    # Microsoft's Edge TTS websocket, which can reject GitHub runners.
    run([
        "espeak-ng",
        "-v", "en-us",
        "-s", "148",
        "-a", "165",
        "-w", str(destination),
        text,
    ])


def probe_duration(path):
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        check=True, capture_output=True, text=True,
    )
    return float(result.stdout.strip())


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ASSETS.mkdir(parents=True, exist_ok=True)

    print("Step 1/4: Capturing the live website...")
    await capture_site()
    site_img = Image.open(ASSETS / "website.png")

    print("Step 2/4: Creating branded scenes and voiceovers...")
    segments = []
    for index, (title, subtitle) in enumerate(SCRIPT):
        scene_path = ASSETS / f"scene_{index + 1:02d}.png"
        audio_path = ASSETS / f"voice_{index + 1:02d}.wav"
        clip_path = ASSETS / f"clip_{index + 1:02d}.mp4"

        make_scene(index, title, subtitle, site_img).save(scene_path)
        make_voice(subtitle, audio_path)
        duration = probe_duration(audio_path) + 0.35

        print(f"Rendering scene {index + 1}/{len(SCRIPT)} ({duration:.1f}s)...")
        run([
            "ffmpeg", "-y",
            "-loop", "1", "-i", str(scene_path),
            "-i", str(audio_path),
            "-vf", f"scale={W}:{H},format=yuv420p",
            "-r", str(FPS),
            "-t", f"{duration:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-c:a", "aac", "-b:a", "160k",
            "-ar", "44100", "-ac", "2",
            "-movflags", "+faststart",
            str(clip_path),
        ])
        segments.append(clip_path)

    print("Step 3/4: Joining scenes into the final video...")
    concat_file = ASSETS / "concat.txt"
    concat_file.write_text(
        "".join(f"file '{segment.as_posix()}'\n" for segment in segments),
        encoding="utf-8",
    )

    output_file = OUT / "humpycalculator_intro_1080x1920.mp4"
    run([
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-c", "copy",
        "-movflags", "+faststart",
        str(output_file),
    ])

    print("Step 4/4: Verifying output...")
    if not output_file.exists() or output_file.stat().st_size == 0:
        raise RuntimeError("FFmpeg finished but the expected MP4 file is missing or empty.")

    print(f"SUCCESS: Video created at {output_file}")
    print(f"Video size: {output_file.stat().st_size / (1024 * 1024):.1f} MB")
    print(f"Video duration: {probe_duration(output_file):.1f} seconds")


if __name__ == "__main__":
    asyncio.run(main())
