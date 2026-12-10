#!/usr/bin/env python3
"""Standalone HumpyCalculator introduction video generator."""
from pathlib import Path
import asyncio, subprocess, sys, textwrap, re
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from playwright.async_api import async_playwright
import edge_tts

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
ASSETS = OUT / "assets"
W, H = 1080, 1920
URL = "https://www.humpycalculator.com"
VOICE = "en-US-AriaNeural"

SCRIPT = [
    ("HumpyCalculator", "A smarter way to calculate, learn, and solve everyday problems."),
    ("One place. Many answers.", "From quick calculations to useful tools, HumpyCalculator brings practical calculators together in one simple place."),
    ("Mathematics", "Solve mathematical problems with tools designed to make calculations easier."),
    ("Physics & Chemistry", "Explore science calculators that help you work through important values and formulas."),
    ("Finance & Health", "Make everyday number work simpler, from finance calculations to health-related tools."),
    ("Converters & more", "Convert units, compare values, and find the tool you need without the hassle."),
    ("Compute Anything.", "HumpyCalculator. Compute Anything. Understand Everything. Visit HumpyCalculator dot com.")
]

def run(cmd):
    subprocess.run(cmd, check=True)

def font(size, bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    for p in candidates:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

async def capture_site():
    ASSETS.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 1100}, device_scale_factor=1)
        try:
            await page.goto(URL, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(5000)
            await page.screenshot(path=str(ASSETS / "website.png"), full_page=True)
            title = await page.title()
            print(f"Captured {URL} ({title})")
        except Exception as e:
            await browser.close()
            raise RuntimeError(f"Could not capture {URL}. Check that the site is public and reachable. Details: {e}")
        await browser.close()

def fit_image(img, size):
    img = img.convert("RGB")
    img.thumbnail(size, Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", size, "#eef5ff")
    canvas.paste(img, ((size[0]-img.width)//2, (size[1]-img.height)//2))
    return canvas

def make_scene(index, title, subtitle, site_img):
    im = Image.new("RGB", (W, H), "#071b45")
    d = ImageDraw.Draw(im)
    # Blue gradient background
    for y in range(H):
        t = y / H
        c = (int(7+10*t), int(27+35*t), int(69+75*t))
        d.line((0, y, W, y), fill=c)
    # soft decorative circles
    d.ellipse((760, -180, 1320, 380), fill="#123d83")
    d.ellipse((-240, 1320, 360, 1920), fill="#0c3476")
    d.rounded_rectangle((64, 70, 330, 145), radius=32, fill="#ffffff")
    d.text((90, 88), "HumpyCalculator", font=font(34, True), fill="#123b83")
    d.text((70, 235), f"{index+1:02d}  /  07", font=font(27, True), fill="#91c7ff")
    # headline
    lines = textwrap.wrap(title, width=22)
    y = 340
    for line in lines:
        d.text((70, y), line, font=font(78, True), fill="white", stroke_width=1)
        y += 100
    # subtitle
    y += 30
    for line in textwrap.wrap(subtitle, width=36):
        d.text((74, y), line, font=font(35), fill="#d8eaff")
        y += 52
    # website preview framed as a card
    preview = fit_image(site_img, (900, 740))
    # rounded mask
    mask = Image.new("L", preview.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0,0,899,739), radius=30, fill=255)
    im.paste(preview, (90, 1000), mask)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((70, 980, 1010, 1760), radius=48, outline="#8cc8ff", width=5)
    d.text((72, 1810), "www.humpycalculator.com", font=font(34, True), fill="white")
    return im
