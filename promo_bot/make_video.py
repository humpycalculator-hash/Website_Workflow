"""Humpy Calculator promo bot - Step 2: animated explainer videos.

Reads output/<slug>/video_script.json (made by generate_all_content.py) and
renders, for each calculator:
    video_short.mp4   about 15-25 seconds: hook, formula, example + answer, call to action
    video_long.mp4    about 35-50 seconds: adds step-by-step working and a tip
    thumbnail.png     a still frame showing the answer

Look: 9:16 (1080x1920), each formula / input / step slides in one at a time,
the voice says each one as it appears, captions highlight the spoken word,
a progress bar runs along the top. Colours change per category.

How it stays fast: instead of drawing every frame, it draws a frame only when
something changes (an animation step, a new caption word, the progress bar)
and tells ffmpeg how long to hold each one.

Voice: edge-tts (free, unofficial). If it is not available, the video is
still made, silent, with the same animation and captions.
"""
import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
W, H = 1080, 1920
FPS = 24
SS = 2                      # sprites are drawn 2x larger, then shrunk (smooth edges)
BW = 900                    # block width
LEFT = 90
CONTENT_TOP, CONTENT_BOTTOM = 540, 1380
ANIM = 0.45                 # seconds for each slide-in

BOLD_FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
              "/Library/Fonts/Arial Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"]
REG_FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
             "/usr/share/fonts/dejavu/DejaVuSans.ttf",
             "/Library/Fonts/Arial.ttf", "C:/Windows/Fonts/arial.ttf"]

WHITE, SOFT, DARK = (255, 255, 255), (205, 214, 238), (24, 26, 56)
PALETTES = {
    "math":       dict(top=(18, 24, 72),  bottom=(54, 22, 106), accent=(255, 214, 64),  label="Math",
                       symbols=["π", "Σ", "√", "∞", "÷", "×"]),
    "physics":    dict(top=(8, 32, 72),   bottom=(14, 72, 112), accent=(70, 214, 255),  label="Physics",
                       symbols=["F", "Ω", "λ", "v", "E", "m"]),
    "chemistry":  dict(top=(8, 52, 52),   bottom=(22, 28, 84),  accent=(120, 236, 160), label="Chemistry",
                       symbols=["pH", "mol", "H₂O", "Na", "Cl", "M"]),
    "finance":    dict(top=(10, 44, 48),  bottom=(8, 24, 62),   accent=(255, 168, 76),  label="Finance",
                       symbols=["%", "+", "÷", "×", "Rs", "="]),
    "health":     dict(top=(54, 18, 62),  bottom=(22, 22, 80),  accent=(255, 124, 168), label="Health",
                       symbols=["BMI", "kg", "+", "♥", "cm", "%"]),
    "conversion": dict(top=(20, 22, 80),  bottom=(36, 18, 100), accent=(196, 166, 255), label="Converters",
                       symbols=["km", "kg", "°C", "L", "GB", "m²"]),
}


# --------------------------------------------------------------- text tools
@lru_cache(maxsize=None)
def font(size, bold=True):
    for p in (BOLD_FONTS if bold else REG_FONTS):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


_scratch = ImageDraw.Draw(Image.new("RGB", (4, 4)))


def wrap(text, fnt, max_w):
    rows, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if _scratch.textlength(trial, font=fnt) <= max_w:
            cur = trial
        else:
            if cur:
                rows.append(cur)
            cur = word
    if cur:
        rows.append(cur)
    return rows or [""]


def prep(lines, max_w, start, minimum, max_rows, bold=True):
    """Pick the biggest font size where the text fits. Prefer one row per line."""
    start, minimum = max(int(start), 30), max(int(minimum), 24)
    for single in (True, False):
        low = int(start * 0.72) if single else minimum
        for size in range(start, low - 1, -2):
            f = font(size * SS, bold)
            rows = []
            for i, ln in enumerate(lines):
                for k, part in enumerate(wrap(ln, f, max_w * SS)):
                    rows.append((part, i, k == 0))
            if single and len(rows) != len(lines):
                continue
            if len(rows) <= max_rows:
                return size, rows
    f = font(minimum * SS, bold)
    rows = []
    for i, ln in enumerate(lines):
        for k, part in enumerate(wrap(ln, f, max_w * SS)):
            rows.append((part, i, k == 0))
    return minimum, rows


