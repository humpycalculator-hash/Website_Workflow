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
    for i, line in enumerate(scr):
        sz = 34 if len(scr) == 1 else 26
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
DUR = 55.0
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
    ("j1", "jolly", "Hi there! I'm Jolly! Don't worry. Just visit Humpy Calculator dot com!",
     "I'm Jolly!\nVisit HumpyCalculator.com", 17.4, 23.0),
    ("b4", "boy", "Humpy Calculator? What can it do?", "What can\nit do?", 23.4, 26.0),
    ("j2", "jolly", "It has lots of useful online calculators!", None, 26.4, 29.4),
    ("j3", "jolly", "Math, physics, chemistry, finance, health, and unit converters!", None, 29.8, 34.6),
    ("j4", "jolly", "Quick results, plus step by step help. And it's totally free!", None, 35.0, 39.2),
    ("j5", "jolly", "Watch! Let's solve your problem. Type it in, then tap calculate!", None, 39.6, 43.4),
    ("b6", "boy", "x equals twenty-four! I did it!", "x = 24!\nI did it!", 46.7, 49.3),
    ("j6", "jolly", "Humpy Calculator. Compute anything, understand everything!", None, 50.2, 54.8),
]
DIALOGUE = [dict(id=l[0], speaker=l[1], text=l[3], start=l[4], end=min(l[5], l[4] + len(l[2]) * 0.068)) for l in LINES]

# key moments (seconds)
T_THROW, T_HIT = 10.9, 12.35
T_ZOOM, T_SKID = 15.0, 16.0
T_CARD1, T_CARD2, T_CARD3, T_CARDS_OUT = 26.4, 29.8, 35.0, 39.3
T_PHONE_IN, T_TYPE0, T_TAP, T_STEPS, T_RESULT, T_PHONE_OUT = 39.7, 40.4, 43.0, 43.5, 46.2, 49.3
T_SWIPE = 49.2          # bars start; scene changes at T_SWIPE + 0.4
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
        if 40.0 < t < T_RESULT:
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
    if 26.2 < t < T_CARDS_OUT:                             # presents the cards, points up
        k = smooth(ramp(t, 26.2, 26.7)) * (1 - smooth(ramp(t, T_CARDS_OUT - 0.4, T_CARDS_OUT)))
        wob = 14 * math.sin(t * 6)
        S["arm_l"] = pose_mix(REST_L, [(-112, -50), (-195, -150), (-215 + wob, -290)], k)
        S["arm_r"] = pose_mix(REST_R, [(112, -50), (195, -150), (215 - wob, -290)], k * (1 if t > T_CARD3 - 0.3 else 0.0))
    if T_CARD3 + 1.0 < t < T_CARDS_OUT:
        S["screen"] = ["FREE!"]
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


