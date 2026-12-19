"""
Humpy Calculator - 2D cartoon ad maker (flat colours, thick outlines, classic TV-cartoon look).

Story: a boy struggles with a math book, throws it, it bonks him on the head, Jolly the
robot zooms in, tells him to visit humpycalculator.com and explains the features,
the boy solves his problem on the site, end card with the web address.

Run (one time:  python -m pip install numpy):
    python humpy_cartoon_ad.py --stills 2,12.5,31.5 --scale 0.5     # quick look, a few seconds
    python humpy_cartoon_ad.py --scale 0.5 --fps 15                  # fast preview video
    python humpy_cartoon_ad.py                                       # final 1080x1920, 30 fps, 55 s

Result: output/humpy_cartoon_ad.mp4
Needs: Python, ffmpeg, numpy, edge-tts (voices), playwright + chromium (drawing; already set up).

Your brand: put  logo.png (or logo.svg / logo.jpg)  next to this script, and your site's font
files (.ttf / .otf / .woff2) in a folder called  fonts  - they are picked up automatically.
  --font-family "Name"   the font's name (otherwise taken from the file name)
  --logo-has-name        the logo already contains the words "Humpy Calculator"
  --comic-bubbles        keep the comic font inside the speech bubbles
"""
import math
import os

W, H = 1080, 1920
INK = "#1c1a3a"
SW = 8
DEFAULT_STACK = "'Comic Sans MS','Chalkboard SE','Comic Neue','Trebuchet MS','DejaVu Sans',sans-serif"
FONT = DEFAULT_STACK
FONT_CSS = ""            # @font-face rules (used by the Chromium renderer)
FONT_FAMILY = None
LOGO = None              # {"uri": data-uri, "w": px, "h": px}
LOGO_HAS_NAME = False    # the logo file already contains the words "Humpy Calculator"
COMIC_BUBBLES = False    # keep the comic font for speech bubbles even when a site font is set
CAPTIONS = False         # burn the spoken words in as subtitles


# ----------------------------------------------------------------- tiny helpers
def n(v):
    return ("%.1f" % v).rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def lerp(a, b, k):
    return a + (b - a) * k