def row_h(size):
    return int(size * 1.3)


def canvas(w, h):
    return Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))


def finish(cv, w, h):
    return cv.resize((w, h), Image.LANCZOS)


def s(v):
    return int(v * SS)


# ------------------------------------------------------------------ blocks
def block_sprite(style, lines, pal, scale=1.0, num=1):
    """Return an RGBA picture of one block (hook, formula, input, step, ...)."""
    acc = pal["accent"]
    card = (255, 255, 255, 30)

    if style == "hook":
        size, rows = prep(lines, BW - 20, 84 * scale, 46, 4)
        h = len(rows) * row_h(size) + 60
        cv = canvas(BW, h)
        d = ImageDraw.Draw(cv)
        y = 10
        for text, _, _ in rows:
            d.text((s(BW / 2), s(y)), text, font=font(size * SS), fill=WHITE, anchor="ma")
            y += row_h(size)
        d.rounded_rectangle([s(BW / 2 - 70), s(y + 14), s(BW / 2 + 70), s(y + 24)],
                            radius=s(5), fill=acc)
        return finish(cv, BW, h)

    if style == "formula":
        pad = 40
        size, rows = prep(lines, BW - 2 * pad, 66 * scale, 36, 6)
        h = len(rows) * row_h(size) + 2 * pad
        cv = canvas(BW, h)
        d = ImageDraw.Draw(cv)
        d.rounded_rectangle([0, 0, s(BW) - 1, s(h) - 1], radius=s(36), fill=card,
                            outline=acc + (255,), width=s(4))
        y = pad
        for text, _, _ in rows:
            d.text((s(BW / 2), s(y)), text, font=font(size * SS), fill=acc, anchor="ma")
            y += row_h(size)
        return finish(cv, BW, h)

    if style == "input":
        pad, indent = 36, 44
        size, rows = prep(lines, BW - 2 * pad - indent, 50 * scale, 32, 8)
        h = len(rows) * row_h(size) + 2 * pad
        cv = canvas(BW, h)
        d = ImageDraw.Draw(cv)
        d.rounded_rectangle([0, 0, s(BW) - 1, s(h) - 1], radius=s(32), fill=card)
        y = pad
        for text, _, first in rows:
            if first:
                cy = y + row_h(size) / 2
                d.ellipse([s(pad), s(cy - 9), s(pad + 18), s(cy + 9)], fill=acc)
            d.text((s(pad + indent), s(y)), text, font=font(size * SS), fill=WHITE)
            y += row_h(size)
        return finish(cv, BW, h)

    if style == "step":
        pad, badge = 36, 76
        size, rows = prep(lines, BW - 2 * pad - badge - 24, 50 * scale, 32, 5)
        text_h = len(rows) * row_h(size)
        h = max(text_h, badge) + 2 * pad
        cv = canvas(BW, h)
        d = ImageDraw.Draw(cv)
        d.rounded_rectangle([0, 0, s(BW) - 1, s(h) - 1], radius=s(32), fill=card)
        cy = h / 2
        d.ellipse([s(pad), s(cy - badge / 2), s(pad + badge), s(cy + badge / 2)], fill=acc)
        d.text((s(pad + badge / 2), s(cy)), str(num), font=font(s(40)), fill=DARK, anchor="mm")
        y = cy - text_h / 2
        for text, _, _ in rows:
            d.text((s(pad + badge + 24), s(y)), text, font=font(size * SS), fill=WHITE)
            y += row_h(size)
        return finish(cv, BW, h)

    if style == "answer":
        pad = 48
        size, rows = prep(lines, BW - 2 * pad, 76 * scale, 38, 5)
        h = len(rows) * row_h(size) + 2 * pad
        cv = canvas(BW, h)
        d = ImageDraw.Draw(cv)
        d.rounded_rectangle([0, 0, s(BW) - 1, s(h) - 1], radius=s(44), fill=acc + (255,))
        y = pad
        for text, _, _ in rows:
            d.text((s(BW / 2), s(y)), text, font=font(size * SS), fill=DARK, anchor="ma")
            y += row_h(size)
        return finish(cv, BW, h)

    if style == "tip":
        pad = 40
        size, rows = prep(lines, BW - 2 * pad - 24, 48 * scale, 32, 7, bold=False)
        h = len(rows) * row_h(size) + 2 * pad
        cv = canvas(BW, h)
        d = ImageDraw.Draw(cv)
        d.rounded_rectangle([0, 0, s(BW) - 1, s(h) - 1], radius=s(32), fill=card)
        d.rounded_rectangle([s(pad / 2), s(pad / 2), s(pad / 2 + 10), s(h - pad / 2)],
                            radius=s(5), fill=acc)
        y = pad
        for text, _, _ in rows:
            d.text((s(pad + 24), s(y)), text, font=font(size * SS, False), fill=WHITE)
            y += row_h(size)
        return finish(cv, BW, h)

    if style == "cta":
        l0 = lines[0]
        l1 = lines[1] if len(lines) > 1 else ""
        l2 = lines[2] if len(lines) > 2 else ""
        s0, r0 = prep([l0], BW - 120, 58 * scale, 34, 2)
        s1, r1 = prep([l1], BW - 40, 44 * scale, 30, 2, bold=False) if l1 else (30, [])
        s2, r2 = prep([l2], BW - 40, 56 * scale, 34, 1) if l2 else (30, [])
        pill_h = len(r0) * row_h(s0) + 70
        h = pill_h + 40 + len(r1) * row_h(s1) + 24 + len(r2) * row_h(s2) + 10
        cv = canvas(BW, h)
        d = ImageDraw.Draw(cv)
        d.rounded_rectangle([s(30), 0, s(BW - 30), s(pill_h)], radius=s(pill_h / 2), fill=acc + (255,))
        y = 35
        for text, _, _ in r0:
            d.text((s(BW / 2), s(y)), text, font=font(s0 * SS), fill=DARK, anchor="ma")
            y += row_h(s0)
        y = pill_h + 40
        for text, _, _ in r1:
            d.text((s(BW / 2), s(y)), text, font=font(s1 * SS, False), fill=SOFT, anchor="ma")
            y += row_h(s1)
        y += 24
        for text, _, _ in r2:
            d.text((s(BW / 2), s(y)), text, font=font(s2 * SS), fill=WHITE, anchor="ma")
            y += row_h(s2)
        return finish(cv, BW, h)

    raise ValueError(f"unknown block style: {style}")