def cards(t):
    if t < T_CARD1 or t > T_CARDS_OUT + 0.6:
        return ""
    out = []
    pulse = beat_pulse(t)
    # card 1
    x = slide_x(t, T_CARD1, T_CARDS_OUT, -1)
    c = rect(60, 90, 960, 160, "#1fb3c8", rx=40, sw=9)
    c += label(540, 166, "USEFUL ONLINE", 60, "#ffffff", sw=7)
    c += label(540, 228, "CALCULATORS", 60, "#ffffff", sw=7)
    out.append(grp(_shift(c, 540, 170), 540 + x, 170, 0, 1 + 0.015 * pulse))
    # card 2: the six categories
    x = slide_x(t, T_CARD2, T_CARDS_OUT, +1)
    c = rect(60, 268, 960, 362, "#fff3d6", rx=40, sw=9)
    for i, (name, glyph, col) in enumerate(CATS):
        px = 220 + (i % 3) * 320
        py = 362 + (i // 3) * 162
        ps = pop_scale(t, T_CARD2 + 0.5 + 0.18 * i, T_CARDS_OUT)
        if ps is None:
            continue
        b = circ(0, 0, 50, col, sw=8)
        if glyph in ("heart", "arrows"):
            b += grp(icon(glyph), 0, 0, 0, 0.95)
        else:
            gs = 54 if len(glyph) == 1 else 32
            b += label(0, gs * 0.33, glyph, gs, "#ffffff", sw=6)
        b += label(0, 90, name, 28, INK)
        c += grp(b, px, py, 0, ps[0], ps[1])
    out.append(grp(_shift(c, 540, 450), 540 + x, 450, 0, 1 + 0.012 * pulse))
    # card 3
    x = slide_x(t, T_CARD3, T_CARDS_OUT, -1)
    c = rect(60, 648, 960, 152, "#34c759", rx=40, sw=9)
    c += label(540, 712, "QUICK RESULTS +", 54, "#ffffff", sw=7)
    c += label(540, 776, "STEP-BY-STEP HELP", 54, "#ffffff", sw=7)
    fs = pop_scale(t, T_CARD3 + 0.9, T_CARDS_OUT)
    if fs:
        burst = []
        for i in range(16):
            a = math.pi / 8 * i
            r = 92 if i % 2 == 0 else 62
            burst.append((r * math.cos(a), r * math.sin(a)))
        b = poly(burst, "#ffd93b", sw=6) + label(0, 14, "FREE", 40, INK)
        c += grp(b, 972, 668, 12 + 3 * math.sin(t * 5), fs[0] * 0.62, fs[1] * 0.62)
    out.append(grp(_shift(c, 540, 724), 540 + x, 724, 0, 1 + 0.015 * pulse))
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
        mw, mh = (800, 520) if LOGO_HAS_NAME else (520, 330)
        lw, lh = logo_fit(mw, mh)
        cy_ = 700 if LOGO_HAS_NAME else 520
        badge = rect(-lw / 2 - 50, -lh / 2 - 50, lw + 100, lh + 100, "#ffffff", rx=70, sw=10) + logo_image(0, 0, mw, mh)
        out.append(grp(badge, 540, cy_, 4 * math.sin(t * 2.2), k * (1 + 0.04 * p), k * (1 - 0.03 * p)))
        if not LOGO_HAS_NAME:
            out.append(grp(label(0, 0, "HUMPY", 150, "#ffffff", sw=14), 540, 835, 0, k2 * (1 + 0.03 * p), k2 * (1 - 0.03 * p)))
            out.append(grp(label(0, 0, "CALCULATOR", 92, "#ffd93b", sw=11), 540, 940, 0, k3, k3))
    else:
        logo = circ(0, 0, 150, "#ffffff", sw=12) + circ(0, 0, 118, "#1fb3c8", sw=8) + label(0, 40, "HC", 120, "#ffffff", sw=10)
        out.append(grp(logo, 540, 480, 6 * math.sin(t * 2.2), k * (1 + 0.05 * p), k * (1 - 0.04 * p)))
        out.append(grp(label(0, 0, "HUMPY", 210, "#ffffff", sw=18), 540, 800, 0, k2 * (1 + 0.03 * p), k2 * (1 - 0.03 * p)))
        out.append(grp(label(0, 0, "CALCULATOR", 120, "#ffd93b", sw=14), 540, 945, 0, k3, k3))
    # browser bar with the address typed in
    url = "humpycalculator.com"
    nchar = int(clamp((t - (T_END + 1.0)) / 1.0) * len(url) + 0.001)
    k4 = out_back(ramp(t, T_END + 0.9, T_END + 1.4))
    bar = rect(-400, -50, 800, 100, "#ffffff", rx=50, sw=9)
    bar += logo_image(-345, 0, 62, 62) if LOGO else circ(-350, 0, 20, "#34c759", sw=5)
    cur = "|" if int(t * 3) % 2 == 0 and nchar < len(url) else ""
    bar += label(-310, 20, url[:nchar] + cur, 54, INK, anchor="start")
    out.append(grp(bar, 540, 1080, 0, k4 * (1 + 0.02 * p), k4))
    k5 = smooth(ramp(t, T_END + 2.2, T_END + 2.8))
    out.append(grp(label(0, 0, "COMPUTE ANYTHING.", 64, "#ffffff", sw=6) + label(0, 76, "UNDERSTAND EVERYTHING.", 64, "#ffffff", sw=6), 540, 1230, 0, 1, 1, op=k5))
    # the two friends wave from the bottom
    bx = 270
    bs = dict(mouth="smile", brow=(-8, -4), arm_l=LAP_L, arm_r=[(105, -270), (215, -380), (205 + 25 * math.sin(t * 11), -520)], pupil=(0, 0), blink=blink_amt(t))
    sp = speaking(t, "boy")
    out.append(grp(chair() + draw_boy(bs, with_book=False), bx, 1740, 0, 0.56, extra=''))
    js, _, _, _ = jolly_state(t)
    js = dict(js)
    js["arm_r"] = [(112, -50), (205, -110), (240 + 22 * math.sin(t * 11), -235)]
    js["arm_l"] = REST_L
    js["screen"] = ["HELLO!"]
    jy = 1650 + 14 * math.sin(t * 3.2)
    out.append(grp(draw_jolly(js), 810, jy, 0, 0.7 * (1 + 0.03 * p), 0.7 * (1 - 0.04 * p)))
    return "".join(out)


def camera(t):
    """(dx, dy, scale) : punch-in on the double take, shakes on the big hits"""
    dx = dy = 0.0
    sc = 1.0
    for t0, amp in ((T_HIT, 20), (T_SKID, 26), (T_RESULT + 0.35 + 0.62, 12)):
        if t0 <= t < t0 + 0.6:
            a = amp * math.exp(-7 * (t - t0))
            dx += a * math.sin((t - t0) * 70)
            dy += a * 0.7 * math.cos((t - t0) * 83)
    if T_SKID - 0.2 < t < T_SKID + 1.6:
        k = smooth(ramp(t, T_SKID - 0.2, T_SKID + 0.15)) * (1 - smooth(ramp(t, T_SKID + 0.9, T_SKID + 1.6)))
        sc = 1 + 0.10 * k
    return dx, dy, sc


_BG = None


def frame_svg(t, scale=1.0):
    """the complete SVG for time t (seconds)"""
    global _BG
    if _BG is None:
        _BG = background()
    parts = [_BG]
    fast = ramp(t, 9.6, 9.9) * (1 - ramp(t, T_THROW + 0.2, T_THROW + 0.4))
    parts.append(clock(t, fast))
    parts.append(floating_symbols(t))
    # characters
    bs = boy_state(t)
    parts.append(grp(chair(), BOY_ROOT[0], BOY_ROOT[1]))
    # dust/air puffs on the hits
    parts.append(grp(draw_boy(bs), BOY_ROOT[0], BOY_ROOT[1]))
    parts.append(steam(t, (BOY_ROOT[0], BOY_ROOT[1] - 300)))
    js, vis, jx, jy = jolly_state(t)
    if vis:
        parts.append(speed_lines(t))
        parts.append(grp(draw_jolly(js), jx, jy))
        parts.append(blast(t, jx + 190, jy + 30, T_SKID))
    parts.append(bonk(t))
    parts.append(cards(t))
    parts.append(phone(t))
    for d in DIALOGUE:
        parts.append(bubble(d, t))
    parts.append(vignette())
    dx, dy, sc = camera(t)
    cam = '<g transform="translate(%s %s) translate(540 1000) scale(%s) translate(-540 -1000)">%s</g>' % (
        n(dx), n(dy), n(sc), "".join(parts))
    top = swipe(t) + endcard(t)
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
    """one voice clip; Microsoft Edge neural voices first, gTTS as a backup"""
    voice = BOY_VOICE if speaker == "boy" else JOLLY_VOICE
    pitch = "+0Hz" if speaker == "boy" else "+18Hz"
    try:
        import edge_tts

        async def go():
            await edge_tts.Communicate(text, voice, rate="%+d%%" % (rate_pct + (6 if speaker == "jolly" else 0)), pitch=pitch).save(str(path))
        asyncio.run(go())
        if Path(path).exists() and Path(path).stat().st_size > 1000:
            return "edge"
    except Exception as exc:
        print("  edge-tts failed (%s) - using gTTS" % str(exc)[:70])
    from gtts import gTTS
    gTTS(text=text, lang="en", tld="com" if speaker == "boy" else "co.uk").save(str(path))
    return "gtts"


def fake_clip(text, speaker, rate_pct, path):
    dur = max(1.0, len(text) * 0.066) / (1 + rate_pct / 100.0)
    f = 260 if speaker == "boy" else 170
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=%d:d=%.2f" % (f, dur), str(path)])
    return "fake"


def make_voices(out_dir, fake=False):
    """creates every clip, fits it into its time window and fills in DIALOGUE start/end"""
    vdir = Path(out_dir) / "voice_parts"
    vdir.mkdir(parents=True, exist_ok=True)
    for lid, who, spoken, bub, t_start, t_end in LINES:
        path = vdir / (lid + ".mp3")
        window = t_end - t_start
        dur = None
        for rate in (0, 8, 16, 25):
            eng = (fake_clip if fake else tts_clip)(spoken, "boy" if who == "boy" else "jolly", rate, path)
            dur = ffprobe_duration(path)
            if dur <= window:
                break
            print("  %s is %.1fs, window %.1fs -> faster" % (lid, dur, window))
        if dur > window:
            print("  WARNING: %s still %.1fs too long" % (lid, dur - window))
        print("%-3s %-6s %5.1fs-%5.1fs (%s)" % (lid, who, t_start, t_start + dur, eng))
        for d in DIALOGUE:
            if d["id"] == lid:
                d["start"], d["end"] = t_start, t_start + dur
    return vdir


def read_wav_mono(path):
    import numpy as np
    with wave.open(str(path), "rb") as w:
        raw = w.readframes(w.getnframes())
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return arr


def load_clip(path, robot=False):
    """decode any audio file to 44.1 kHz mono floats (robot=True adds a light metallic echo)"""
    wav = str(path) + ".wav"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-ar", str(SR), "-ac", "1"]
    if robot:
        cmd += ["-af", "aecho=0.75:0.7:9:0.35,treble=g=3"]
    run(cmd + [wav])
    return read_wav_mono(wav)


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
    voice = np.zeros(N, dtype=np.float32)
    for d in DIALOGUE:
        clip = load_clip(Path(vdir) / (d["id"] + ".mp3"), robot=(d["speaker"] == "jolly" and not fake))
        add(voice, d["start"], clip, 1.0)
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
    for tc in (T_CARD1, T_CARD2, T_CARD3):
        add(sfx, tc, whoosh(0.45, True), 0.45)
        add(sfx, tc + 0.4, pop_(), 0.4)
    for i in range(6):
        add(sfx, T_CARD2 + 0.5 + 0.18 * i, pop_(), 0.25)
    add(sfx, T_CARDS_OUT, whoosh(0.45, False), 0.4)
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
    global COMIC_BUBBLES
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
    ap.add_argument("--logo", default="", help="path to your Humpy logo (png/jpg/svg). Default: logo.* next to the script")
    ap.add_argument("--logo-has-name", action="store_true", help="the logo file already contains the words Humpy Calculator")
    ap.add_argument("--font-family", default="", help="name of your site's font, e.g. Poppins")
    ap.add_argument("--font-file", default="", help="font file(s) to embed: one file, or regular,bold. Default: fonts/ folder")
    ap.add_argument("--comic-bubbles", action="store_true", help="keep the comic font in speech bubbles")
    args = ap.parse_args()
    cfg = autodetect(args)
    apply_config(cfg)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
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
    vdir = make_voices(out, fake=args.fake_voice)
    json.dump(DIALOGUE, open(out / "dialogue.json", "w"), indent=1)
    # 2. music + effects + voices mixed
    audio = out / "audio.wav"
    if not args.no_audio:
        print("mixing music and sound effects...")
        write_wav(audio, synth_all(vdir, fake=args.fake_voice))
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