def smooth(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def out_back(x, s=1.9):
    x = clamp(x) - 1
    return 1 + x * x * ((s + 1) * x + s)


def spring(t, freq=9.0, decay=5.0):
    """1 -> 0 damped wobble (t seconds since the hit)"""
    if t < 0:
        return 0.0
    return math.exp(-decay * t) * math.cos(freq * t)


def ramp(t, t0, t1):
    return clamp((t - t0) / (t1 - t0)) if t1 != t0 else (1.0 if t >= t0 else 0.0)


def kf(t, keys, ease=smooth):
    """keys = [(time, value), ...]; value is a float or a tuple of floats"""
    if t <= keys[0][0]:
        return keys[0][1]
    if t >= keys[-1][0]:
        return keys[-1][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t0 <= t <= t1:
            k = ease((t - t0) / (t1 - t0)) if t1 > t0 else 1.0
            if isinstance(v0, (tuple, list)):
                return tuple(lerp(a, b, k) for a, b in zip(v0, v1))
            return lerp(v0, v1, k)
    return keys[-1][1]


def tf(x=0, y=0, rot=0, sx=1, sy=None):
    sy = sx if sy is None else sy
    return "translate(%s %s) rotate(%s) scale(%s %s)" % (n(float(x)), n(float(y)), n(float(rot)), n(float(sx)), n(float(sy)))


def grp(inner, x=0, y=0, rot=0, sx=1, sy=None, op=1.0, extra=""):
    o = "" if op >= 0.999 else ' opacity="%s"' % n(float(op))
    return '<g transform="%s"%s%s>%s</g>' % (tf(x, y, rot, sx, sy), o, extra, inner)


def ell(cx, cy, rx, ry, fill, sw=SW, stroke=INK, extra=""):
    return '<ellipse cx="%s" cy="%s" rx="%s" ry="%s" fill="%s" stroke="%s" stroke-width="%s"%s/>' % (
        n(float(cx)), n(float(cy)), n(float(rx)), n(float(ry)), fill, stroke, sw, extra)


def circ(cx, cy, r, fill, sw=SW, stroke=INK, extra=""):
    return ell(cx, cy, r, r, fill, sw, stroke, extra)


def rect(x, y, w, h, fill, rx=0, sw=SW, stroke=INK, extra=""):
    return '<rect x="%s" y="%s" width="%s" height="%s" rx="%s" fill="%s" stroke="%s" stroke-width="%s"%s/>' % (
        n(float(x)), n(float(y)), n(float(w)), n(float(h)), n(float(rx)), fill, stroke, sw, extra)


def path(d, fill="none", sw=SW, stroke=INK, extra=""):
    return '<path d="%s" fill="%s" stroke="%s" stroke-width="%s" stroke-linecap="round" stroke-linejoin="round"%s/>' % (
        d, fill, stroke, sw, extra)


def poly(points, fill, sw=SW, stroke=INK):
    return path("M" + " L".join("%s %s" % (n(float(x)), n(float(y))) for x, y in points) + " Z", fill, sw, stroke)


def label(x, y, s, size, fill="#ffffff", anchor="middle", stroke=INK, sw=0, weight="bold", extra="", family=None):
    st = ' stroke="%s" stroke-width="%s" paint-order="stroke"' % (stroke, sw) if sw else ""
    s = s.replace("&", "&amp;").replace("<", "&lt;")
    return ('<text x="%s" y="%s" font-family="%s" font-size="%s" font-weight="%s" fill="%s" text-anchor="%s"%s%s>%s</text>'
            % (n(float(x)), n(float(y)), family or FONT, n(float(size)), weight, fill, anchor, st, extra, s))


def limb(points, width, color, hand=None):
    """thick outlined arm along points; hand = (colour, radius) draws a round hand at the end"""
    d = "M" + " L".join("%s %s" % (n(float(x)), n(float(y))) for x, y in points)
    out = ('<path d="%s" fill="none" stroke="%s" stroke-width="%s" stroke-linecap="round" stroke-linejoin="round"/>' % (d, INK, width + 2 * SW))
    out += ('<path d="%s" fill="none" stroke="%s" stroke-width="%s" stroke-linecap="round" stroke-linejoin="round"/>' % (d, color, width))
    if hand:
        hx, hy = points[-1]
        out += circ(hx, hy, hand[1], hand[0])
    return out


# ============================================================ BRAND (your site's font + logo)
import base64
import re
import struct

_FONT_FORMATS = {".ttf": "truetype", ".otf": "opentype", ".woff": "woff", ".woff2": "woff2"}


def set_font(family, files=None):
    """use your site's font. `files` = font files to embed (one file, or regular,bold)."""
    global FONT, FONT_CSS, FONT_FAMILY
    FONT_FAMILY = family
    FONT = "'%s',%s" % (family, DEFAULT_STACK)
    css = []
    files = [f for f in (files or []) if f]
    for i, f in enumerate(files):
        ext = os.path.splitext(f)[1].lower()
        data = base64.b64encode(open(f, "rb").read()).decode("ascii")
        if len(files) == 1:
            weight = "100 900"
        else:
            weight = "400" if i == 0 else "700"
        css.append("@font-face{font-family:'%s';src:url(data:font/%s;base64,%s) format('%s');font-weight:%s;font-style:normal;}" % (
            family, ext.strip("."), data, _FONT_FORMATS.get(ext, "truetype"), weight))
    FONT_CSS = "".join(css)


def _img_size(data, ext):
    try:
        if ext == ".png":
            return struct.unpack(">II", data[16:24])
        if ext == ".svg":
            txt = data.decode("utf-8", "ignore")
            m = re.search(r'viewBox\s*=\s*"([^"]+)"', txt)
            if m:
                p = [float(v) for v in re.split(r"[ ,]+", m.group(1).strip())]
                return p[2], p[3]
            w = re.search(r'\swidth\s*=\s*"([\d.]+)', txt)
            h = re.search(r'\sheight\s*=\s*"([\d.]+)', txt)
            if w and h:
                return float(w.group(1)), float(h.group(1))
        if ext in (".jpg", ".jpeg"):
            i = 2
            while i < len(data) - 9:
                if data[i] != 0xFF:
                    i += 1
                    continue
                mk = data[i + 1]
                if 0xC0 <= mk <= 0xCF and mk not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    except Exception:
        pass
    return 1.0, 1.0


def set_logo(path, has_name=False):
    """use your real Humpy logo (png, jpg or svg)"""
    global LOGO, LOGO_HAS_NAME
    ext = os.path.splitext(path)[1].lower()
    data = open(path, "rb").read()
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml"}.get(ext)
    if mime is None:
        raise SystemExit("Logo must be .png, .jpg or .svg (convert .webp first): " + path)
    w, h = _img_size(data, ext)
    LOGO = {"uri": "data:%s;base64,%s" % (mime, base64.b64encode(data).decode("ascii")), "w": float(w), "h": float(h)}
    LOGO_HAS_NAME = bool(has_name)


def logo_fit(maxw, maxh):
    k = min(maxw / LOGO["w"], maxh / LOGO["h"])
    return LOGO["w"] * k, LOGO["h"] * k


def logo_image(cx, cy, maxw, maxh):
    """the logo centred at (cx, cy), scaled to fit inside maxw x maxh"""
    w, h = logo_fit(maxw, maxh)
    return '<image href="%s" x="%s" y="%s" width="%s" height="%s" preserveAspectRatio="xMidYMid meet"/>' % (
        LOGO["uri"], n(cx - w / 2), n(cy - h / 2), n(w), n(h))


# ============================================================ BACKGROUND (static)
def background():
    s = []
    s.append('<defs>'
             '<linearGradient id="wall" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffe3b8"/><stop offset="1" stop-color="#ffc98f"/></linearGradient>'
             '<linearGradient id="floor" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#b9763f"/><stop offset="1" stop-color="#8a4f26"/></linearGradient>'
             '<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#77d0ff"/><stop offset="1" stop-color="#d6f1ff"/></linearGradient>'
             '<radialGradient id="vig" cx="0.5" cy="0.5" r="0.75"><stop offset="0.6" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#2a1030" stop-opacity="0.35"/></radialGradient>'
             '</defs>')
    s.append('<rect width="1080" height="1560" fill="url(#wall)"/>')
    # wall stripes (cosy wallpaper)
    for i in range(0, 1080, 120):
        s.append('<rect x="%d" y="0" width="60" height="1560" fill="#ffffff" opacity="0.10"/>' % i)
    # skirting + floor
    s.append('<rect x="0" y="1500" width="1080" height="60" fill="#e8b06b" stroke="%s" stroke-width="6"/>' % INK)
    s.append('<rect x="0" y="1560" width="1080" height="360" fill="url(#floor)" stroke="%s" stroke-width="6"/>' % INK)
    for i, y in enumerate((1640, 1730, 1830)):
        s.append('<path d="M0 %d L1080 %d" stroke="%s" stroke-width="4" opacity="0.55"/>' % (y, y, INK))
    for x in range(-120, 1200, 210):
        s.append('<path d="M%d 1560 L%d 1920" stroke="%s" stroke-width="3" opacity="0.35"/>' % (x + 90, x - 120, INK))
    # window (top left)
    s.append(rect(70, 120, 300, 330, "url(#sky)", rx=14, sw=10))
    s.append(circ(280, 230, 42, "#ffd93b", sw=6))
    s.append(path("M95 360 q30 -50 80 -20 q30 -40 70 -5 q40 -10 55 30 z", "#ffffff", sw=5))
    s.append('<path d="M220 120 V450 M70 285 H370" stroke="%s" stroke-width="12"/>' % INK)
    s.append(rect(54, 440, 332, 30, "#c98b4d", rx=8, sw=8))
    # bookshelf (right)
    s.append(rect(640, 470, 370, 20, "#c98b4d", rx=6))
    cols = ["#e5484d", "#3b82f6", "#34c759", "#ffb400", "#8b5cf6", "#06b6d4", "#f97316"]
    x = 655
    for i in range(7):
        h = 90 + (i * 37) % 50
        s.append(rect(x, 470 - h, 40, h, cols[i % 7], rx=4, sw=6))
        x += 46
    s.append(circ(985, 425, 36, "#ffffff", sw=6))
    s.append(label(985, 440, "π", 44, INK))
    s.append(rect(640, 700, 370, 20, "#c98b4d", rx=6))
    for i in range(6):
        h = 80 + (i * 41) % 60
        s.append(rect(660 + i * 52, 700 - h, 44, h, cols[(i + 3) % 7], rx=4, sw=6))
    # poster
    s.append(rect(430, 150, 170, 220, "#ffffff", rx=10, sw=8))
    s.append(label(515, 235, "x² + y²", 38, INK))
    s.append(label(515, 290, "= z²", 44, "#e5484d"))
    s.append(path("M455 330 L575 330", sw=6))
    # rug
    s.append(ell(430, 1665, 360, 70, "#c0392b", sw=7))
    s.append(ell(430, 1665, 290, 50, "#e8604c", sw=0))
    s.append(ell(430, 1665, 210, 32, "#f6b042", sw=0))
    return "".join(s)


def vignette():
    return '<rect width="1080" height="1920" fill="url(#vig)"/>'


def clock(t, fast=0.0):
    """wall clock at (905,205): hands spin; fast=1 spins the hands crazily"""
    hour = 40 + t * (6 + 900 * fast)
    minute = 100 + t * (72 + 5400 * fast)
    s = circ(905, 205, 70, "#ffffff", sw=9)
    for i in range(12):
        a = math.radians(i * 30)
        s += '<path d="M%s %s L%s %s" stroke="%s" stroke-width="5"/>' % (
            n(905 + 58 * math.sin(a)), n(205 - 58 * math.cos(a)), n(905 + 48 * math.sin(a)), n(205 - 48 * math.cos(a)), INK)
    for ang, L, w in ((hour, 36, 10), (minute, 54, 7)):
        a = math.radians(ang)
        s += '<path d="M905 205 L%s %s" stroke="%s" stroke-width="%s" stroke-linecap="round"/>' % (
            n(905 + L * math.sin(a)), n(205 - L * math.cos(a)), INK, w)
    s += circ(905, 205, 9, "#e5484d", sw=4)
    return s


def floating_symbols(t):
    syms = ["π", "Σ", "√", "÷", "×", "∞", "=", "%"]
    out = []
    for i, ch in enumerate(syms * 2):
        x = (i * 173 + 60) % 1000 + 30
        y = 560 + ((i * 97) % 5) * 55 + 14 * math.sin(t * 0.9 + i)
        out.append(label(x, y, ch, 64 + (i % 3) * 14, "#ffffff", extra=' opacity="0.28" transform="rotate(%s %s %s)"' % (n(10 * math.sin(t * 0.7 + i)), n(x), n(y))))
    return "".join(out)


# ============================================================ THE BOY
SKIN = "#f2b98d"
SHIRT = "#e5484d"
JEANS = "#2f6fd6"
HAIR = "#2b1b17"
MOUTH_IN = "#8b1d2b"


def star(cx, cy, r, fill="#ffd93b"):
    pts = []
    for i in range(10):
        a = math.pi / 5 * i - math.pi / 2
        rr = r if i % 2 == 0 else r * 0.45
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return poly(pts, fill, sw=4)


def spiral(cx, cy, r, phase):
    pts = []
    for i in range(30):
        a = i * 0.45 + phase
        rr = r * (i / 29.0)
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return '<path d="M%s" fill="none" stroke="%s" stroke-width="5" stroke-linecap="round"/>' % (
        " L".join("%s %s" % (n(x), n(y)) for x, y in pts), INK)


def book(x, y, rot=0, sc=1.0):
    inner = rect(-125, -95, 250, 190, "#6a4cc7", rx=12)
    inner += rect(-125, -95, 26, 190, "#4b33a0", rx=8, sw=6)
    inner += rect(100, -85, 20, 170, "#ffffff", rx=4, sw=5)
    inner += rect(-70, -62, 150, 62, "#fff6d6", rx=10, sw=6)
    inner += label(5, -16, "MATH", 44, INK)
    inner += label(-45, 52, "x² ÷ 7", 30, "#ffd93b")
    inner += label(55, 74, "= ?", 34, "#ffffff")
    return grp(inner, x, y, rot, sc)


def draw_boy(S, with_book=True):
    ox, oy = S.get("dx", 0), S.get("dy", 0)
    sq = S.get("sq", 1.0)
    out = []
    # legs, shoes
    out.append(rect(-125, -45, 250, 75, JEANS, rx=34))
    out.append(rect(-108, 10, 84, 190, JEANS, rx=30))
    out.append(rect(24, 10, 84, 190, JEANS, rx=30))
    out.append(ell(-84, 208, 66, 30, "#ffffff"))
    out.append(ell(84, 208, 66, 30, "#ffffff"))
    out.append('<path d="M-146 214 H-24 M24 214 H146" stroke="%s" stroke-width="6"/>' % "#e5484d")
    # torso + stripe
    out.append(path("M-105 -285 Q-125 -150 -98 -25 L98 -25 Q125 -150 105 -285 Q0 -312 -105 -285 Z", SHIRT))
    out.append(path("M-114 -214 Q0 -186 114 -214 L110 -172 Q0 -144 -110 -172 Z", "#ffd93b", sw=5))
    out.append(rect(-30, -330, 60, 56, SKIN, rx=18, sw=6))
    # book held in front
    bk = S.get("book")
    if with_book and bk:
        out.append(book(*bk))
    # arms
    for key_, sx in (("arm_l", -1), ("arm_r", 1)):
        pts = S.get(key_) or [(sx * 105, -270), (sx * 165, -150), (sx * 118, -150)]
        out.append(limb(pts, 46, SHIRT, hand=(SKIN, 27)))
    # head
    hr = S.get("head_rot", 0)
    hy = S.get("head_dy", 0)
    h = []
    h.append(ell(-150, -130, 24, 34, SKIN))
    h.append(ell(150, -130, 24, 34, SKIN))
    h.append(ell(0, -140, 152, 142, SKIN))
    # eyes
    bulge = S.get("bulge", 0.0)
    blink = S.get("blink", 0.0)
    px, py = S.get("pupil", (0, 0))
    dizzy = S.get("dizzy")
    for sx in (-1, 1):
        ex, ey = sx * 58, -130
        es = 1 + 0.55 * bulge
        eyeg = ell(0, 0, 38, 48, "#ffffff")
        if dizzy is not None:
            eyeg += spiral(0, 0, 30, dizzy * sx)
        else:
            pr = 16 * (1 - 0.35 * bulge)
            eyeg += circ(px * (1 + bulge), py * (1 + bulge), pr, INK, sw=0)
            eyeg += circ(px * (1 + bulge) + 5, py * (1 + bulge) - 6, 5, "#ffffff", sw=0)
        h.append(grp(eyeg, ex, ey, 0, es, es * (1 - 0.92 * blink)))
    # brows
    idy, ody = S.get("brow", (0, 0))
    for sx in (-1, 1):
        h.append('<path d="M%s %s L%s %s" stroke="%s" stroke-width="13" stroke-linecap="round"/>' % (
            n(sx * 24.0), n(-205.0 + idy), n(sx * 104.0), n(-205.0 + ody), INK))
    h.append(path("M0 -112 q-16 26 2 30 q12 2 14 -8", sw=6))
    h.append(ell(-100, -72, 20, 12, "#ff8a8a", sw=0, extra=' opacity="0.55"'))
    h.append(ell(100, -72, 20, 12, "#ff8a8a", sw=0, extra=' opacity="0.55"'))
    # mouth
    m = S.get("mouth", "worry")
    op = S.get("open", 0.0)
    if m == "worry":
        h.append(path("M-36 -42 Q0 -76 36 -42", sw=7))
    elif m == "talk":
        ry = 8 + 36 * op
        h.append(ell(0, -52, 32, ry, MOUTH_IN, sw=6))
        h.append(ell(0, -52 + ry * 0.45, 17, ry * 0.4, "#f27a8a", sw=0))
    elif m == "O":
        h.append(ell(0, -48, 28, 40, MOUTH_IN, sw=6))
        h.append(ell(0, -34, 16, 14, "#f27a8a", sw=0))
    elif m == "smile":
        h.append(path("M-62 -76 Q0 4 62 -76 Z", MOUTH_IN, sw=7))
        h.append(path("M-52 -74 Q0 -52 52 -74 L48 -60 Q0 -40 -48 -60 Z", "#ffffff", sw=0))
    elif m == "grit":
        h.append(rect(-46, -78, 92, 40, "#ffffff", rx=10, sw=6))
        h.append('<path d="M-23 -78 V-38 M0 -78 V-38 M23 -78 V-38 M-46 -58 H46" stroke="%s" stroke-width="4"/>' % INK)
    elif m == "ouch":
        h.append(path("M-40 -60 Q0 -30 40 -60", sw=7))
    # hair on top
    h.append(path("M-157 -150 C-180 -300 -60 -338 0 -332 C70 -338 182 -292 157 -150 C142 -205 122 -214 102 -204 "
                  "L82 -236 L56 -200 L26 -240 L0 -200 L-30 -238 L-56 -198 L-86 -232 L-106 -200 C-130 -214 -146 -190 -157 -150 Z", HAIR))
    # sweat drops
    sw_ph = S.get("sweat")
    if sw_ph is not None:
        yy = -200 + 130 * sw_ph
        h.append(path("M150 %s q-18 26 0 36 q18 -10 0 -36 z" % n(yy), "#6ad7ff", sw=5, extra=' opacity="%s"' % n(1 - sw_ph * 0.6)))
    if S.get("tear"):
        tp = S["tear"]
        h.append(ell(-98, -78 + 70 * tp, 9, 15, "#6ad7ff", sw=4))
        h.append(ell(98, -78 + 70 * tp, 9, 15, "#6ad7ff", sw=4))
    out.append(grp("".join(h), 0, -300 + hy, hr))
    # dizzy stars circling over the head
    ph = S.get("stars")
    if ph is not None:
        for i in range(3):
            a = ph + i * 2.094
            out.append(star(130 * math.cos(a), -640 + hy + 34 * math.sin(a), 24 - 6 * math.sin(a)))
    sc_x = 1 / sq if sq else 1
    return grp("".join(out), ox, oy, S.get("rot", 0), sc_x, sq)


def chair():
    s = rect(-170, -400, 340, 360, "#b9772f", rx=26)
    for x in (-110, -37, 37, 110):
        s += '<path d="M%d -380 V-60" stroke="%s" stroke-width="6" opacity="0.55"/>' % (x, INK)
    s += rect(-200, -30, 400, 46, "#d79545", rx=16)
    s += rect(-170, 16, 38, 230, "#9a5f22", rx=10)
    s += rect(132, 16, 38, 230, "#9a5f22", rx=10)
    return s


# ============================================================ JOLLY THE ROBOT
TEAL = "#1fb3c8"
TEAL_D = "#14869a"
METAL = "#f3f6fb"
ORANGE = "#ffb02e"


def draw_jolly(S):
    ox, oy = S.get("dx", 0), S.get("dy", 0)
    sxq, syq = S.get("sq", (1.0, 1.0))
    flick = S.get("flame", 1.0)
    out = []
    # thruster flame
    fl = 70 + 55 * flick
    out.append(path("M-46 168 Q-60 %s 0 %s Q60 %s 46 168 Z" % (n(168 + fl * 0.6), n(168 + fl * 1.5), n(168 + fl * 0.6)), "#ff7a1a", sw=7))
    out.append(path("M-26 168 Q-34 %s 0 %s Q34 %s 26 168 Z" % (n(168 + fl * 0.45), n(168 + fl * 1.05), n(168 + fl * 0.45)), "#ffe45c", sw=0))
    out.append(rect(-60, 140, 120, 40, "#6b7a99", rx=12))
    # arms behind body? (drawn after body so hands overlap)
    # body
    out.append(rect(-118, -115, 236, 270, TEAL, rx=76))
    out.append(rect(-118, 60, 236, 22, TEAL_D, rx=0, sw=0, extra=' opacity="0.35"'))
    out.append(rect(-74, -66, 148, 132, "#13294d", rx=26, sw=7))
    scr = S.get("screen") or ["JOLLY"]
    ty = -20 - 14 * (len(scr) - 1)
    if LOGO and scr == ["JOLLY"]:
        out.append(logo_image(0, 0, 128, 104))
        scr = []
    for i, line in enumerate(scr):
        sz = S.get("ssz") or (34 if len(scr) == 1 else 26)
        out.append(label(0, ty + i * 38, line, sz, "#7dffb2" if i else "#6ad7ff"))
    for i, c in enumerate(("#ff5470", "#ffd93b", "#34c759")):
        out.append(circ(-44 + i * 44, 108, 13, c, sw=5))
    # arms
    for key_, sx in (("arm_l", -1), ("arm_r", 1)):
        pts = S.get(key_) or [(sx * 112, -50), (sx * 170, 20), (sx * 182, 105)]
        out.append(limb(pts, 40, TEAL, hand=(ORANGE, 31)))
    # head
    hr = S.get("head_rot", 0)
    hy = S.get("head_dy", 0)
    h = []
    ant = S.get("antenna", 0)
    ax = 40 * math.sin(math.radians(ant))
    h.append('<path d="M0 -150 Q%s -190 %s -230" stroke="%s" stroke-width="12" fill="none" stroke-linecap="round"/>' % (n(ax * 0.3), n(ax), INK))
    h.append(circ(ax, -246, 24, "#ff4d6d", sw=7))
    h.append(circ(ax - 7, -254, 7, "#ffffff", sw=0))
    h.append(circ(-148, -62, 30, ORANGE))
    h.append(circ(148, -62, 30, ORANGE))
    h.append(rect(-138, -150, 276, 206, METAL, rx=84))
    h.append(rect(-104, -128, 208, 128, "#dbe7f5", rx=60, sw=0))
    blink = S.get("blink", 0.0)
    ex, ey = S.get("look", (0, 0))
    big = S.get("eyebig", 0.0)
    for sx in (-1, 1):
        e = ell(0, 0, 40, 46, "#ffffff", sw=7) + circ(ex, ey, 19, "#0e2a52", sw=0) + circ(ex + 6, ey - 7, 6, "#ffffff", sw=0)
        h.append(grp(e, sx * 58, -62, 0, 1 + 0.4 * big, (1 + 0.4 * big) * (1 - 0.9 * blink)))
    h.append(ell(-96, -14, 17, 11, "#ff8fa3", sw=0, extra=' opacity="0.8"'))
    h.append(ell(96, -14, 17, 11, "#ff8fa3", sw=0, extra=' opacity="0.8"'))
    m = S.get("mouth", "smile")
    op = S.get("open", 0.0)
    if m == "smile":
        h.append(path("M-38 -10 Q0 28 38 -10", sw=7))
    elif m == "talk":
        ry = 6 + 28 * op
        h.append(path("M-40 -18 Q0 %s 40 -18 Q0 %s -40 -18 Z" % (n(-18 + ry * 1.6), n(-18 - 4)), MOUTH_IN, sw=6))
    elif m == "grin":
        h.append(path("M-46 -20 Q0 50 46 -20 Z", MOUTH_IN, sw=7))
        h.append(path("M-38 -18 Q0 0 38 -18 L34 -6 Q0 10 -34 -6 Z", "#ffffff", sw=0))
    elif m == "O":
        h.append(ell(0, 0, 20, 26, MOUTH_IN, sw=6))
    out.append(grp("".join(h), 0, -128 + hy, hr))
    return grp("".join(out), ox, oy, S.get("rot", 0), sxq, syq)


# ============================================================================
#                              STORY / TIMELINE
# ============================================================================
FPS = 30
DUR = 60.0
BPM = 120.0
BEAT = 60.0 / BPM
DROP = 16.0                      # the music drops when Jolly skids in

BOY_ROOT = (330, 1440)
JOLLY_HOME = (770, 1250)

# id, speaker, spoken text, bubble text (None = no bubble), earliest start, latest end
LINES = [
    ("b1", "boy", "Ugh! This math problem is impossible! x plus eighteen equals forty-two... how?!",
     "x + 18 = 42?!\nHow?!", 1.0, 6.4),
    ("b2", "boy", "I've been stuck for an hour! I give up!", "I give up!!", 6.8, 10.4),
    ("b3", "boy", "Owww... my head!", "Owww...\nmy head!", 13.2, 15.4),
    ("j1", "jolly", "Hi there! I'm Jolly! Stop struggling. Just visit Humpy Calculator dot com!",
     "I'm Jolly! Stop struggling.\nVisit HumpyCalculator.com", 17.4, 23.0),
    ("b4", "boy", "Humpy Calculator? Why should I visit?", "Why should\nI visit?", 23.4, 26.0),
    ("j2", "jolly", "Follow me!", "Follow me!", 26.3, 27.5),
    ("z1", "jolly", "Math: percentages and roots!", None, 28.2, 30.0),
    ("z2", "jolly", "Physics: Ohm's law and more!", None, 30.2, 32.0),
    ("z3", "jolly", "Chemistry: molarity and pH!", None, 32.2, 34.0),
    ("z4", "jolly", "Finance: loan EMI and tax!", None, 34.2, 36.0),
    ("z5", "jolly", "Health: BMI and calories!", None, 36.2, 38.0),
    ("z6", "jolly", "Converters: units, currency!", None, 38.2, 40.0),
    ("j4", "jolly", "Every answer shows the formula and every step. And it's free!", None, 40.4, 44.6),
    ("j5", "jolly", "Watch! Type your problem, then tap calculate!", None, 45.5, 48.8),
    ("b6", "boy", "Twenty-four! And every step explained!", "x = 24!\nEvery step\nexplained!", 51.8, 54.3),
    ("j6", "jolly", "Don't struggle alone! Visit humpy calculator dot com now. It's free!", None, 54.8, 59.7),
]
DIALOGUE = [dict(id=l[0], speaker=l[1], text=l[3], spoken=l[2], start=l[4], end=min(l[5], l[4] + len(l[2]) * 0.068)) for l in LINES]

# key moments (seconds)
T_THROW, T_HIT = 10.9, 12.35
T_ZOOM, T_SKID = 15.0, 16.0
T_CARD1, T_CARD2, T_CARD3, T_CARDS_OUT = 9999.0, 9999.0, 9999.0, 9999.0     # (old cards, no longer used)
# portal into Calculator World, six zones, word-slam, portal back to the room
T_P1, T_P1_MID, T_P1_END = 26.2, 27.3, 28.1
T_W0, ZONE = 28.1, 2.0
T_BURST = T_W0 + 6 * ZONE                      # 40.1
T_P2, T_P2_MID, T_P2_END = 43.7, 44.6, 45.3
T_PHONE_IN, T_TYPE0, T_TAP, T_STEPS, T_RESULT, T_PHONE_OUT = 45.4, 46.0, 48.4, 48.9, 51.5, 54.0
T_SWIPE = 54.0          # bars start; scene changes at T_SWIPE + 0.4
T_END = T_SWIPE + 0.4


def speaking(t, who):
    """returns mouth openness 0..1 if `who` is talking at time t, else None"""
    for d in DIALOGUE:
        if d["speaker"] == who and d["start"] <= t <= d["end"]:
            return 0.15 + 0.85 * abs(math.sin(t * 15.5 + len(d["id"])))
    return None


def beat_pulse(t, strength=1.0):
    """1 right on the beat, fading quickly (only after the drop)"""
    if t < DROP:
        return 0.0
    ph = ((t - DROP) % BEAT) / BEAT
    return math.exp(-5.5 * ph) * strength


def blink_amt(t, off=0.0):
    ph = (t + off) % 3.3
    return 1.0 - abs(ph - 0.08) / 0.08 if ph < 0.16 else 0.0


def hop_curve(t, t0, h, dur=0.62):
    """(dy, squash) for a jump starting at t0"""
    if t < t0 - 0.14:
        return 0.0, 1.0
    if t < t0:
        k = ramp(t, t0 - 0.14, t0)
        return 0.0, 1.0 - 0.16 * smooth(k)
    s = (t - t0) / dur
    if s <= 1.0:
        return -h * math.sin(math.pi * s), 1.0 + 0.12 * math.sin(math.pi * s)
    r = t - t0 - dur
    return 0.0, 1.0 - 0.16 * spring(r, 16, 7)


HOLD_L = [(-105, -270), (-190, -150), (-122, -150)]
HOLD_R = [(105, -270), (190, -150), (122, -150)]
LAP_L = [(-105, -270), (-185, -150), (-150, -5)]
LAP_R = [(105, -270), (185, -150), (150, -5)]
HEAD_L = [(-105, -270), (-215, -330), (-118, -520)]
HEAD_R = [(105, -270), (215, -330), (118, -520)]
UP_L = [(-105, -270), (-190, -230), (-255, -540)]
UP_R = [(105, -270), (190, -230), (255, -540)]


def pose_mix(a, b, k):
    return [(lerp(p[0], q[0], k), lerp(p[1], q[1], k)) for p, q in zip(a, b)]


def boy_state(t):
    S = {"arm_l": HOLD_L, "arm_r": HOLD_R, "mouth": "worry", "brow": (-22, 6), "pupil": (0, 0),
         "blink": blink_amt(t)}
    sp = speaking(t, "boy")
    # ------------------------------------------------ struggling with the book (0 - 11 s)
    if t < T_THROW:
        S["book"] = (0, -170, 0, 1.0)
        S["head_rot"] = 5 * math.sin(t * 1.8)
        S["head_dy"] = 6 * math.sin(t * 3.1)
        S["pupil"] = (10 * math.sin(t * 2.3), 8 * math.sin(t * 1.5 + 1))
        S["sweat"] = (t * 0.45) % 1.0
        k = smooth(ramp(t, 3.0, 3.5)) * (1 - smooth(ramp(t, 5.6, 6.1)))     # scratches his head
        if k > 0:
            hand = (118 + 14 * math.sin(t * 11), -520 + 10 * math.cos(t * 11))
            S["arm_r"] = pose_mix(HOLD_R, [(105, -270), (215, -330), hand], k)
            S["book"] = (-30 * k, -170, -7 * k, 1.0)
            S["pupil"] = (8, -10)
        if t > 6.6:                                    # tears and shaking
            S["tear"] = (t * 0.9) % 1.0
            S["head_rot"] = 7 * math.sin(t * 9) * smooth(ramp(t, 6.6, 7.2)) + 3 * math.sin(t * 1.8)
        if t > 9.4:                                    # anger builds
            a = smooth(ramp(t, 9.4, 9.9))
            S["brow"] = (lerp(-22, 18, a), lerp(6, -10, a))
            S["mouth"] = "grit"
            S["tear"] = None
            S["sweat"] = None
            S["head_dy"] = 6 * math.sin(t * 30)
            S["arm_l"] = pose_mix(HOLD_L, [(-105, -270), (-195, -190), (-140, -190)], a * 0.5)
        if T_THROW - 0.45 < t < T_THROW:                # wind-up before the throw
            k = ramp(t, T_THROW - 0.45, T_THROW)
            S["book"] = (0, lerp(-170, -120, k), 0, 1.0)
            S["head_rot"] = -10 * k
        if sp is not None:
            S["mouth"], S["open"] = "talk", sp
            if t > 9.4:
                S["mouth"] = "talk"
        S["steam"] = t > 9.6
    else:
        S["steam"] = False
    # ------------------------------------------------ book flies up and lands on his head
    if T_THROW <= t < 14.0:
        up_t = 0.75
        if t < T_THROW + up_t:
            k = ramp(t, T_THROW, T_THROW + up_t)
            e = 1 - (1 - k) ** 2
            S["book"] = (lerp(0, 40, e), lerp(-170, -1050, e), lerp(0, 330, e), 1.0)
        elif t < T_HIT:
            k = ramp(t, T_THROW + up_t, T_HIT)
            e = k * k
            S["book"] = (lerp(40, 0, e), lerp(-1050, -585, e), lerp(330, 540, e), 1.0)
        elif t < T_HIT + 0.5:
            k = ramp(t, T_HIT, T_HIT + 0.5)
            S["book"] = (lerp(0, -170, k), -585 - 130 * math.sin(math.pi * k) + 90 * k, lerp(540, 640, k), 1.0)
        else:
            k = ramp(t, T_HIT + 0.5, T_HIT + 1.0)
            e = k * k
            S["book"] = (lerp(-170, -190, k), lerp(-495, 205, e), lerp(640, 740, k), 1.0)
        S["arm_l"], S["arm_r"] = UP_L, UP_R
        S["head_rot"] = 0
        S["mouth"], S["brow"] = "grit", (18, -10)
        S["pupil"] = (0, -12)
    if t >= 14.0:
        S["book"] = (-190, 205, 740, 1.0)
    # ------------------------------------------------ ouch: stars, dizzy eyes (12.35 - 15.6)
    if T_HIT <= t < 15.6:
        h = t - T_HIT
        S["head_dy"] = 34 * spring(h, 14, 5)
        S["sq"] = 1.0 - 0.10 * spring(h, 14, 5)
        S["dizzy"] = t * 9
        S["stars"] = t * 4.5
        S["mouth"], S["brow"] = "ouch", (-20, 4)
        S["arm_l"], S["arm_r"] = (HEAD_L, HEAD_R) if t > T_HIT + 0.35 else (UP_L, UP_R)
        S["head_rot"] = 8 * math.sin(t * 5) * smooth(ramp(t, T_HIT + 0.3, T_HIT + 1.0))
        S["blink"] = 0.0
        if sp is not None:
            S["mouth"], S["open"] = "talk", sp
        if t > 15.2:
            S["stars"] = None
            S["dizzy"] = None
    # ------------------------------------------------ the double-take when Jolly skids in (16.0)
    if t >= 15.6:
        S["book"] = (-190, 205, 740, 1.0)
        S["stars"] = None
        S["dizzy"] = None
        S["pupil"] = (14, -4)
        S["head_rot"] = 6 * math.sin(t * 1.4)
        S["arm_l"], S["arm_r"] = LAP_L, LAP_R
        S["mouth"], S["brow"] = "smile", (-8, -4)
        look = smooth(ramp(t, 15.5, 15.95))
        S["head_rot"] = 14 * look * (1 - smooth(ramp(t, 16.2, 17.2)))
        if t >= T_SKID - 0.05:
            b = smooth(ramp(t, T_SKID - 0.05, T_SKID + 0.12)) * (1 - smooth(ramp(t, T_SKID + 1.2, T_SKID + 1.9)))
            S["bulge"] = b
            S["brow"] = (lerp(-8, -40, b), lerp(-4, -40, b))
            if b > 0.1:
                S["mouth"] = "O"
            S["arm_l"] = pose_mix(LAP_L, UP_L, b)
            S["arm_r"] = pose_mix(LAP_R, UP_R, b)
            dy, sq = hop_curve(t, T_SKID, 190)
            S["dy"], S["sq"] = dy, sq
        if sp is not None:
            S["mouth"], S["open"] = "talk", sp
        if t > 23.0:
            S["head_rot"] = 6 * math.sin(t * 1.4) + (6 if 23.4 < t < 26 else 0)
            S["pupil"] = (12, -8 if t > 26.4 else 2)
        if T_PHONE_IN < t < T_RESULT:
            S["pupil"] = (6, -12)
            S["arm_l"] = pose_mix(LAP_L, HOLD_L, 0.0)
        if t >= T_RESULT:
            # joy! jump, arms up
            k = smooth(ramp(t, T_RESULT, T_RESULT + 0.3))
            S["arm_l"] = pose_mix(LAP_L, UP_L, k)
            S["arm_r"] = pose_mix(LAP_R, UP_R, k)
            S["mouth"], S["brow"] = "smile", (-14, -8)
            dy, sq = hop_curve(t, T_RESULT + 0.35, 140)
            S["dy"], S["sq"] = dy, sq
            if sp is not None:
                S["mouth"], S["open"] = "talk", sp
    if "dy" in S:
        S["dy"] = S["dy"]
    return S


REST_L = [(-112, -50), (-176, 25), (-188, 105)]
REST_R = [(112, -50), (176, 25), (188, 105)]


def jolly_state(t):
    """returns (state dict, visible, x, y)"""
    S = {"blink": blink_amt(t, 0.9), "mouth": "smile", "arm_l": REST_L, "arm_r": REST_R,
         "flame": 0.5 + 0.5 * math.sin(t * 41), "look": (-8, 4), "screen": ["JOLLY"]}
    hx, hy = JOLLY_HOME
    if t < T_ZOOM - 0.2:
        return S, False, 1500, hy
    sp = speaking(t, "jolly")
    # --- zoom in and skid
    if t < T_SKID:
        p = ramp(t, T_ZOOM, T_SKID)
        x = lerp(1500, 640, p ** 1.4)
        y = hy - 210 * (1 - p) + 36 * math.sin(p * 18) * (1 - p)
        S["rot"] = -12 * (1 - p * 0.3)
        S["sq"] = (1.22, 0.86)
        S["mouth"] = "grin"
        S["arm_l"] = [(-112, -50), (-200, -20), (-250, 40)]
        S["arm_r"] = [(112, -50), (200, -20), (250, 40)]
        S["look"] = (-14, 4)
        return S, True, x, y
    s = t - T_SKID
    x = hx - 130 * math.exp(-4.2 * s) * math.cos(11.5 * s)
    y = hy + 16 * math.sin(t * 3.2) - 40 * math.exp(-6 * s) * math.sin(12 * s)
    S["rot"] = 9 * math.exp(-4.5 * s) * math.cos(12 * s)
    pulse = beat_pulse(t)
    S["sq"] = (1 + 0.05 * pulse + 0.18 * math.exp(-8 * s) * math.cos(14 * s),
               1 - 0.06 * pulse - 0.16 * math.exp(-8 * s) * math.cos(14 * s))
    S["antenna"] = 28 * math.exp(-2.5 * s) * math.sin(14 * s) + 6 * math.sin(t * 3)
    S["head_rot"] = 3 * math.sin(t * 2.0)
    S["mouth"] = "grin" if sp is None else "talk"
    if sp is not None:
        S["open"] = sp
    S["eyebig"] = 0.25 * pulse
    # --- gestures
    if 17.2 < t < 23.4:                                    # waves hello
        S["arm_r"] = [(112, -50), (205, -110), (240 + 22 * math.sin(t * 11), -235 + 10 * math.cos(t * 11))]
    if 25.9 < t < T_P1_MID + 0.2:                           # "Follow me!"
        k = smooth(ramp(t, 25.9, 26.3))
        S["arm_r"] = pose_mix(REST_R, [(112, -50), (215, -90), (255, -255)], k)
        S["eyebig"] = 0.5
    if T_PHONE_IN < t < T_PHONE_OUT:                       # holds the phone up, taps along
        k = smooth(ramp(t, T_PHONE_IN, T_PHONE_IN + 0.5))
        S["arm_r"] = pose_mix(REST_R, [(112, -50), (200, -120), (150, -215)], k)
        S["arm_l"] = pose_mix(REST_L, [(-112, -50), (-190, -120), (-140, -215)], k)
        S["look"] = (-6, -10)
        S["screen"] = ["x+18=42", "x=42-18", "x=24"][: 1 + (t > T_STEPS) + (t > T_STEPS + 1.5)]
    if t > T_RESULT:
        S["mouth"] = "grin" if sp is None else "talk"
        S["eyebig"] = 0.5
    return S, True, x, y


# ============================================================================
#                      BUBBLES, CARDS, PHONE, EFFECTS
# ============================================================================
def pop_scale(t, t0, t1=None, dur=0.32):
    """(sx, sy) comic pop: overshoot in, squash out. None if not visible."""
    if t < t0 or (t1 is not None and t > t1 + 0.25):
        return None
    k = (t - t0) / dur
    if k < 1.0:
        e = out_back(k)
        return (max(0.01, e * (1 + 0.18 * (1 - k))), max(0.01, e * (1 - 0.12 * (1 - k))))
    if t1 is not None and t > t1:
        o = 1 - ramp(t, t1, t1 + 0.25)
        return (max(0.01, o), max(0.01, o))
    return (1.0, 1.0)


def bubble(d, t):
    if not d.get("text"):
        return ""
    ps = pop_scale(t, d["start"] - 0.05, d["end"] + 0.35)
    if ps is None:
        return ""
    lines = d["text"].split("\n")
    size = 66
    wmax = max(len(x) for x in lines) * size * 0.60 + 90
    wmax = min(wmax, 960)
    hbox = len(lines) * size * 1.18 + 56
    boy = d["speaker"] == "boy"
    if d["id"] == "b6":
        cx, cy, tip = 300, 690, (330, 880)
        size, hbox = 58, len(lines) * 58 * 1.18 + 50
        wmax = min(wmax, 520)
    else:
        cx = 360 if boy else 700
        tip = (330, 828) if boy else (780, 884)
        cy = (735 if boy else 790) - hbox / 2
    cx = clamp(cx, wmax / 2 + 30, 1080 - wmax / 2 - 30)
    x0, y0 = cx - wmax / 2, cy - hbox / 2
    tail_x = clamp(tip[0], x0 + 90, x0 + wmax - 90)
    body = ('<path d="M%s %s L%s %s L%s %s Z" fill="#ffffff" stroke="%s" stroke-width="%d" stroke-linejoin="round"/>'
            % (n(tail_x - 44), n(y0 + hbox - 6), n(tip[0]), n(tip[1]), n(tail_x + 36), n(y0 + hbox - 6), INK, SW))
    body += rect(x0 + 8, y0 + 12, wmax, hbox, INK, rx=46, sw=0, extra=' opacity="0.22"')
    body += rect(x0, y0, wmax, hbox, "#ffffff", rx=46)
    body += '<rect x="%s" y="%s" width="68" height="16" rx="6" fill="#ffffff" stroke="none"/>' % (n(tail_x - 30), n(y0 + hbox - 12))
    for i, line in enumerate(lines):
        body += label(cx, y0 + 28 + size * 1.0 + i * size * 1.18 - 4, line, size, INK,
                      family=DEFAULT_STACK if COMIC_BUBBLES else None)
    return grp(_shift(body, cx, cy), cx, cy, 0, ps[0], ps[1])


def _shift(svg_str, cx, cy):
    """re-centre a block drawn in absolute coordinates around (cx,cy) so it can scale from its middle"""
    return '<g transform="translate(%s %s)">%s</g>' % (n(float(-cx)), n(float(-cy)), svg_str)


def slide_x(t, t0, t1, from_dir, travel=1200):
    """x offset for a card: slides in from the side with overshoot, leaves the other way"""
    if t < t0:
        return from_dir * travel
    k = ramp(t, t0, t0 + 0.55)
    x = from_dir * travel * (1 - out_back(k, 1.5)) if k < 1 else 0.0
    if t1 is not None and t > t1:
        x = -from_dir * travel * smooth(ramp(t, t1, t1 + 0.45)) ** 1.5
    return x


CATS = [("MATH", "π", "#1fb3c8"), ("PHYSICS", "F=ma", "#8b5cf6"), ("CHEMISTRY", "H2O", "#34c759"),
        ("FINANCE", "$", "#ffb400"), ("HEALTH", "heart", "#ff5c8a"), ("CONVERTERS", "arrows", "#3b82f6")]


def icon(kind):
    """vector icons (no font needed)"""
    if kind == "heart":
        return path("M0 30 C-64 -8 -38 -54 0 -22 C38 -54 64 -8 0 30 Z", "#ffffff", sw=6)
    if kind == "arrows":
        a = "M-30 -14 H28 M10 -32 L30 -14 L10 4"
        b = "M30 16 H-28 M-10 -2 L-30 16 L-10 34"
        return ('<path d="%s %s" fill="none" stroke="%s" stroke-width="20" stroke-linecap="round" stroke-linejoin="round"/>'
                '<path d="%s %s" fill="none" stroke="#ffffff" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>' % (a, b, INK, a, b))
    return ""


def checkmark(x, y, sc=1.0):
    d = "M-28 2 L-8 24 L30 -24"
    return grp('<path d="%s" fill="none" stroke="%s" stroke-width="20" stroke-linecap="round" stroke-linejoin="round"/>'
               '<path d="%s" fill="none" stroke="#1f9d45" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>' % (d, INK, d), x, y, 0, sc)


SUBS = {"MATH": "% √ GPA", "PHYSICS": "Ohm's law", "CHEMISTRY": "Molarity, pH", "FINANCE": "EMI, tax",
        "HEALTH": "BMI, calories", "CONVERTERS": "Currency, units"}


def shadowed(c, x, y, w, h, rx=40):
    """hard cartoon drop shadow behind a card"""
    return rect(x + 10, y + 14, w, h, INK, rx=rx, sw=0, extra=' opacity="0.28"') + c


def cards(t):
    if t < T_CARD1 or t > T_CARDS_OUT + 0.6:
        return ""
    out = []
    pulse = beat_pulse(t)
    # card 1: the main reason
    x = slide_x(t, T_CARD1, T_CARDS_OUT, -1)
    c = shadowed(rect(60, 84, 960, 152, "#1fb3c8", rx=40, sw=9), 60, 84, 960, 152)
    c += label(540, 150, "STEP-BY-STEP SOLUTIONS", 54, "#ffffff", sw=7)
    c += label(540, 212, "+ THE FORMULA EVERY TIME", 50, "#ffd93b", sw=7)
    out.append(grp(_shift(c, 540, 160), 540 + x, 160, 0, 1 + 0.015 * pulse))
    # card 2: the six categories, each with real examples from the site
    x = slide_x(t, T_CARD2, T_CARDS_OUT, +1)
    c = shadowed(rect(60, 252, 960, 388, "#fff3d6", rx=40, sw=9), 60, 252, 960, 388)
    for i, (name, glyph, col) in enumerate(CATS):
        px = 220 + (i % 3) * 320
        py = 336 + (i // 3) * 172
        ps = pop_scale(t, T_CARD2 + 0.5 + 0.18 * i, T_CARDS_OUT)
        if ps is None:
            continue
        b = circ(0, 0, 46, col, sw=8)
        if glyph in ("heart", "arrows"):
            b += grp(icon(glyph), 0, 0, 0, 0.85)
        else:
            gs = 50 if len(glyph) == 1 else 30
            b += label(0, gs * 0.33, glyph, gs, "#ffffff", sw=6)
        b += label(0, 82, name, 27, INK)
        b += label(0, 108, SUBS[name], 21, "#6b5b95", weight="normal")
        c += grp(b, px, py, 0, ps[0], ps[1])
    out.append(grp(_shift(c, 540, 446), 540 + x, 446, 0, 1 + 0.012 * pulse))
    # card 3: fast, accurate, free
    x = slide_x(t, T_CARD3, T_CARDS_OUT, -1)
    c = shadowed(rect(60, 656, 960, 144, "#34c759", rx=40, sw=9), 60, 656, 960, 144)
    c += label(540, 722, "FAST  •  ACCURATE", 52, "#ffffff", sw=7)
    c += label(540, 778, "TOTALLY FREE!", 52, "#ffd93b", sw=7)
    fs = pop_scale(t, T_CARD3 + 0.9, T_CARDS_OUT)
    if fs:
        burst = []
        for i in range(16):
            a = math.pi / 8 * i
            r = 92 if i % 2 == 0 else 62
            burst.append((r * math.cos(a), r * math.sin(a)))
        b = poly(burst, "#ffd93b", sw=6) + label(0, 14, "FREE", 40, INK)
        c += grp(b, 972, 654, 12 + 3 * math.sin(t * 5), fs[0] * 0.62, fs[1] * 0.62)
    out.append(grp(_shift(c, 540, 728), 540 + x, 728, 0, 1 + 0.015 * pulse))
    return "".join(out)


def phone(t):
    if t < T_PHONE_IN - 0.05 or t > T_PHONE_OUT + 0.5:
        return ""
    k = out_back(ramp(t, T_PHONE_IN, T_PHONE_IN + 0.55), 1.3)
    if t > T_PHONE_OUT:
        k = 1 - smooth(ramp(t, T_PHONE_OUT, T_PHONE_OUT + 0.45))
    if k <= 0.01:
        return ""
    s = []
    s.append(rect(-250, -360, 500, 720, INK, rx=64, sw=0))
    s.append(rect(-232, -342, 464, 684, "#ffffff", rx=48, sw=0))
    # browser bar
    s.append(rect(-212, -322, 424, 52, "#e8eef7", rx=26, sw=4))
    s.append(label(0, -286, "humpycalculator.com", 28, "#1c1a3a"))
    s.append('<path d="M-232 -250 H232 V-190 H-232 Z" fill="#1fb3c8"/>')
    if LOGO:
        s.append(logo_image(-150, -220, 70, 46))
        s.append(label(-108, -209, "Humpy Calculator", 30, "#ffffff", anchor="start"))
    else:
        s.append(label(0, -208, "Humpy Calculator", 38, "#ffffff"))
    # typed input
    typed = "x + 18 = 42"
    nchar = int(clamp((t - T_TYPE0) / 1.7) * len(typed) + 0.001)
    s.append(rect(-200, -160, 400, 76, "#f4f7fb", rx=20, sw=5))
    cur = "|" if int(t * 3) % 2 == 0 and t < T_TAP else ""
    s.append(label(-176, -108, typed[:nchar] + cur, 40, INK, anchor="start"))
    # button
    press = 1.0 - 0.07 * (1 if abs(t - T_TAP) < 0.12 else 0)
    bcol = "#34c759" if abs(t - T_TAP) > 0.12 else "#1f9d45"
    s.append(grp(rect(-200, -56, 400, 78, bcol, rx=24, sw=6) + label(0, -2, "CALCULATE", 38, "#ffffff"), 0, 0, 0, press))
    # steps
    if t > T_STEPS:
        lines = [("STEPS", "#8b5cf6"), ("x + 18 = 42", INK), ("x = 42 − 18", INK)]
        s.append(rect(-200, 46, 400, 190, "#f1ecff", rx=22, sw=5))
        for i, (ln, col) in enumerate(lines):
            ps = pop_scale(t, T_STEPS + 0.35 * i, None, 0.25)
            if ps:
                s.append(grp(label(0, 0, ln, 32 if i else 26, col), 0, 86 + i * 46, 0, ps[0], ps[1]))
    if t > T_RESULT - 0.2:
        ps = pop_scale(t, T_RESULT - 0.2, None, 0.4)
        r = rect(-200, 254, 400, 82, "#d9ffe6", rx=24, sw=6, stroke="#1f9d45") + label(-30, 312, "x = 24", 48, "#14702f") + checkmark(118, 296, 0.9)
        bp = 1 + 0.04 * beat_pulse(t)
        s.append(grp(_shift(r, 0, 295), 0, 295, 0, ps[0] * bp, ps[1] * bp))
    # tapping finger
    if T_TAP - 0.9 < t < T_TAP + 0.6:
        k2 = smooth(ramp(t, T_TAP - 0.9, T_TAP))
        fx, fy = lerp(220, 40, k2), lerp(330, 10, k2)
        if t > T_TAP + 0.2:
            k3 = ramp(t, T_TAP + 0.2, T_TAP + 0.6)
            fx, fy = lerp(40, 220, k3), lerp(10, 330, k3)
        s.append(circ(fx, fy, 30, "#ffb02e", sw=6))
    return grp("".join(s), 640, 405, 0, k * 0.93, k * 0.93)


def bonk(t):
    ps = pop_scale(t, T_HIT, T_HIT + 0.7, 0.2)
    if ps is None:
        return ""
    pts = []
    for i in range(24):
        a = math.pi / 12 * i
        r = 190 if i % 2 == 0 else 112
        pts.append((r * math.cos(a), r * math.sin(a)))
    b = poly(pts, "#ffd93b", sw=9) + label(0, 24, "BONK!", 78, "#e5484d", sw=9)
    return grp(b, 600, 620, -10, ps[0], ps[1])


def blast(t, x0, y0, t0):
    if not (t0 <= t < t0 + 0.9):
        return ""
    k = (t - t0) / 0.9
    out = []
    for i in range(7):
        out.append(circ(x0 + 260 * k * (0.5 + 0.1 * i), y0 + (i - 3) * 38 * (0.4 + k), 28 + 46 * k, "#ffffff", sw=7,
                        extra=' opacity="%s"' % n(1 - k)))
    return "".join(out)


def speed_lines(t):
    if not (T_ZOOM + 0.1 < t < T_SKID + 0.05):
        return ""
    p = ramp(t, T_ZOOM, T_SKID)
    out = []
    for i in range(9):
        y = 1010 + i * 62
        x1 = lerp(1500, 600, p ** 1.4) + 160 + (i % 3) * 120
        out.append('<path d="M%s %s H%s" stroke="#ffffff" stroke-width="%d" stroke-linecap="round" opacity="0.9"/>' % (
            n(x1), n(y), n(min(1200, x1 + 420 + (i % 4) * 90)), 9 + (i % 3) * 3))
        out.append('<path d="M%s %s H%s" stroke="%s" stroke-width="3" stroke-linecap="round" opacity="0.5"/>' % (
            n(x1), n(y + 12), n(min(1200, x1 + 420 + (i % 4) * 90)), INK))
    return "".join(out)


def puffs(t, x0, y0, t0, count=7, spread=260):
    """cartoon smoke / dust puffs growing and fading"""
    if not (t0 <= t < t0 + 1.0):
        return ""
    k = (t - t0) / 1.0
    out = []
    for i in range(count):
        a = math.pi * (0.1 + 0.8 * i / max(1, count - 1))
        r = 40 + 60 * k + (i % 3) * 8
        px = x0 + math.cos(a) * spread * k * (0.5 + 0.2 * (i % 3))
        py = y0 - math.sin(a) * spread * 0.6 * k + 40 * k
        out.append(circ(px, py, r, "#ffffff", sw=7, extra=' opacity="%s"' % n(1 - k)))
    return "".join(out)


def steam(t, base):
    if not (9.6 < t < T_THROW + 0.4):
        return ""
    out = []
    for sx in (-1, 1):
        for i in range(3):
            ph = ((t * 1.7) + i / 3.0 + (0.17 if sx > 0 else 0)) % 1.0
            r = 22 + 50 * ph
            out.append(circ(base[0] + sx * (180 + 30 * ph), base[1] - 260 - 190 * ph, r, "#ffffff", sw=6, extra=' opacity="%s"' % n(1 - ph)))
    return "".join(out)


def confetti(t, t0):
    if t < t0:
        return ""
    cols = ["#ff5c8a", "#ffd93b", "#34c759", "#3b82f6", "#ffffff", "#8b5cf6"]
    out = []
    for i in range(34):
        seed = (i * 97) % 100 / 100.0
        x = (i * 211) % 1080
        y = ((t - t0) * (260 + 160 * seed) + seed * 1800) % 2100 - 150
        out.append('<rect x="%s" y="%s" width="22" height="12" rx="3" fill="%s" stroke="%s" stroke-width="3" transform="rotate(%s %s %s)"/>' % (
            n(x + 40 * math.sin(t * 2 + i)), n(y), cols[i % 6], INK, n(t * 200 + i * 40), n(x), n(y)))
    return "".join(out)


# ============================================================================
#                          END CARD, SWIPE, CAMERA, FRAME
# ============================================================================
def swipe(t):
    """three coloured bars sweep right-to-left; they cover the screen at T_SWIPE + 0.4"""
    out = []
    for i, col in enumerate(("#8b5cf6", "#1fb3c8", "#ffd93b")):
        t0 = T_SWIPE + i * 0.09
        k = ramp(t, t0, t0 + 0.8)
        if k <= 0 or k >= 1:
            continue
        x = lerp(1700, -1500, smooth(k))
        out.append('<path d="M%s -60 L%s -60 L%s 1980 L%s 1980 Z" fill="%s" stroke="%s" stroke-width="8"/>' % (
            n(x + 700), n(x + 1500), n(x + 800), n(x), col, INK))
    return "".join(out)


def endcard(t):
    if t < T_END:
        return ""
    p = beat_pulse(t, 1.0)
    out = ['<defs><linearGradient id="endg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1fb3c8"/><stop offset="1" stop-color="#7c4dff"/></linearGradient></defs>']
    out.append('<rect width="1080" height="1920" fill="url(#endg)"/>')
    for i in range(7):                               # big soft rings behind the logo
        out.append('<circle cx="540" cy="620" r="%s" fill="none" stroke="#ffffff" stroke-width="6" opacity="%s"/>' % (
            n(220 + i * 110 + 30 * math.sin(t * 2 + i)), n(0.22 - i * 0.025)))
    out.append(confetti(t, T_END))
    k = out_back(ramp(t, T_END + 0.05, T_END + 0.6))
    k2 = out_back(ramp(t, T_END + 0.3, T_END + 0.9))
    k3 = out_back(ramp(t, T_END + 0.55, T_END + 1.15))
    if LOGO:
        # your real logo on a white badge
        mw, mh = (800, 470) if LOGO_HAS_NAME else (500, 300)
        lw, lh = logo_fit(mw, mh)
        cy_ = 560 if LOGO_HAS_NAME else 470
        badge = rect(-lw / 2 - 50 + 10, -lh / 2 - 50 + 14, lw + 100, lh + 100, INK, rx=70, sw=0, extra=' opacity="0.3"')
        badge += rect(-lw / 2 - 50, -lh / 2 - 50, lw + 100, lh + 100, "#ffffff", rx=70, sw=10) + logo_image(0, 0, mw, mh)
        out.append(grp(badge, 540, cy_, 4 * math.sin(t * 2.2), k * (1 + 0.04 * p), k * (1 - 0.03 * p)))
        if not LOGO_HAS_NAME:
            out.append(grp(label(0, 0, "HUMPY", 150, "#ffffff", sw=14), 540, 810, 0, k2 * (1 + 0.03 * p), k2 * (1 - 0.03 * p)))
            out.append(grp(label(0, 0, "CALCULATOR", 92, "#ffd93b", sw=11), 540, 915, 0, k3, k3))
    else:
        logo = circ(0, 0, 150, "#ffffff", sw=12) + circ(0, 0, 118, "#1fb3c8", sw=8) + label(0, 40, "HC", 120, "#ffffff", sw=10)
        out.append(grp(logo, 540, 440, 6 * math.sin(t * 2.2), k * (1 + 0.05 * p), k * (1 - 0.04 * p)))
        out.append(grp(label(0, 0, "HUMPY", 200, "#ffffff", sw=17), 540, 760, 0, k2 * (1 + 0.03 * p), k2 * (1 - 0.03 * p)))
        out.append(grp(label(0, 0, "CALCULATOR", 112, "#ffd93b", sw=13), 540, 892, 0, k3, k3))
    # browser bar with the address typed in
    url = "humpycalculator.com"
    nchar = int(clamp((t - (T_END + 1.0)) / 1.0) * len(url) + 0.001)
    k4 = out_back(ramp(t, T_END + 0.9, T_END + 1.4))
    bar = rect(-400, -50, 800, 100, "#ffffff", rx=50, sw=9)
    bar += logo_image(-345, 0, 62, 62) if LOGO else circ(-350, 0, 20, "#34c759", sw=5)
    cur = "|" if int(t * 3) % 2 == 0 and nchar < len(url) else ""
    bar += label(-310, 20, url[:nchar] + cur, 54, INK, anchor="start")
    out.append(grp(bar, 540, 1030, 0, k4 * (1 + 0.02 * p), k4))
    k5 = smooth(ramp(t, T_END + 2.0, T_END + 2.6))
    out.append(grp(label(0, 0, "COMPUTE ANYTHING.", 52, "#ffffff", sw=6) + label(0, 62, "UNDERSTAND EVERYTHING.", 52, "#ffffff", sw=6), 540, 1150, 0, 1, 1, op=k5))
    # three reasons, as chips
    for i, (txt, col, fg) in enumerate((("FREE", "#34c759", "#ffffff"), ("STEP-BY-STEP", "#ffd93b", INK), ("INSTANT", "#ff5c8a", "#ffffff"))):
        ps = pop_scale(t, T_END + 2.4 + 0.16 * i, None, 0.3)
        if ps:
            chip = rect(-140, -35, 280, 70, col, rx=35, sw=7) + label(0, 11, txt, 31, fg)
            out.append(grp(chip, 225 + i * 315, 1290, 0, ps[0], ps[1]))
    # the big call to action
    kb = out_back(ramp(t, T_END + 3.0, T_END + 3.5))
    tap = abs(t - (T_END + 4.6)) < 0.12
    sc = (1 + 0.05 * p) * (0.94 if tap else 1.0)
    btn = rect(-310 + 10, -55 + 14, 620, 110, INK, rx=55, sw=0, extra=' opacity="0.3"')
    btn += rect(-310, -55, 620, 110, "#34c759", rx=55, sw=10) + label(-40, 20, "VISIT NOW", 60, "#ffffff", sw=7)
    ax = 215 + 8 * math.sin(t * 8)
    d = "M%s 0 H%s M%s -24 L%s 0 L%s 24" % (n(ax - 30), n(ax + 22), n(ax), n(ax + 24), n(ax))
    btn += '<path d="%s" fill="none" stroke="%s" stroke-width="22" stroke-linecap="round" stroke-linejoin="round"/>' % (d, INK)
    btn += '<path d="%s" fill="none" stroke="#ffffff" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>' % d
    out.append(grp(btn, 540, 1410, 0, kb * sc, kb * sc))
    kl = pop_scale(t, T_END + 3.4, None, 0.3)
    if kl:
        out.append(grp(label(0, 0, "LINK IN BIO", 40, "#ffffff", sw=6), 540, 1520, 0, kl[0], kl[1]))
    if T_END + 3.9 < t < T_END + 5.2:                # a finger taps the button
        f1 = smooth(ramp(t, T_END + 3.9, T_END + 4.6))
        fx, fy = lerp(690, 560, f1), lerp(1560, 1430, f1)
        if t > T_END + 4.7:
            f2 = ramp(t, T_END + 4.7, T_END + 5.2)
            fx, fy = lerp(560, 700, f2), lerp(1430, 1580, f2)
        out.append(circ(fx, fy, 34, "#ffb02e", sw=7))
    # the two friends wave from the bottom
    bs = dict(mouth="smile", brow=(-8, -4), arm_l=LAP_L, arm_r=[(105, -270), (215, -380), (205 + 25 * math.sin(t * 11), -520)], pupil=(0, 0), blink=blink_amt(t))
    out.append(grp(chair() + draw_boy(bs, with_book=False), 235, 1815, 0, 0.44))
    js, _, _, _ = jolly_state(t)
    js = dict(js)
    js["arm_r"] = [(112, -50), (205, -110), (240 + 22 * math.sin(t * 11), -235)]
    js["arm_l"] = REST_L
    js["screen"] = ["HELLO!"]
    jy = 1760 + 12 * math.sin(t * 3.2)
    out.append(grp(draw_jolly(js), 840, jy, 0, 0.52 * (1 + 0.03 * p), 0.52 * (1 - 0.04 * p)))
    return "".join(out)


def caption_layer(t):
    """subtitles of whatever is being said (good for silent autoplay on social media)"""
    import textwrap
    for d in DIALOGUE:
        if d["start"] - 0.05 <= t <= d["end"] + 0.15:
            lines = textwrap.wrap(d["spoken"].replace(" dot com", ".com"), 30)[:3]
            h = 24 + 50 * len(lines)
            y0 = 1735 - h
            c = rect(90, y0, 900, h, "#101030", rx=30, sw=0, extra=' opacity="0.82"')
            col = "#ffd93b" if d["speaker"] == "boy" else "#7dffb2"
            for i, ln in enumerate(lines):
                c += label(540, y0 + 52 + i * 50, ln, 40, col if i == 0 else "#ffffff")
            return c
    return ""


def cta_chip(t):
    """always-on 'visit' button along the bottom from the moment Jolly names the site"""
    t0 = 17.6
    if t < t0 or t >= T_END - 0.05:
        return ""
    ps = pop_scale(t, t0, None, 0.4)
    p = beat_pulse(t)
    nudge = 10 * math.sin(t * 8)
    c = rect(-420 + 10, -55 + 14, 860, 110, INK, rx=55, sw=0, extra=' opacity="0.28"')
    c += rect(-430, -55, 860, 110, "#34c759", rx=55, sw=9)
    c += '<path d="M%s 0 H%s M%s -22 L%s 0 L%s 22" fill="none" stroke="%s" stroke-width="22" stroke-linecap="round" stroke-linejoin="round"/>' % (
        n(-398 + nudge), n(-350 + nudge), n(-372 + nudge), n(-348 + nudge), n(-372 + nudge), INK)
    c += '<path d="M%s 0 H%s M%s -22 L%s 0 L%s 22" fill="none" stroke="#ffffff" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>' % (
        n(-398 + nudge), n(-350 + nudge), n(-372 + nudge), n(-348 + nudge), n(-372 + nudge))
    c += label(-305, 17, "VISIT", 46, "#ffd93b", anchor="start", sw=6)
    c += label(-150, 15, "humpycalculator.com", 40, "#ffffff", anchor="start", sw=5)
    if LOGO:
        c += circ(375, 0, 44, "#ffffff", sw=6) + logo_image(375, 0, 66, 66)
    return grp(c, 540, 1800, 0, ps[0] * (1 + 0.03 * p), ps[1] * (1 - 0.03 * p))


def sunbeam(t):
    """soft light through the window with a few dust specks"""
    out = ['<path d="M70 150 L370 150 L930 1560 L470 1560 Z" fill="#ffffff" opacity="0.10"/>']
    for i in range(7):
        ph = (t * 0.05 + i * 0.14) % 1.0
        x = lerp(220 + i * 18, 640 + i * 40, ph)
        y = lerp(200, 1450, ph) + 14 * math.sin(t * 1.3 + i)
        out.append('<circle cx="%s" cy="%s" r="%s" fill="#ffffff" opacity="0.5"/>' % (n(x), n(y), n(3 + i % 3)))
    return "".join(out)


def camera(t):
    """(dx, dy, scale) : punch-in on the double take, shakes on the big hits"""
    dx = dy = 0.0
    sc = 1.0
    for t0, amp in ((T_HIT, 20), (T_SKID, 26), (T_RESULT + 0.35 + 0.62, 12), (T_BURST + 0.05, 16), (T_BURST + 1.1, 16), (T_BURST + 2.2, 20)):
        if t0 <= t < t0 + 0.6:
            a = amp * math.exp(-7 * (t - t0))
            dx += a * math.sin((t - t0) * 70)
            dy += a * 0.7 * math.cos((t - t0) * 83)
    if T_SKID - 0.2 < t < T_SKID + 1.6:
        k = smooth(ramp(t, T_SKID - 0.2, T_SKID + 0.15)) * (1 - smooth(ramp(t, T_SKID + 0.9, T_SKID + 1.6)))
        sc = 1 + 0.10 * k
    return dx, dy, sc


# ============================================================================
#                 CALCULATOR WORLD  (portal, six zones, word-slam)
# ============================================================================
ZONES = [
    ("MATH", "Percentages • Roots • GPA • Algebra", "#1fb3c8"),
    ("PHYSICS", "Speed • Force • Energy • Ohm's law", "#8b5cf6"),
    ("CHEMISTRY", "Molar mass • Molarity • pH", "#34c759"),
    ("FINANCE", "Loan EMI • Interest • Tax", "#ffb400"),
    ("HEALTH", "BMI • Calories • Heart rate", "#ff5c8a"),
    ("CONVERTERS", "Length • Weight • Currency", "#3b82f6"),
]


def in_world(t):
    return T_P1_MID <= t < T_P2_MID


def hexcol(rgb):
    return "#%02x%02x%02x" % tuple(int(clamp(v, 0, 255)) for v in rgb)


def world_bg(t):
    s = ['<defs><linearGradient id="wg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1b1464"/>'
         '<stop offset="0.6" stop-color="#5b2fc9"/><stop offset="1" stop-color="#1fb3c8"/></linearGradient></defs>',
         '<rect width="1080" height="1920" fill="url(#wg)"/>']
    for i in range(46):                                   # twinkling stars
        x = (i * 223) % 1080
        y = (i * 137) % 1250
        a = 0.35 + 0.45 * math.sin(t * 2.2 + i * 1.7)
        s.append('<circle cx="%d" cy="%d" r="%d" fill="#ffffff" opacity="%s"/>' % (x, y, 2 + i % 4, n(max(0.05, a))))
    for i, ch in enumerate(["π", "Σ", "√", "÷", "×", "∞", "%", "="] * 2):          # drifting symbols
        x = (i * 191 + 40) % 1000 + 40
        y = (i * 113 + t * (24 + i % 5 * 8)) % 1300
        s.append(label(x, y, ch, 90 + (i % 3) * 30, "#ffffff", extra=' opacity="0.14" transform="rotate(%s %s %s)"' % (n(18 * math.sin(t + i)), n(x), n(y))))
    s.append('<rect x="0" y="1290" width="1080" height="630" fill="#2a1a78"/>')       # neon grid floor
    for i in range(-9, 10):
        s.append('<path d="M%d 1290 L%d 1920" stroke="#7df9ff" stroke-width="3" opacity="0.35"/>' % (540 + i * 40, 540 + i * 240))
    for k in range(9):
        y = 1290 + ((k + (t * 0.7) % 1.0) ** 2) * 9.5
        s.append('<path d="M0 %s H1080" stroke="#7df9ff" stroke-width="3" opacity="0.35"/>' % n(y))
    s.append('<path d="M0 1290 H1080" stroke="#ffffff" stroke-width="5" opacity="0.5"/>')
    return "".join(s)


def zone_frame(i, u, t):
    name, sub, col = ZONES[i]
    p = beat_pulse(t)
    out = [rect(60 + 10, 110 + 14, 960, 1150, INK, rx=60, sw=0, extra=' opacity="0.3"'),
           rect(60, 110, 960, 1150, "#fff8e6", rx=60, sw=10),
           '<path d="M60 170 Q60 110 120 110 H960 Q1020 110 1020 170 V290 H60 Z" fill="%s" stroke="%s" stroke-width="10" stroke-linejoin="round"/>' % (col, INK)]
    out.append(label(540, 232, name, 96 if len(name) < 9 else 84, "#ffffff", sw=10))
    out.append(label(540, 340, sub, 36, "#3b2a6b", weight="normal"))
    ribbon = rect(-300, -36, 600, 72, col, rx=36, sw=7) + label(0, 13, "FORMULA + EVERY STEP", 34, "#ffffff", sw=4)
    out.append(grp(ribbon, 540, 1195, 0, 1 + 0.04 * p, 1 - 0.04 * p))
    return "".join(out)


def num_text(x, y, s, size, fill, u, t0, sw=10):
    ps = pop_scale(u, t0, None, 0.3)
    if ps is None:
        return ""
    return grp(label(0, 0, s, size, fill, sw=sw), x, y, 0, ps[0], ps[1])


def z_math(u):
    s = [circ(-230, 0, 190, "#ffffff", sw=10)]
    ang = 90 * smooth(ramp(u, 0.15, 1.15))
    if ang > 0.5:
        a0, a1 = -90.0, -90.0 + ang
        x0, y0 = -230 + 190 * math.cos(math.radians(a0)), 190 * math.sin(math.radians(a0))
        x1, y1 = -230 + 190 * math.cos(math.radians(a1)), 190 * math.sin(math.radians(a1))
        s.append(path("M-230 0 L%s %s A190 190 0 0 1 %s %s Z" % (n(x0), n(y0), n(x1), n(y1)), "#1fb3c8", sw=8))
    for a in (0, 90, 180, 270):
        s.append('<path d="M-230 0 L%s %s" stroke="%s" stroke-width="4" opacity="0.4"/>' % (
            n(-230 + 190 * math.cos(math.radians(a))), n(190 * math.sin(math.radians(a))), INK))
    s.append(num_text(250, -150, "80", 130, "#3b2a6b", u, 0.1))
    s.append(num_text(250, -10, "× 25%", 84, "#1fb3c8", u, 0.5))
    s.append(num_text(250, 150, "= 20", 140, "#e5484d", u, 1.25))
    for i, ch in enumerate(("π", "√", "%")):
        ps = pop_scale(u, 0.3 + 0.15 * i, None, 0.3)
        if ps:
            s.append(grp(label(0, 0, ch, 70, "#8b5cf6", sw=7), -230 + 250 * math.cos(u * 2 + i * 2.1), -250 + 40 * math.sin(u * 3 + i), 0, ps[0], ps[1]))
    return "".join(s)


def z_physics(u):
    loop = [(-330, -210), (330, -210), (330, 160), (-330, 160)]
    d = "M" + " L".join("%s %s" % (n(x), n(y)) for x, y in loop) + " Z"
    s = ['<path d="%s" fill="none" stroke="%s" stroke-width="30" stroke-linejoin="round"/>' % (d, INK),
         '<path d="%s" fill="none" stroke="#9aa5b8" stroke-width="16" stroke-linejoin="round"/>' % d]
    s.append(rect(-362, -100, 64, 150, "#fff8e6", rx=10, sw=8))               # battery
    s.append(rect(-350, -140, 40, 40, "#34c759", rx=6, sw=6))
    s.append(label(-330, 0, "12V", 40, INK))
    zig = "M330 -120 L300 -80 L360 -40 L300 0 L360 40 L330 80"                # resistor
    s.append('<path d="%s" fill="none" stroke="%s" stroke-width="26" stroke-linecap="round" stroke-linejoin="round"/>' % (zig, INK))
    s.append('<path d="%s" fill="none" stroke="#ff7a1a" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>' % zig)
    on = smooth(ramp(u, 0.8, 1.0))
    if on > 0:
        for r in (130, 105):
            s.append(circ(0, -210, r, "#ffd93b", sw=0, extra=' opacity="%s"' % n(0.18 * on * (1 + 0.15 * math.sin(u * 30)))))
        for k in range(10):
            a = math.pi * 2 * k / 10
            s.append('<path d="M%s %s L%s %s" stroke="#ffd93b" stroke-width="8" stroke-linecap="round" opacity="%s"/>' % (
                n(105 * math.cos(a)), n(-210 + 105 * math.sin(a)), n(150 * math.cos(a)), n(-210 + 150 * math.sin(a)), n(on)))
    s.append(circ(0, -210, 68, hexcol((255, 217 * on + 255 * (1 - on) * 0.9, 59 + 190 * (1 - on))), sw=9))
    s.append(rect(-32, -152, 64, 40, "#9aa5b8", rx=8, sw=7))
    per = 2 * (660 + 370)
    spd = 0.2 + 0.9 * smooth(ramp(u, 0.3, 1.0))
    for k in range(12):
        q = ((u * spd * 0.9 + k / 12.0) % 1.0) * per
        if q < 660:
            x, y = -330 + q, -210
        elif q < 1030:
            x, y = 330, -210 + (q - 660)
        elif q < 1690:
            x, y = 330 - (q - 1030), 160
        else:
            x, y = -330, 160 - (q - 1690)
        s.append(circ(x, y, 11, "#7df9ff", sw=4))
    s.append(num_text(0, 272, "V = I × R", 96, "#8b5cf6", u, 0.15))
    s.append(num_text(0, 360, "12 V = 2 A × 6 Ω", 58, "#3b2a6b", u, 0.9, sw=7))
    return "".join(s)


def z_chem(u):
    ph = 1 + 12 * smooth(ramp(u, 0.1, 1.7))
    cols = [(1, (255, 77, 77)), (4, (255, 165, 52)), (7, (52, 199, 89)), (10, (59, 130, 246)), (13, (139, 92, 246))]
    col = hexcol(kf(ph, cols, ease=lambda k: k))
    s = []
    top, bot = -40, 250

    def xl(y):
        return -210 + (y + 230) * (-80 / 420.0)
    b = [polygon_liq(xl, top, bot, col)]
    for i in range(9):                                         # bubbles
        ph_ = (u * 0.9 + i * 0.37) % 1.0
        y = bot - 20 - ph_ * (bot - top - 40)
        x = xl(y) * 0.6 * math.sin(i * 2.3) + 40 * math.sin(u * 4 + i)
        b.append(circ(x, y, 10 + (i % 3) * 6, "#ffffff", sw=5, extra=' opacity="0.8"'))
    b.append('<path d="M-210 -270 L-210 -230 L-290 190 Q-290 250 -230 250 L230 250 Q290 250 290 190 L210 -230 L210 -270" fill="#ffffff" fill-opacity="0.22" stroke="%s" stroke-width="12" stroke-linejoin="round"/>' % INK)
    b.append(rect(-230, -290, 460, 36, "#ffffff", rx=14, sw=8))
    s.append(grp("".join(b), 0, -75, 0, 0.74))
    bar = ('<defs><linearGradient id="phbar" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#ff4d4d"/><stop offset="0.3" stop-color="#ffa534"/>'
           '<stop offset="0.5" stop-color="#34c759"/><stop offset="0.75" stop-color="#3b82f6"/><stop offset="1" stop-color="#8b5cf6"/></linearGradient></defs>')
    s.append(bar + rect(-340, 200, 680, 52, "url(#phbar)", rx=26, sw=8))
    px = -340 + 680 * (ph - 1) / 12.0
    s.append('<path d="M%s 190 l-22 -34 h44 z" fill="%s" stroke="%s" stroke-width="6" stroke-linejoin="round"/>' % (n(px), INK, INK))
    s.append(label(0, 350, "pH %.1f" % ph, 100, "#3b2a6b", sw=0))
    return "".join(s)


def polygon_liq(xl, top, bot, col):
    pts = [(xl(top), top), (-xl(top), top), (230, bot), (-230, bot)]
    return poly(pts, col, sw=0) + '<path d="M%s %s Q%s %s %s %s" stroke="#ffffff" stroke-width="8" fill="none" opacity="0.7" stroke-linecap="round"/>' % (
        n(xl(top) + 30), n(top + 14), n(0), n(top - 12), n(-xl(top) - 30), n(top + 14))


def z_finance(u):
    s = [rect(-330, -150, 330, 350, "#ffffff", rx=40, sw=10, extra=' fill-opacity="0.55"')]
    for i in range(7):                                         # coins dropping into the jar
        t0 = 0.15 + 0.2 * i
        if u < t0:
            continue
        k = clamp((u - t0) / 0.35)
        y_end = 160 - i * 34
        y = lerp(-380, y_end, k * k) - 22 * math.sin(k * math.pi) * (1 - k)
        s.append(ell(-165 + (6 if i % 2 else -6), y, 90, 30, "#ffd93b", sw=7))
        s.append(label(-165 + (6 if i % 2 else -6), y + 12, "$", 40, "#b87900"))
    s.append(label(-165, 330, "EMI", 110, "#b87900", sw=0))
    val = int(10138 * smooth(ramp(u, 0.2, 1.5)))
    s.append(label(105, -30, "Rs", 64, "#3b2a6b"))
    s.append(label(250, 70, "{:,}".format(val), 112, "#e5484d", sw=0, anchor="middle"))
    s.append(label(185, 160, "per month", 54, "#3b2a6b", weight="normal"))
    roof = poly([(60, -270), (170, -360), (280, -270)], "#e5484d", sw=8)
    s.append(roof + rect(80, -270, 180, 110, "#fff3d6", rx=8, sw=8) + rect(150, -230, 40, 70, "#8b5cf6", rx=6, sw=6))
    return "".join(s)


def z_health(u):
    cx, cy, R = 0, 120, 320
    segs = [(0.0, 0.2, "#3b82f6"), (0.2, 0.55, "#34c759"), (0.55, 0.75, "#ffd93b"), (0.75, 1.0, "#ff4d4d")]
    s = []
    for a, b, col in segs:
        a0, a1 = math.pi * (1 + a), math.pi * (1 + b)
        d = "M%s %s A%d %d 0 0 1 %s %s" % (n(cx + R * math.cos(a0)), n(cy + R * math.sin(a0)), R, R, n(cx + R * math.cos(a1)), n(cy + R * math.sin(a1)))
        s.append('<path d="%s" fill="none" stroke="%s" stroke-width="96" stroke-linecap="butt"/>' % (d, INK))
        s.append('<path d="%s" fill="none" stroke="%s" stroke-width="76" stroke-linecap="butt"/>' % (d, col))
    frac = lerp(0.02, 0.38, smooth(ramp(u, 0.2, 1.0))) + 0.05 * spring(u - 1.0, 12, 4)
    ang = math.pi * (1 + frac)
    s.append('<path d="M%d %d L%s %s" stroke="%s" stroke-width="30" stroke-linecap="round"/>' % (cx, cy, n(cx + 275 * math.cos(ang)), n(cy + 275 * math.sin(ang)), INK))
    s.append('<path d="M%d %d L%s %s" stroke="#ffffff" stroke-width="14" stroke-linecap="round"/>' % (cx, cy, n(cx + 275 * math.cos(ang)), n(cy + 275 * math.sin(ang))))
    s.append(circ(cx, cy, 36, "#e5484d", sw=9))
    beat = 1 + 0.14 * max(0.0, math.sin(u * 11))
    s.append(grp(path("M0 70 C-110 -20 -64 -110 0 -50 C64 -110 110 -20 0 70 Z", "#ff5c8a", sw=9), 0, -170, 0, beat * 0.85))
    s.append(num_text(0, 290, "BMI 22.4", 110, "#3b2a6b", u, 0.6, sw=0))
    s.append(num_text(0, 372, "Healthy range", 56, "#1f9d45", u, 1.1, sw=0))
    return "".join(s)


def z_conv(u):
    s = []
    k1 = pop_scale(u, 0.05, None, 0.3)
    c1 = rect(-170, -85, 340, 170, "#ffffff", rx=36, sw=10) + label(0, 28, "5 km", 88, "#3b82f6")
    if k1:
        s.append(grp(c1, -275, -150, 0, k1[0], k1[1]))
    val = 3.107 * smooth(ramp(u, 0.35, 1.5))
    k2 = pop_scale(u, 0.3, None, 0.3)
    c2 = rect(-170, -85, 340, 170, "#ffffff", rx=36, sw=10) + label(0, 26, "%.2f mi" % val, 76, "#e5484d")
    if k2:
        s.append(grp(c2, 275, -150, 0, k2[0], k2[1]))
    s.append(grp(icon("arrows").replace('stroke="#ffffff"', 'stroke="#3b82f6"'), 0, -150, 360 * smooth(ramp(u, 0.2, 1.6)), 1.6))
    s.append(rect(-440, 40, 880, 90, "#ffd93b", rx=16, sw=9))
    for i in range(0, 29):
        h = 46 if i % 5 == 0 else 26
        s.append('<path d="M%s 42 V%s" stroke="%s" stroke-width="5"/>' % (n(-420 + i * 30), n(42 + h), INK))
    s.append(num_text(0, 270, "Length • Weight • Temp", 58, "#3b2a6b", u, 0.8, sw=0))
    s.append(num_text(0, 350, "Currency • Data size", 58, "#3b2a6b", u, 1.0, sw=0))
    return "".join(s)


ZONE_FUNCS = [z_math, z_physics, z_chem, z_finance, z_health, z_conv]


def world_zones(t):
    out = []
    for i in range(6):
        u = t - (T_W0 + i * ZONE)
        if u < -0.3 or u > ZONE + 0.35:
            continue
        x = 0.0
        if u < 0.1:
            x = lerp(1150, 0, out_back(ramp(u, -0.3, 0.1), 1.1))
        if u > ZONE - 0.1:
            x = lerp(0, -1150, smooth(ramp(u, ZONE - 0.1, ZONE + 0.3)))
        uu = max(0.0, u)
        inner = zone_frame(i, uu, t) + grp(ZONE_FUNCS[i](uu), 540, 760)
        out.append(grp(inner, x, 0))
    return "".join(out)


def burst(t):
    if not (T_BURST <= t < T_P2_MID + 0.2):
        return ""
    words = [("FAST", T_BURST + 0.05, "#1fb3c8", 240, 330, -5), ("ACCURATE", T_BURST + 1.1, "#ffd93b", 168, 690, 4),
             ("FREE!", T_BURST + 2.2, "#34c759", 270, 1000, -3)]
    out = []
    for txt, t0, col, size, y, rot in words:
        ps = pop_scale(t, t0, None, 0.28)
        if not ps:
            continue
        spikes = []
        for i in range(28):
            a = math.pi / 14 * i
            r = 1.0 if i % 2 == 0 else 0.72
            spikes.append((math.cos(a) * r * (size * 2.35), math.sin(a) * r * (size * 0.64)))
        b = poly(spikes, "#ffffff", sw=8) + label(0, size * 0.34, txt, size, col, sw=16)
        out.append(grp(b, 540, y, rot, ps[0] * (1 + 0.03 * beat_pulse(t)), ps[1]))
    ps = pop_scale(t, T_BURST + 3.0, None, 0.3)
    if ps:
        rb = rect(-420, -48, 840, 96, "#ff5c8a", rx=48, sw=8) + label(0, 17, "THE FORMULA + EVERY STEP", 46, "#ffffff", sw=5)
        out.append(grp(rb, 540, 1235, 0, ps[0], ps[1]))
    return "".join(out)


def world_chars(t):
    out = []
    p = beat_pulse(t)
    zi = int((t - T_W0) // ZONE) if t >= T_W0 else -1
    bob = 10 * math.sin(t * 3)
    up = clamp(p * 1.5)
    bs = dict(mouth="smile", brow=(-10, -6), pupil=(10, -16), blink=blink_amt(t, 0.4),
              arm_l=pose_mix(LAP_L, UP_L, up), arm_r=pose_mix(LAP_R, UP_R, up))
    out.append(ell(250, 1745, 175 + 8 * p * 10, 20, "#ffffff", sw=0, extra=' opacity="0.28"'))
    out.append(grp(chair() + draw_boy(bs, with_book=False), 250, 1618 + bob, 0, 0.5))
    sp = speaking(t, "jolly")
    js = {"blink": blink_amt(t), "mouth": "grin" if sp is None else "talk", "flame": 0.5 + 0.5 * math.sin(t * 41),
          "look": (-6, -10), "antenna": 6 * math.sin(t * 3),
          "arm_l": [(-112, -50), (-200, -120), (-240 + 14 * math.sin(t * 6), -250)],
          "arm_r": [(112, -50), (200, -120), (240 - 14 * math.sin(t * 6), -250)], "eyebig": 0.3 * p}
    if sp is not None:
        js["open"] = sp
    if 0 <= zi < 6:
        js["screen"] = [ZONES[zi][0]]
        js["ssz"] = 24 if len(ZONES[zi][0]) > 7 else 30
    out.append(grp(draw_jolly(js), 840, 1525 + 14 * math.sin(t * 3.2), 0, 0.52 * (1 + 0.04 * p), 0.52 * (1 - 0.05 * p)))
    return "".join(out)


def world_scene(t):
    return world_bg(t) + world_zones(t) + burst(t) + world_chars(t)


def portal(t):
    out = []
    for a, m, b in ((T_P1, T_P1_MID, T_P1_END), (T_P2, T_P2_MID, T_P2_END)):
        if not (a <= t <= b):
            continue
        r = lerp(1500, 0, smooth(ramp(t, a, m))) if t < m else lerp(0, 1500, smooth(ramp(t, m, b)))
        for col, off in (("#1fb3c8", 0), ("#ffd93b", 90), ("#8b5cf6", 180)):
            rr = r + off
            hole = "" if rr < 1 else " M%s 900 A%s %s 0 1 0 %s 900 A%s %s 0 1 0 %s 900 Z" % (n(540 - rr), n(rr), n(rr), n(540 + rr), n(rr), n(rr), n(540 - rr))
            out.append('<path d="M-200 -200 H1300 V2200 H-200 Z%s" fill="%s" fill-rule="evenodd" stroke="%s" stroke-width="8"/>' % (hole, col, INK))
        if r < 700:                                            # spinning rays at the centre
            k = 1 - r / 700.0
            wedges = []
            for i in range(12):
                a0 = math.radians(i * 30 + t * 260)
                a1 = a0 + math.radians(15)
                wedges.append('<path d="M540 900 L%s %s L%s %s Z" fill="#ffffff" opacity="%s"/>' % (
                    n(540 + 1600 * math.cos(a0)), n(900 + 1600 * math.sin(a0)), n(540 + 1600 * math.cos(a1)), n(900 + 1600 * math.sin(a1)), n(0.22 * k)))
            out.append("".join(wedges))
    return "".join(out)


_BG = None


def frame_svg(t, scale=1.0):
    """the complete SVG for time t (seconds)"""
    global _BG
    if _BG is None:
        _BG = background()
    parts = []
    if in_world(t):
        parts.append(world_scene(t))
    else:
        parts.append(_BG)
        fast = ramp(t, 9.6, 9.9) * (1 - ramp(t, T_THROW + 0.2, T_THROW + 0.4))
        parts.append(clock(t, fast))
        parts.append(floating_symbols(t))
        parts.append(sunbeam(t))
        parts.append(ell(335, 1700, 235, 26, INK, sw=0, extra=' opacity="0.22"'))
        bs = boy_state(t)
        parts.append(grp(chair(), BOY_ROOT[0], BOY_ROOT[1]))
        parts.append(grp(draw_boy(bs), BOY_ROOT[0], BOY_ROOT[1]))
        parts.append(steam(t, (BOY_ROOT[0], BOY_ROOT[1] - 300)))
        js, vis, jx, jy = jolly_state(t)
        if vis:
            parts.append(ell(jx, 1712, 105 + 6 * math.sin(t * 3.2), 17, INK, sw=0, extra=' opacity="0.2"'))
            parts.append(speed_lines(t))
            parts.append(grp(draw_jolly(js), jx, jy))
            parts.append(blast(t, jx + 190, jy + 30, T_SKID))
        parts.append(bonk(t))
        parts.append(phone(t))
    parts.append(cta_chip(t))
    if CAPTIONS:
        parts.append(caption_layer(t))
    for d in DIALOGUE:
        parts.append(bubble(d, t))
    parts.append(vignette())
    dx, dy, sc = camera(t)
    cam = '<g transform="translate(%s %s) translate(540 1000) scale(%s) translate(-540 -1000)">%s</g>' % (
        n(dx), n(dy), n(sc), "".join(parts))
    top = portal(t) + swipe(t) + endcard(t)
    w, h = int(W * scale), int(H * scale)
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 1080 1920">%s%s</svg>'
            % (w, h, cam, top))


# ============================================================================
#                      VOICES, MUSIC AND SOUND EFFECTS
# ============================================================================
import asyncio
import json
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path

SR = 44100
BOY_VOICE = "en-US-AnaNeural"
JOLLY_VOICE = "en-US-GuyNeural"


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def ffprobe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def tts_clip(text, speaker, rate_pct, path):
    """one voice clip; Microsoft Edge neural voices first (3 tries), gTTS only as a last resort"""
    voice = BOY_VOICE if speaker == "boy" else JOLLY_VOICE
    pitch = "+0Hz" if speaker == "boy" else "+12Hz"
    rate = "%+d%%" % (rate_pct + (4 if speaker == "jolly" else 0))
    last = ""
    for attempt in range(3):
        try:
            import edge_tts

            async def go():
                await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(str(path))
            asyncio.run(go())
            if Path(path).exists() and Path(path).stat().st_size > 1000:
                return "edge"
        except Exception as exc:
            last = str(exc)[:80]
            __import__("time").sleep(1.5 * (attempt + 1))
    print("  WARNING: Edge voice failed 3 times (%s) - using the plainer gTTS voice for this line" % last)
    from gtts import gTTS
    gTTS(text=text, lang="en", tld="com" if speaker == "boy" else "co.uk").save(str(path))
    return "gtts"


def silent_clip(text, speaker, rate_pct, path):
    dur = max(1.0, len(text) * 0.066) / (1 + rate_pct / 100.0)
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "%.2f" % dur, str(path)])
    return "silent"


def fake_clip(text, speaker, rate_pct, path):
    dur = max(1.0, len(text) * 0.066) / (1 + rate_pct / 100.0)
    f = 260 if speaker == "boy" else 170
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=%d:d=%.2f" % (f, dur), str(path)])
    return "fake"


ROBOT_FX = False          # optional metallic ring on Jolly (off by default: it sounds like a delay)


def tidy_clip(mp3, speaker, trim=True):
    """cut the silence at the start and end (so speech begins exactly on time), clean and level the voice"""
    wav = Path(mp3).with_suffix(".wav")
    if trim:
        af = ("silenceremove=start_periods=1:start_threshold=-52dB:start_silence=0.01,"
              "areverse,silenceremove=start_periods=1:start_threshold=-52dB:start_silence=0.04,areverse,"
              "highpass=f=70,acompressor=threshold=0.1:ratio=3:attack=5:release=60:makeup=1.6")
        if ROBOT_FX and speaker == "jolly":
            af += ",aecho=0.8:0.6:6:0.25"
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-ar", str(SR), "-ac", "1", "-af", af, str(wav)]
    else:
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-ar", str(SR), "-ac", "1", str(wav)]
    run(cmd)
    return wav


def speed_up(wav, factor):
    """smooth speed-up that keeps the pitch (used only for the gTTS backup voice)"""
    tmp = Path(str(wav) + ".fast.wav")
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-af", "atempo=%.3f" % min(1.5, factor), str(tmp)])
    tmp.replace(wav)
    return wav


def make_voices(out_dir, fake=False, silent=False):
    """creates every clip, trims it, fits it into its time window and fills in DIALOGUE start/end"""
    vdir = Path(out_dir) / "voice_parts"
    vdir.mkdir(parents=True, exist_ok=True)
    engines = {}
    for lid, who, spoken, bub, t_start, t_end in LINES:
        path = vdir / (lid + ".mp3")
        window = t_end - t_start
        who2 = "boy" if who == "boy" else "jolly"
        dur, eng, wav = None, None, None
        for rate in (0, 6, 12, 20):
            eng = (silent_clip if silent else fake_clip if fake else tts_clip)(spoken, who2, rate, path)
            wav = tidy_clip(path, who2, trim=(eng != "silent"))
            dur = ffprobe_duration(wav)
            if dur <= window + 0.03 or eng == "gtts":
                break
            print("  %s is %.1fs, window %.1fs -> a little faster" % (lid, dur, window))
        if eng == "gtts" and dur > window:
            wav = speed_up(wav, dur / window)
            dur = ffprobe_duration(wav)
        if dur > window + 0.03:
            print("  WARNING: %s runs %.1fs over its window" % (lid, dur - window))
        engines[eng] = engines.get(eng, 0) + 1
        print("%-3s %-6s %5.1fs-%5.1fs (%s)" % (lid, who, t_start, t_start + dur, eng))
        for d in DIALOGUE:
            if d["id"] == lid:
                d["start"], d["end"] = t_start, t_start + dur
    print("voice engines used:", engines)
    if engines.get("gtts"):
        print("WARNING: some lines used the plainer backup voice. Run again later, or check the edge-tts package is up to date.")
    return vdir


def read_wav_mono(path):
    import numpy as np
    with wave.open(str(path), "rb") as w:
        raw = w.readframes(w.getnframes())
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return arr


def voice_track(vdir):
    """all voice lines placed at their start times (6 ms fades so nothing clicks)"""
    import numpy as np
    N = int(DUR * SR)
    voice = np.zeros(N, dtype=np.float32)
    for d in DIALOGUE:
        clip = read_wav_mono(Path(vdir) / (d["id"] + ".wav")).copy()
        nf = int(0.006 * SR)
        if len(clip) > 4 * nf:
            clip[:nf] *= np.linspace(0, 1, nf)
            clip[-nf:] *= np.linspace(1, 0, nf)
        i = int(d["start"] * SR)
        j = min(N, i + len(clip))
        if i < N:
            voice[i:j] += clip[: j - i]
    return voice


def synth_all(vdir, fake=False):
    import numpy as np
    rng = np.random.RandomState(7)
    N = int(DUR * SR)

    def tt(d):
        return np.arange(int(d * SR)) / SR

    def add(buf, t0, sig, g=1.0):
        i = int(t0 * SR)
        if i >= len(buf) or i < 0:
            return
        j = min(len(buf), i + len(sig))
        buf[i:j] += sig[: j - i] * g

    def lp(x, k):
        return np.convolve(x, np.ones(k) / k, mode="same")

    def noise(d):
        return rng.uniform(-1, 1, int(d * SR))

    # ----- instruments
    def kick():
        t = tt(0.32)
        f = 46 + 120 * np.exp(-t * 26)
        ph = 2 * np.pi * np.cumsum(f) / SR
        return np.sin(ph) * np.exp(-t * 9) * 1.1

    def clap():
        n_ = noise(0.2)
        n_ = lp(n_, 3) - lp(n_, 40)
        t = tt(0.2)
        env = np.exp(-t * 28) + 0.8 * np.exp(-np.clip(t - 0.012, 0, None) * 28) * (t > 0.012) + 0.6 * np.exp(-np.clip(t - 0.024, 0, None) * 28) * (t > 0.024)
        return n_ * env * 1.2

    def hat(open_=False):
        d = 0.22 if open_ else 0.06
        n_ = noise(d)
        n_ = n_ - lp(n_, 6)
        return n_ * np.exp(-tt(d) * (16 if open_ else 70)) * 0.7

    def bass(freq, d=0.22):
        t = tt(d)
        saw = 2 * ((freq * t) % 1.0) - 1
        saw = lp(saw, 14)
        return (0.6 * saw + 0.6 * np.sin(2 * np.pi * freq * t)) * np.minimum(1, t / 0.006) * np.exp(-t * 7)

    def pluck(freq, d=0.2):
        t = tt(d)
        sq = np.sign(np.sin(2 * np.pi * freq * t)) * 0.35 + np.sin(2 * np.pi * freq * 2 * t) * 0.2
        return lp(sq, 5) * np.exp(-t * 15) * np.minimum(1, t / 0.003)

    def stab(freqs, d=0.25):
        t = tt(d)
        sig = np.zeros_like(t)
        for f in freqs:
            for det in (0.994, 1.006):
                sig += (2 * ((f * det * t) % 1.0) - 1) * 0.12
        return lp(sig, 8) * np.exp(-t * 11) * np.minimum(1, t / 0.004)

    def tick(freq=1700, d=0.03):
        t = tt(d)
        return np.sin(2 * np.pi * freq * t) * np.exp(-t * 140)

    def woodblock(freq=880):
        t = tt(0.12)
        return (np.sin(2 * np.pi * freq * t) + 0.5 * np.sin(2 * np.pi * freq * 2.4 * t)) * np.exp(-t * 38) * 0.6

    def whoosh(d=0.8, up=True):
        n_ = noise(d)
        t = tt(d)
        env = np.sin(np.pi * np.clip(t / d, 0, 1)) ** 1.5
        k1, k2 = (40, 4) if up else (4, 40)
        a = lp(n_, int(np.interp(0.5, [0, 1], [k1, k2])))
        mix = np.linspace(0, 1, len(t))
        sig = lp(n_, 30) * (1 - mix) + lp(n_, 4) * mix
        return sig * env * 1.5

    def thud():
        t = tt(0.4)
        f = 70 * np.exp(-t * 6) + 35
        return (np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 11) * 1.2 + lp(noise(0.4), 20) * np.exp(-t * 30) * 0.8)

    def bonk():
        t = tt(0.35)
        f = 520 * np.exp(-t * 6) + 200
        return (np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 10) + 0.4 * np.sin(2 * np.pi * 1180 * t) * np.exp(-t * 25)) * 0.9

    def boing():
        t = tt(0.6)
        f = 260 * (1 + 0.9 * np.exp(-t * 4.5) * np.abs(np.cos(2 * np.pi * 6.5 * t)))
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 4.5) * 0.8

    def pop_():
        t = tt(0.1)
        f = 900 * np.exp(-t * 28) + 260
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 34) * 0.8

    def ding():
        t = tt(1.1)
        return (np.sin(2 * np.pi * 1318 * t) + 0.5 * np.sin(2 * np.pi * 1975 * t) + 0.25 * np.sin(2 * np.pi * 2637 * t)) * np.exp(-t * 4.0) * 0.5

    def sparkle():
        t = tt(0.5)
        sig = np.zeros_like(t)
        for k, f in enumerate((2093, 2637, 3136, 3951)):
            st = int(k * 0.05 * SR)
            sig[st:] += np.sin(2 * np.pi * f * t[: len(t) - st]) * np.exp(-t[: len(t) - st] * 9) * 0.3
        return sig

    def crash():
        n_ = noise(1.6)
        n_ = n_ - lp(n_, 5)
        return n_ * np.exp(-tt(1.6) * 2.6) * 0.8

    # ----- music
    music = np.zeros(N, dtype=np.float32)
    BAR = BEAT * 4
    chords = [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)]        # Am F C G

    def mf(m):
        return 440.0 * 2 ** ((m - 69) / 12.0)

    nbars = int(DUR / BAR) + 1
    step = BEAT / 4
    for b in range(nbars):
        tb = b * BAR
        ch = chords[b % 4]
        root = ch[0] - 12
        intro = tb + BAR <= DROP + 1e-6
        for s_ in range(16):
            tt_ = tb + s_ * step
            if tt_ >= DUR - 0.05:
                break
            if intro:
                if s_ % 2 == 0:
                    add(music, tt_, hat(), 0.18)
                if s_ % 4 == 0:
                    add(music, tt_, woodblock(880 if (s_ // 4) % 2 == 0 else 660), 0.22)
                if s_ in (0, 8):
                    add(music, tt_, bass(mf(root), 0.3), 0.55)
                if s_ in (6, 14):
                    add(music, tt_, pluck(mf(ch[(s_ // 6) % 3] + 12), 0.2), 0.35)
            else:
                if s_ % 4 == 0:
                    add(music, tt_, kick(), 0.95)
                if s_ in (4, 12):
                    add(music, tt_, clap(), 0.55)
                add(music, tt_, hat(open_=(s_ % 4 == 2)), 0.30 if s_ % 2 else 0.4)
                if s_ in (0, 3, 6, 8, 11, 14):
                    add(music, tt_, bass(mf(root + (12 if s_ in (6, 14) else 0)), 0.2), 0.6)
                arp = ch[(s_ * 2 // 2) % 3] + 12 * (1 + (s_ // 4) % 2)
                add(music, tt_, pluck(mf(arp), 0.16), 0.30)
                if s_ in (2, 6, 10, 14):
                    add(music, tt_, stab([mf(m + 12) for m in ch]), 0.20)
    # riser + snare roll before the drop
    add(music, DROP - 2.0, whoosh(2.0, True), 0.55)
    for i in range(16):
        tr = DROP - 1.0 + i * (0.062 - 0.0025 * i)
        add(music, tr, clap(), 0.18 + 0.025 * i)
    add(music, DROP, crash(), 0.6)
    add(music, T_END, crash(), 0.55)
    add(music, DUR - 0.62, crash(), 0.5)
    mx = np.max(np.abs(music)) or 1.0
    music = music / mx * 0.8

    # ----- voices
    voice = voice_track(vdir)
    # duck the music while somebody talks
    env = np.zeros(N, dtype=np.float32)
    for d in DIALOGUE:
        env[int(d["start"] * SR): int(d["end"] * SR)] = 1.0
    env = lp(env, int(0.18 * SR))
    music = music * (1 - 0.62 * np.clip(env, 0, 1))

    # ----- sound effects
    sfx = np.zeros(N, dtype=np.float32)
    add(sfx, T_THROW - 0.35, whoosh(0.5, True), 0.6)
    add(sfx, T_HIT, thud(), 0.9)
    add(sfx, T_HIT, bonk(), 0.7)
    for k in range(4):
        add(sfx, T_HIT + 0.45 + k * 0.16, sparkle(), 0.25)
    add(sfx, T_ZOOM - 0.1, whoosh(1.0, True), 0.8)
    add(sfx, T_SKID, boing(), 0.8)
    add(sfx, T_SKID, thud(), 0.5)
    for d in DIALOGUE:
        if d["text"]:
            add(sfx, d["start"] - 0.05, pop_(), 0.35)
    # portal into Calculator World, one whoosh + pop per zone, word-slams, portal back
    add(sfx, T_P1 - 0.1, whoosh(1.2, True), 0.9)
    add(sfx, T_P1_MID, sparkle(), 0.5)
    for k in range(6):
        add(sfx, T_W0 + k * ZONE - 0.25, whoosh(0.45, True), 0.5)
        add(sfx, T_W0 + k * ZONE + 0.1, pop_(), 0.45)
        add(sfx, T_W0 + k * ZONE + 1.25, ding(), 0.25)
    for tw in (T_BURST + 0.05, T_BURST + 1.1, T_BURST + 2.2):
        add(sfx, tw, thud(), 1.0)
        add(sfx, tw, crash(), 0.35)
    add(sfx, T_P2 - 0.1, whoosh(1.2, False), 0.9)
    add(sfx, T_PHONE_IN, whoosh(0.5, True), 0.4)
    nch = 11
    for i in range(nch):
        add(sfx, T_TYPE0 + i * (1.7 / nch), tick(1500 + 120 * (i % 3)), 0.5)
    add(sfx, T_TAP, tick(900, 0.05), 0.9)
    for i in range(3):
        add(sfx, T_STEPS + 0.35 * i, pop_(), 0.3)
    add(sfx, T_RESULT, ding(), 0.9)
    add(sfx, T_RESULT, sparkle(), 0.6)
    add(sfx, T_RESULT + 0.35, boing(), 0.6)
    add(sfx, T_SWIPE, whoosh(0.9, True), 0.9)
    add(sfx, T_END + 0.1, sparkle(), 0.6)

    mix = voice * 1.0 + music * 0.55 + sfx * 0.75
    fade = np.ones(N, dtype=np.float32)
    nf = int(0.5 * SR)
    fade[-nf:] = np.linspace(1, 0, nf)
    mix *= fade
    pk = float(np.max(np.abs(mix))) or 1.0
    mix = np.tanh(mix / pk * 1.15) * 0.92
    return mix


def write_wav(path, arr):
    import numpy as np
    pcm = (np.clip(arr, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


# ============================================================================
#                               RENDERING
# ============================================================================
def render_cairo(indices, outdir, scale, fps):
    import cairosvg
    for i in indices:
        svg = frame_svg(i / float(fps), scale)
        cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=str(Path(outdir) / ("f_%05d.png" % i)))


def _open_page(browser, w, h):
    """blank Chromium page with your site's font loaded (if one was given)"""
    page = browser.new_page(viewport={"width": w, "height": h})
    page.set_content("<html><head><meta charset='utf-8'><style>html,body{margin:0;background:#000;overflow:hidden}svg{display:block}%s</style></head>"
                     "<body><div id='c'></div></body></html>" % FONT_CSS)
    if FONT_FAMILY:
        page.evaluate("fam => Promise.all([document.fonts.load('700 40px \"' + fam + '\"'), document.fonts.load('400 40px \"' + fam + '\"')])", FONT_FAMILY)
    return page


def render_chromium(indices, outdir, scale, fps):
    from playwright.sync_api import sync_playwright
    w, h = int(W * scale), int(H * scale)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = _open_page(browser, w, h)
        for i in indices:
            svg = frame_svg(i / float(fps), scale)
            page.evaluate("s => { document.getElementById('c').innerHTML = s; }", svg)
            page.screenshot(path=str(Path(outdir) / ("f_%05d.png" % i)), type="png")
        browser.close()


def apply_config(cfg):
    global COMIC_BUBBLES, CAPTIONS
    CAPTIONS = bool(cfg.get("captions"))
    if cfg.get("font_family"):
        set_font(cfg["font_family"], cfg.get("font_files"))
    if cfg.get("logo"):
        set_logo(cfg["logo"], cfg.get("logo_has_name", False))
    COMIC_BUBBLES = bool(cfg.get("comic_bubbles"))


def autodetect(args):
    """finds logo.* and fonts/* next to the script (or use --logo / --font-file / --font-family)"""
    here = Path(__file__).resolve().parent
    cfg = {"logo_has_name": args.logo_has_name, "comic_bubbles": args.comic_bubbles}
    logo = args.logo
    if not logo:
        for ext in (".svg", ".png", ".jpg", ".jpeg"):
            for base in (Path.cwd(), here):
                if (base / ("logo" + ext)).exists():
                    logo = str(base / ("logo" + ext))
                    break
            if logo:
                break
    cfg["logo"] = logo
    files = [f for f in (args.font_file or "").split(",") if f.strip()]
    if not files:
        for base in (Path.cwd() / "fonts", here / "fonts"):
            if base.is_dir():
                found = sorted(p for p in base.iterdir() if p.suffix.lower() in _FONT_FORMATS)
                if found:
                    files = [str(p) for p in found[:2]]
                    break
    if len(files) == 2 and "bold" in Path(files[0]).name.lower():
        files = files[::-1]                      # regular first, bold second
    fam = args.font_family
    if files and not fam:
        ft = Path(files[0]).parent / "family.txt"          # optional: first line = the font's name
        if ft.exists() and ft.read_text(encoding="utf-8").strip():
            fam = ft.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    if files and not fam:
        fam = re.split(r"[-_ ]", Path(files[0]).stem)[0]
    cfg["font_family"], cfg["font_files"] = fam, files
    print("brand: logo =", logo or "(built-in HC badge)", "| font =", fam or "(comic default)", "| font files =", [Path(f).name for f in files])
    return cfg


def _worker(args):
    renderer, indices, outdir, scale, fps, dialogue, cfg = args
    apply_config(cfg)
    DIALOGUE[:] = dialogue          # worker processes need the real voice timing too
    (render_chromium if renderer == "chromium" else render_cairo)(indices, outdir, scale, fps)
    return len(indices)


def pick_renderer(pref):
    if pref in ("chromium", "cairo"):
        return pref
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch()
            b.close()
        return "chromium"
    except Exception:
        pass
    try:
        import cairosvg  # noqa
        return "cairo"
    except Exception:
        sys.exit("No renderer found. Run setup (playwright) or: python -m pip install cairosvg")


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Humpy Calculator cartoon ad")
    ap.add_argument("--out", default="output")
    ap.add_argument("--scale", type=float, default=1.0, help="1.0 = 1080x1920, 0.5 = quick preview")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--stills", default="", help="comma list of seconds, e.g. 5,12.4,30 -> PNG previews only")
    ap.add_argument("--renderer", default="auto", choices=["auto", "chromium", "cairo"])
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--fake-voice", action="store_true", help="test mode: beeps instead of speech")
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--silent-voice", action="store_true", help="preview mode: music and effects only, no speech")
    ap.add_argument("--voice-only", action="store_true", help="only make the voices (output/voice_only.mp3) so you can listen quickly")
    ap.add_argument("--boy-voice", default="", help="Edge voice for the boy, e.g. en-US-AnaNeural")
    ap.add_argument("--jolly-voice", default="", help="Edge voice for Jolly, e.g. en-US-GuyNeural")
    ap.add_argument("--robot-voice", action="store_true", help="add a metallic ring to Jolly's voice (can sound like an echo)")
    ap.add_argument("--captions", action="store_true", help="burn the spoken words in as subtitles")
    ap.add_argument("--logo", default="", help="path to your Humpy logo (png/jpg/svg). Default: logo.* next to the script")
    ap.add_argument("--logo-has-name", action="store_true", help="the logo file already contains the words Humpy Calculator")
    ap.add_argument("--font-family", default="", help="name of your site's font, e.g. Poppins")
    ap.add_argument("--font-file", default="", help="font file(s) to embed: one file, or regular,bold. Default: fonts/ folder")
    ap.add_argument("--comic-bubbles", action="store_true", help="keep the comic font in speech bubbles")
    args = ap.parse_args()
    cfg = autodetect(args)
    cfg["captions"] = args.captions
    apply_config(cfg)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    global BOY_VOICE, JOLLY_VOICE, ROBOT_FX
    BOY_VOICE = args.boy_voice or BOY_VOICE
    JOLLY_VOICE = args.jolly_voice or JOLLY_VOICE
    ROBOT_FX = bool(args.robot_voice)
    if args.voice_only:
        vdir = make_voices(out, fake=args.fake_voice)
        write_wav(out / "voice_only.wav", voice_track(vdir) * 0.9)
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out / "voice_only.wav"), "-b:a", "192k", str(out / "voice_only.mp3")])
        print("DONE: %s  (both voices at their real times, no music)" % (out / "voice_only.mp3"))
        return
    renderer = pick_renderer(args.renderer)
    print("renderer:", renderer)

    if args.stills:
        for tsec in [float(x) for x in args.stills.split(",") if x.strip()]:
            p = out / ("still_%05.1f.png" % tsec)
            if renderer == "cairo":
                import cairosvg
                cairosvg.svg2png(bytestring=frame_svg(tsec, args.scale).encode("utf-8"), write_to=str(p))
            else:
                from playwright.sync_api import sync_playwright
                with sync_playwright() as pw:
                    b = pw.chromium.launch()
                    pg = _open_page(b, int(W * args.scale), int(H * args.scale))
                    pg.evaluate("s => { document.getElementById('c').innerHTML = s; }", frame_svg(tsec, args.scale))
                    pg.screenshot(path=str(p))
                    b.close()
            print("saved", p)
        return

    # 1. voices (fills in the real timing of every line)
    t_start = __import__("time").time()
    vdir = make_voices(out, fake=args.fake_voice or args.silent_voice, silent=args.silent_voice)
    json.dump(DIALOGUE, open(out / "dialogue.json", "w"), indent=1)
    # 2. music + effects + voices mixed
    audio = out / "audio.wav"
    if not args.no_audio:
        print("mixing music and sound effects...")
        write_wav(audio, synth_all(vdir, fake=args.fake_voice or args.silent_voice))
    # 3. frames
    fdir = out / "frames"
    shutil.rmtree(fdir, ignore_errors=True)
    fdir.mkdir()
    total = int(round(DUR * args.fps))
    workers = args.workers or min(4, max(1, os.cpu_count() or 1))
    chunks = [list(range(w, total, workers)) for w in range(workers)]
    print("rendering %d frames with %d worker(s)..." % (total, workers))
    jobs = [(renderer, c, str(fdir), args.scale, args.fps, DIALOGUE, cfg) for c in chunks]
    if workers == 1:
        _worker(jobs[0])
    else:
        import multiprocessing as mp
        with mp.get_context("spawn").Pool(workers) as pool:
            pool.map(_worker, jobs)
    got = len(list(fdir.glob("f_*.png")))
    if got != total:
        sys.exit("ERROR: expected %d frames, found %d" % (total, got))
    # 4. video
    final = out / "humpy_cartoon_ad.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(args.fps), "-i", str(fdir / "f_%05d.png")]
    if not args.no_audio:
        cmd += ["-i", str(audio)]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p"]
    if not args.no_audio:
        cmd += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += ["-movflags", "+faststart", str(final)]
    run(cmd)
    print("DONE: %s  (%.1f s long, made in %.0f s)" % (final, ffprobe_duration(final), __import__("time").time() - t_start))


if __name__ == "__main__":
    main()