def title_sprite(text, pal):
    size, rows = prep([text], BW, 88, 50, 2)
    h = len(rows) * row_h(size) + 10
    cv = canvas(BW, h)
    d = ImageDraw.Draw(cv)
    y = 0
    for t, _, _ in rows:
        d.text((0, s(y)), t, font=font(size * SS), fill=pal["accent"])
        y += row_h(size)
    return finish(cv, BW, h)


def layout_scene(scene, pal):
    """Build every block of a scene and position the stack in the content area."""
    avail = CONTENT_BOTTOM - CONTENT_TOP
    gap = 30
    for scale in (1.0, 0.88, 0.76, 0.66, 0.56):
        sprites, n = [], 0
        for b in scene["beats"]:
            if b["style"] == "step":
                n += 1
            sprites.append(block_sprite(b["style"], b["lines"], pal, scale, num=n))
        total = sum(sp.height for sp in sprites) + gap * (len(sprites) - 1)
        if total <= avail:
            break
    y = CONTENT_TOP + (avail - total) / 2
    placed = []
    for sp in sprites:
        placed.append((sp, int(y)))
        y += sp.height + gap
    return placed


# ---------------------------------------------------------- static backdrop
def make_backdrop(pal):
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    top, bot = pal["top"], pal["bottom"]
    for y in range(H):
        t = y / (H - 1)
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    # faint decorative symbols
    deco = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(deco)
    spots = [(70, 1250, 190), (700, 1180, 150), (330, 1440, 120), (820, 1560, 210),
             (60, 1590, 160), (560, 1300, 110)]
    for (x, y, size), sym in zip(spots, pal["symbols"]):
        dd.text((x, y), sym, font=font(size), fill=(255, 255, 255, 16))
    dd.text((780, 330), pal["symbols"][0], font=font(300), fill=(255, 255, 255, 14))
    img.paste(deco, (0, 0), deco)

    # header: brand + category chip
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.ellipse([LEFT, 98, LEFT + 26, 124], fill=pal["accent"] + (255,))
    ld.text((LEFT + 42, 82), "Humpy Calculator", font=font(44), fill=SOFT + (255,))
    label = pal["label"]
    tw = int(_scratch.textlength(label, font=font(36)))
    ld.rounded_rectangle([W - LEFT - tw - 44, 84, W - LEFT, 140], radius=28,
                         fill=(255, 255, 255, 36))
    ld.text((W - LEFT - tw - 22, 112), label, font=font(36), fill=WHITE + (255,), anchor="lm")
    # footer pill
    ld.rounded_rectangle([LEFT, 1712, W - LEFT, 1800], radius=44, fill=pal["accent"] + (255,))
    ld.text((W // 2, 1756), "humpycalculator.com", font=font(46), fill=DARK + (255,), anchor="mm")
    img.paste(layer, (0, 0), layer)
    return img


# ------------------------------------------------------------ audio / TTS
def run(cmd):
    subprocess.run(cmd, check=True)


def audio_seconds(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
         "default=nw=1:nk=1", str(path)], capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def synth(text, path, voice, rate):
    """Returns None on failure, else a list of (start, duration, word) timings (may be empty)."""
    try:
        import edge_tts
    except ImportError:
        return None

    async def with_words():
        try:
            comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
        except TypeError:
            comm = edge_tts.Communicate(text, voice, rate=rate)
        words = []
        with open(path, "wb") as f:
            async for ch in comm.stream():
                if ch["type"] == "audio":
                    f.write(ch["data"])
                elif ch["type"] == "WordBoundary":
                    words.append((ch["offset"] / 1e7, ch["duration"] / 1e7, ch["text"]))
        return words

    try:
        words = asyncio.run(with_words())
        if path.exists() and path.stat().st_size > 1000:
            return words
    except Exception:
        pass
    try:
        asyncio.run(edge_tts.Communicate(text, voice, rate=rate).save(str(path)))
        if path.exists() and path.stat().st_size > 1000:
            return []
    except Exception as e:
        print(f"[warn] voiceover failed ({e}); using silence", file=sys.stderr)
    return None


class Voice:
    """Makes (and caches) one WAV per spoken line, and reports how long it is."""

    def __init__(self, workdir, voice, rate):
        self.dir = workdir
        self.voice, self.rate = voice, rate
        self.cache = {}

    def get(self, text):
        if text in self.cache:
            return self.cache[text]
        key = hashlib.sha1(f"{self.voice}|{self.rate}|{text}".encode()).hexdigest()[:12]
        mp3, wav = self.dir / f"v_{key}.mp3", self.dir / f"v_{key}.wav"
        timings = synth(text, mp3, self.voice, self.rate)
        if timings is None:
            res = dict(wav=None, length=max(1.2, len(text.split()) * 0.38), words=[])
        else:
            run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-ar", "24000",
                 "-ac", "1", str(wav)])
            res = dict(wav=wav, length=audio_seconds(wav), words=timings)
        self.cache[text] = res
        return res


