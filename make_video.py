"""Step 2 of the promo bot: turn video_script.json into a vertical MP4.

Pipeline for each slide:
  1. Pillow draws a 1080x1920 picture (title + big text + brand footer)
  2. edge-tts makes a voiceover MP3 (free). If it fails, the slide is silent.
  3. ffmpeg turns picture + audio into a short clip
Finally ffmpeg joins all clips into one MP4 you can upload to Facebook.
"""
import argparse
import asyncio
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
W, H = 1080, 1920
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]
PALETTES = [  # (top, bottom) gradient colours
    ((20, 30, 80), (60, 20, 110)),
    ((10, 60, 90), (20, 20, 80)),
    ((70, 20, 100), (15, 40, 100)),
]
ACCENT = (255, 214, 64)
WHITE = (255, 255, 255)
SOFT = (200, 210, 235)


def load_font(size):
    for p in FONT_CANDIDATES:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    print("[warn] no TrueType font found, text will look small", file=sys.stderr)
    return ImageFont.load_default()


def wrap(draw, text, font, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=font) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def gradient(top, bottom):
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / (H - 1)
        d.line([(0, y), (W, y)],
               fill=tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    return img


def fit_block(draw, lines, max_w, max_h, start=78, end=34, gap=26,
              prefer_single=False):
    """Largest font size where all wrapped lines fit in the box.

    With prefer_single=True, first try to find a size where every line fits
    on ONE row (looks cleaner for formulas); otherwise allow wrapping.
    """
    if prefer_single:
        for size in range(start, 47, -2):
            font = load_font(size)
            wrapped = [wrap(draw, ln, font, max_w) for ln in lines]
            if all(len(w) == 1 for w in wrapped):
                height = sum(size * 1.25 for _ in wrapped) + gap * (len(wrapped) - 1)
                if height <= max_h:
                    return font, wrapped, size, gap
    for size in range(start, end - 1, -4):
        font = load_font(size)
        wrapped = []
        for ln in lines:
            wrapped.append(wrap(draw, ln, font, max_w))
        height = sum(len(w) * (size * 1.25) for w in wrapped) + gap * (len(wrapped) - 1)
        if height <= max_h:
            return font, wrapped, size, gap
    font = load_font(end)
    return font, [wrap(draw, ln, font, max_w) for ln in lines], end, gap


def draw_slide(slide, index, total, brand, out_path):
    top, bottom = PALETTES[index % len(PALETTES)]
    img = gradient(top, bottom)
    d = ImageDraw.Draw(img)
    margin = 90
    max_w = W - 2 * margin

    brand_font = load_font(42)
    d.text((margin, 110), brand, font=brand_font, fill=SOFT)
    d.text((W - margin, 110), f"{index + 1}/{total}", font=brand_font,
           fill=SOFT, anchor="ra")

    title_font, title_lines, tsize, _ = fit_block(
        d, [slide["title"]], max_w, 420, start=100, end=56)
    y = 300
    for ln in title_lines[0]:
        d.text((margin, y), ln, font=title_font, fill=ACCENT)
        y += int(tsize * 1.25)

    body_top = max(y + 60, 760)
    font, blocks, size, gap = fit_block(d, slide["lines"], max_w, H - body_top - 300,
                                         prefer_single=True)
    y = body_top
    for block in blocks:
        for ln in block:
            d.text((margin, y), ln, font=font, fill=WHITE)
            y += int(size * 1.25)
        y += gap

    d.rounded_rectangle([margin, H - 220, W - margin, H - 130], radius=45,
                        fill=ACCENT)
    d.text((W // 2, H - 175), "humpycalculator.com", font=load_font(46),
           fill=(30, 30, 60), anchor="mm")
    img.save(out_path)


def run(cmd):
    subprocess.run(cmd, check=True)


def audio_seconds(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def synth(text, path, voice):
    try:
        import edge_tts

        async def _go():
            await edge_tts.Communicate(text, voice).save(str(path))

        asyncio.run(_go())
        return path.exists() and path.stat().st_size > 1000
    except Exception as e:
        print(f"[warn] voiceover failed ({e}); this slide will be silent",
              file=sys.stderr)
        return False


def make_clip(img, audio, seconds, out):
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", "30",
           "-i", str(img)]
    if audio:
        cmd += ["-i", str(audio), "-af", "apad"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono"]
    cmd += ["-t", f"{seconds:.2f}", "-vf", "scale=1080:1920,format=yuv420p",
            "-r", "30", "-c:v", "libx264", "-preset", "veryfast",
            "-c:a", "aac", "-ar", "24000", "-ac", "1", str(out)]
    run(cmd)


def render(slug):
    out_dir = ROOT / "output" / slug
    script = json.loads((out_dir / "video_script.json").read_text(encoding="utf-8"))
    brand = "Humpy Calculator"
    tmp = out_dir / "_tmp"
    tmp.mkdir(exist_ok=True)

    slides = script["slides"]
    clips = []
    for i, s in enumerate(slides):
        img = tmp / f"slide_{i:02d}.png"
        draw_slide(s, i, len(slides), brand, img)

        mp3 = tmp / f"voice_{i:02d}.mp3"
        has_voice = synth(s["voice"], mp3, script.get("voice", "en-US-AriaNeural"))
        if has_voice:
            seconds = audio_seconds(mp3) + 0.6
        else:
            seconds = max(3.5, len(s["voice"].split()) * 0.45)
        clip = tmp / f"clip_{i:02d}.mp4"
        make_clip(img, mp3 if has_voice else None, seconds, clip)
        clips.append(clip)

    listing = tmp / "clips.txt"
    listing.write_text("".join(f"file '{c.resolve()}'\n" for c in clips),
                       encoding="utf-8")
    final = out_dir / "video.mp4"
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(final)])

    # keep the slide pictures (handy as Facebook image posts), drop the rest
    pics = out_dir / "slides"
    pics.mkdir(exist_ok=True)
    for p in tmp.glob("slide_*.png"):
        p.replace(pics / p.name)
    for p in tmp.iterdir():
        p.unlink()
    tmp.rmdir()
    return final


def main():
    ap = argparse.ArgumentParser(description="Render videos from video_script.json files")
    ap.add_argument("--calculator", default="",
                    help="render just this slug (e.g. gpa)")
    ap.add_argument("--limit", type=int, default=0,
                    help="max videos to render this run (0 = all in output/_index.json)")
    args = ap.parse_args()

    if args.calculator:
        slugs = [args.calculator]
    else:
        index = ROOT / "output" / "_index.json"
        if not index.exists():
            sys.exit("Run generate_all_content.py first (output/_index.json is missing).")
        slugs = json.loads(index.read_text(encoding="utf-8"))
        if args.limit > 0:
            slugs = slugs[:args.limit]

    failed = []
    for n, slug in enumerate(slugs, 1):
        try:
            final = render(slug)
            print(f"[ok] ({n}/{len(slugs)}) {slug} -> {final.name}")
        except Exception as e:  # one broken video must not stop the others
            failed.append(slug)
            print(f"[error] {slug}: {e}", file=sys.stderr)
    if failed:
        print(f"[warn] failed: {', '.join(failed)}", file=sys.stderr)
        sys.exit(1 if len(failed) == len(slugs) else 0)


if __name__ == "__main__":
    main()