# ------------------------------------------------------------ the timeline
LEAD, TITLE_PAD, GAP, TAIL, END_HOLD, FADE = 0.3, 0.55, 0.25, 0.35, 0.9, 0.3
VOICE_DELAY = 0.1


def ease(p):
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


def chunk_words(words, fnt):
    """Group words into caption chunks that fit on one line."""
    chunks, cur = [], []
    for w in words:
        trial = " ".join(cur + [w])
        if cur and (len(cur) >= 5 or _scratch.textlength(trial, font=fnt) > 860):
            chunks.append(cur)
            cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    return chunks


def word_times(say, voice_start, info):
    """Start time for each spoken word. Uses real timings if they match, else estimates."""
    words = say.split()
    real = info["words"]
    if real and len(real) == len(words):
        return [voice_start + r[0] for r in real]
    weights = [len(w) + 1.5 for w in words]
    total, acc, out = sum(weights), 0.0, []
    for wt in weights:
        out.append(voice_start + info["length"] * acc / total)
        acc += wt
    return out


class Video:
    def __init__(self, scenes_spec, category, voice):
        self.pal = PALETTES.get(category, PALETTES["math"])
        self.backdrop = make_backdrop(self.pal)
        self.cap_font = font(54)
        self.cap_cache = {}
        self.scenes, self.audio, self.captions = [], [], []

        t = LEAD
        self.audio.append(("sil", LEAD))
        for si, spec in enumerate(scenes_spec):
            last = si == len(scenes_spec) - 1
            start = t
            t += TITLE_PAD
            self.audio.append(("sil", TITLE_PAD))
            placed = layout_scene(spec, self.pal)
            blocks = []
            for (sprite, y), beat in zip(placed, spec["beats"]):
                info = voice.get(beat["say"])
                b_start = t
                v_start = b_start + VOICE_DELAY
                blocks.append(dict(sprite=sprite, y=y, start=b_start, style=beat["style"]))
                self.audio += [("sil", VOICE_DELAY), ("wav", info["wav"], info["length"]),
                               ("sil", GAP)]
                self._add_captions(beat["say"], v_start, info)
                t = b_start + VOICE_DELAY + info["length"] + GAP
            tail = END_HOLD if last else TAIL
            self.audio.append(("sil", tail))
            t += tail
            self.scenes.append(dict(start=start, end=t, blocks=blocks,
                                    title=title_sprite(spec["title"], self.pal),
                                    fade=None if last else t - FADE))
        self.T = t

    # captions ---------------------------------------------------------
    def _add_captions(self, say, v_start, info):
        words = say.split()
        if not words:
            return
        starts = word_times(say, v_start, info)
        chunks = chunk_words(words, self.cap_font)
        end_all = v_start + info["length"] + 0.12
        i = 0
        for chunk in chunks:
            for k in range(len(chunk)):
                t0 = starts[i]
                t1 = starts[i + 1] if i + 1 < len(words) else end_all
                self.captions.append((t0, t1, tuple(chunk), k))
                i += 1

    def _caption_sprite(self, chunk, active):
        key = (chunk, active)
        if key in self.cap_cache:
            return self.cap_cache[key]
        f = font(54 * SS)
        space = _scratch.textlength(" ", font=f)
        widths = [_scratch.textlength(w, font=f) for w in chunk]
        total = sum(widths) + space * (len(chunk) - 1)
        pad = 34 * SS
        w, h = int(total + 2 * pad), 54 * SS + 2 * 24 * SS
        cv = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(cv)
        d.rounded_rectangle([0, 0, w - 1, h - 1], radius=h // 2, fill=(0, 0, 0, 150))
        x = pad
        for i, word in enumerate(chunk):
            d.text((x, 24 * SS), word, font=f,
                   fill=self.pal["accent"] if i == active else WHITE)
            x += widths[i] + space
        sprite = cv.resize((w // SS, h // SS), Image.LANCZOS)
        self.cap_cache[key] = sprite
        return sprite

    # frames -----------------------------------------------------------
    @staticmethod
    def _paste(im, sprite, x, y, alpha):
        if alpha <= 0.004:
            return
        a = sprite.getchannel("A")
        if alpha < 0.996:
            a = a.point(lambda v, k=alpha: int(v * k))
        im.paste(sprite, (x, y), a)

    def frame_at(self, t, captions=True):
        im = self.backdrop.copy()
        d = ImageDraw.Draw(im)
        p = min(1.0, t / self.T)
        d.rounded_rectangle([LEFT, 200, W - LEFT, 208], radius=4, fill=(70, 78, 120))
        if p > 0.004:
            d.rounded_rectangle([LEFT, 200, LEFT + int(BW * p), 208], radius=4, fill=self.pal["accent"])

        scene = next((sc for sc in self.scenes if sc["start"] <= t < sc["end"]), self.scenes[-1])
        fade = 1.0
        if scene["fade"] is not None and t > scene["fade"]:
            fade = 1 - (t - scene["fade"]) / FADE
        fade = max(0.0, min(1.0, fade))

        k = ease((t - scene["start"]) / ANIM)
        self._paste(im, scene["title"], LEFT, int(250 + (1 - k) * 40), k * fade)
        for b in scene["blocks"]:
            k = ease((t - b["start"]) / ANIM)
            self._paste(im, b["sprite"], LEFT, int(b["y"] + (1 - k) * 60), k * fade)

        for t0, t1, chunk, active in (self.captions if captions else []):
            if t0 <= t < t1:
                sp = self._caption_sprite(chunk, active)
                self._paste(im, sp, (W - sp.width) // 2, 1500, 1.0)
                break
        return im

    def event_times(self):
        times = {0.0}

        def anim(t0):
            for i in range(int(ANIM * FPS) + 1):
                times.add(round(t0 + i / FPS, 4))
            times.add(round(t0 + ANIM, 4))

        for sc in self.scenes:
            anim(sc["start"])
            for b in sc["blocks"]:
                anim(b["start"])
            if sc["fade"] is not None:
                x = sc["fade"]
                while x < sc["end"]:
                    times.add(round(x, 4))
                    x += 1 / FPS
        for t0, t1, _, _ in self.captions:
            times.add(round(t0, 4))
            times.add(round(t1, 4))
        g = 0.0
        while g < self.T:
            times.add(round(g, 4))
            g += 0.5
        return sorted(x for x in times if 0 <= x < self.T - 0.001)

    def thumbnail(self, name):
        """Cover image: calculator name on top, the answer card in the middle."""
        im = self.backdrop.copy()
        self._paste(im, title_sprite(name, self.pal), LEFT, 300, 1.0)
        for sc in self.scenes:
            for b in sc["blocks"]:
                if b["style"] == "answer":
                    self._paste(im, b["sprite"], LEFT, 780, 1.0)
                    return im
        return im

    def answer_time(self):
        for sc in self.scenes:
            for b in sc["blocks"]:
                if b["style"] == "answer":
                    return b["start"] + ANIM + 0.3
        return self.T * 0.6


def build_audio(video, workdir):
    """Join voice lines and silences into one WAV exactly as long as the video."""
    merged = []
    for item in video.audio:
        if item[0] == "sil" or item[1] is None:
            dur = item[1] if item[0] == "sil" else item[2]
            if merged and merged[-1][0] == "sil":
                merged[-1] = ("sil", merged[-1][1] + dur)
            else:
                merged.append(("sil", dur))
        else:
            merged.append(("wav", item[1], item[2]))
    parts = []
    for n, item in enumerate(merged):
        if item[0] == "sil":
            out = workdir / f"sil_{n:03d}.wav"
            run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                 "anullsrc=r=24000:cl=mono", "-t", f"{item[1]:.3f}", "-c:a", "pcm_s16le", str(out)])
            parts.append(out)
        else:
            parts.append(item[1])
    lst = workdir / "audio.txt"
    lst.write_text("".join(f"file '{Path(p).resolve()}'\n" for p in parts), encoding="utf-8")
    out = workdir / "voice.wav"
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
         "-c", "copy", str(out)])
    return out


def render_version(slug, version, script, out_dir):
    work = out_dir / f"_tmp_{version}"
    work.mkdir(exist_ok=True)
    try:
        voice = Voice(work, script.get("voice", "en-US-AriaNeural"), script.get("rate", "-4%"))
        video = Video(script["versions"][version], script.get("category", "math"), voice)
        times = video.event_times()

        lines = []
        for i, t in enumerate(times):
            nxt = times[i + 1] if i + 1 < len(times) else video.T
            frame = work / f"f_{i:05d}.png"
            video.frame_at(t).save(frame, compress_level=1)
            lines.append((frame.name, max(nxt - t, 1 / 240)))
        listing = work / "frames.txt"
        body = "".join(f"file '{n}'\nduration {d:.4f}\n" for n, d in lines)
        body += f"file '{lines[-1][0]}'\n"
        listing.write_text(body, encoding="utf-8")

        wav = build_audio(video, work)
        final = out_dir / f"video_{version}.mp4"
        run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
             "-i", str(wav), "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "20",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-t", f"{video.T:.3f}",
             "-movflags", "+faststart", str(final)])
        if version == "long" or not (out_dir / "thumbnail.png").exists():
            video.thumbnail(script.get("title", slug)).save(out_dir / "thumbnail.png")
        return final, video.T, len(times)
    finally:
        for p in work.glob("*"):
            p.unlink()
        work.rmdir()


def render(slug, versions):
    out_dir = ROOT / "output" / slug
    script = json.loads((out_dir / "video_script.json").read_text(encoding="utf-8"))
    if "versions" not in script:
        raise ValueError("video_script.json is the old format. Run generate_all_content.py again.")
    done = []
    for v in versions:
        final, dur, frames = render_version(slug, v, script, out_dir)
        done.append(f"{v} {dur:.0f}s")
    return ", ".join(done)


def main():
    ap = argparse.ArgumentParser(description="Render animated videos from video_script.json files")
    ap.add_argument("--calculator", default="", help="render just this slug (e.g. gpa)")
    ap.add_argument("--limit", type=int, default=0,
                    help="max calculators to render this run (0 = all in output/_index.json)")
    ap.add_argument("--start", type=int, default=0,
                    help="skip this many calculators first (use it to continue where the last run stopped)")
    ap.add_argument("--version", default="both", choices=["short", "long", "both"])
    args = ap.parse_args()
    versions = ["short", "long"] if args.version == "both" else [args.version]

    if args.calculator:
        slugs = [args.calculator]
    else:
        index = ROOT / "output" / "_index.json"
        if not index.exists():
            sys.exit("Run generate_all_content.py first (output/_index.json is missing).")
        slugs = json.loads(index.read_text(encoding="utf-8"))
        slugs = slugs[args.start:]
        if args.limit > 0:
            slugs = slugs[:args.limit]

    failed = []
    for n, slug in enumerate(slugs, 1):
        try:
            info = render(slug, versions)
            print(f"[ok] ({n}/{len(slugs)}) {slug}: {info}", flush=True)
        except Exception as e:  # one broken video must not stop the others
            failed.append(slug)
            print(f"[error] {slug}: {e}", file=sys.stderr, flush=True)
    if failed:
        print(f"[warn] failed: {', '.join(failed)}", file=sys.stderr)
        sys.exit(1 if len(failed) == len(slugs) else 0)


if __name__ == "__main__":
    main()
