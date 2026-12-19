#!/usr/bin/env python3
"""
Downloads your real Humpy logo and site font from the live website, for the cartoon ad.

    python cartoon-ad/fetch_brand.py https://www.humpycalculator.com/

It never overwrites files you put in the repo yourself:
  cartoon-ad/logo.png|svg|jpg      is only downloaded if none exists
  cartoon-ad/fonts/*               is only downloaded if the folder is empty
Every problem is reported but never stops the workflow (the ad falls back to the built-in look).
"""
import io
import os
import re
import sys
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = sys.argv[1] if len(sys.argv) > 1 else "https://www.humpycalculator.com/"
UA = "Mozilla/5.0 (X11; Linux x86_64) HumpyAdBot/1.0"
ICON_FONT_WORDS = ("icon", "awesome", "material", "symbol", "glyph", "emoji")


def get(url, binary=False, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    return data if binary else data.decode("utf-8", "ignore")


# ------------------------------------------------------------------ page parser
class Page(HTMLParser):
    def __init__(self, html=""):
        super().__init__(convert_charrefs=True)
        self.imgs, self.links, self.metas, self.styles = [], [], {}, []
        self.depth_header = 0
        self._in_style = False
        self._buf = []
        self.html = html
        self._line_starts = [0]
        for m in re.finditer("\n", html):
            self._line_starts.append(m.end())
        self.svgs = []                    # inline <svg> blocks: dict(markup, header, blob)
        self._svg_depth = 0
        self._svg_start = None
        self._svg_info = None

    def _offset(self):
        line, col = self.getpos()
        return self._line_starts[line - 1] + col

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "svg":
            if self._svg_depth == 0:
                self._svg_start = self._offset()
                self._svg_info = dict(header=self.depth_header > 0,
                                      blob=" ".join([a.get("class", ""), a.get("id", ""), a.get("aria-label", ""), a.get("role", "")]).lower())
            self._svg_depth += 1
        if tag in ("header", "nav"):
            self.depth_header += 1
        if tag == "img":
            self.imgs.append(dict(a, header=self.depth_header > 0))
        elif tag == "link":
            self.links.append(a)
        elif tag == "meta":
            key = a.get("property") or a.get("name")
            if key:
                self.metas[key] = a.get("content", "")
        elif tag == "style":
            self._in_style = True
            self._buf = []

    def handle_endtag(self, tag):
        if tag == "svg" and self._svg_depth:
            self._svg_depth -= 1
            if self._svg_depth == 0 and self._svg_start is not None:
                end = self.html.find("</svg>", self._offset())
                if end != -1:
                    self.svgs.append(dict(self._svg_info, markup=self.html[self._svg_start:end + 6]))
                self._svg_start = None
        if tag in ("header", "nav") and self.depth_header:
            self.depth_header -= 1
        if tag == "style" and self._in_style:
            self.styles.append("".join(self._buf))
            self._in_style = False

    def handle_data(self, data):
        if self._in_style:
            self._buf.append(data)


# ------------------------------------------------------------------ logo
def candidate_logos(page, base):
    cands = []
    for im in page.imgs:
        src = im.get("src") or im.get("data-src") or ""
        if not src or src.startswith("data:"):
            continue
        blob = " ".join([src, im.get("alt", ""), im.get("class", ""), im.get("id", "")]).lower()
        score = 0
        if "logo" in blob:
            score += 10
        if "brand" in blob:
            score += 4
        if im.get("header"):
            score += 5
        if "icon" in blob and "logo" not in blob:
            score -= 8
        if src.lower().split("?")[0].endswith(".svg"):
            score += 2
        if score > 0:
            cands.append((score, urllib.parse.urljoin(base, src)))
    for ln in page.links:
        rel = ln.get("rel", "").lower()
        href = ln.get("href", "")
        if not href:
            continue
        if "apple-touch-icon" in rel:
            cands.append((4, urllib.parse.urljoin(base, href)))
        elif "icon" in rel:
            cands.append((3 if href.lower().endswith((".svg", ".png")) else 1, urllib.parse.urljoin(base, href)))
    og = page.metas.get("og:image")
    if og:
        cands.append((2, urllib.parse.urljoin(base, og)))
    seen, out = set(), []
    for sc, u in sorted(cands, key=lambda x: -x[0]):
        if u not in seen:
            seen.add(u)
            out.append((sc, u))
    return out


def sniff(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if b"<svg" in data[:2000].lower() or (data[:5] == b"<?xml" and b"<svg" in data[:6000].lower()):
        return ".svg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data[:4] == b"\x00\x00\x01\x00":
        return ".ico"
    return None


def clean_inline_svg(markup):
    """make an inline <svg> usable as a standalone file"""
    m = markup
    if "xmlns=" not in m[:400]:
        m = m.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    return m.replace("currentColor", "#1c1a3a").replace("currentcolor", "#1c1a3a")


DEFAULT_PATHS = ["/logo.svg", "/logo.png", "/assets/logo.svg", "/assets/logo.png", "/images/logo.svg", "/images/logo.png",
                 "/img/logo.svg", "/img/logo.png", "/static/logo.svg", "/static/logo.png", "/favicon.svg",
                 "/apple-touch-icon.png", "/favicon-192x192.png", "/android-chrome-512x512.png", "/favicon.png", "/favicon.ico"]


def fetch_logo(page, base):
    existing = [p for p in HERE.glob("logo.*") if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".svg")]
    if existing:
        print("logo: using the file already in the repo:", existing[0].name)
        return
    cands = candidate_logos(page, base)
    # inline <svg> blocks (a logo drawn straight into the page): header ones first, 'logo' in name first of all
    svgs = sorted(page.svgs, key=lambda v: -((10 if "logo" in v["blob"] else 0) + (5 if v["header"] else 0)))
    for v in svgs[:3]:
        if len(v["markup"]) > 60 and (v["header"] or "logo" in v["blob"]):
            (HERE / "logo.svg").write_text(clean_inline_svg(v["markup"]), encoding="utf-8")
            print("logo: saved logo.svg taken from the page's inline <svg> (%d characters)" % len(v["markup"]))
            return
    for path in DEFAULT_PATHS:                       # last resort: usual file names
        cands.append((0, urllib.parse.urljoin(base, path)))
    for score, url in cands[:24]:
        try:
            data = get(url, binary=True)
        except Exception as exc:
            print("logo: could not download %s (%s)" % (url, str(exc)[:60]))
            continue
        ext = sniff(data)
        if ext in (".webp", ".ico"):
            try:
                from PIL import Image
                im = Image.open(io.BytesIO(data)).convert("RGBA")
                buf = io.BytesIO()
                im.save(buf, "PNG")
                data, ext = buf.getvalue(), ".png"
            except Exception as exc:
                print("logo: could not convert %s (%s)" % (url, str(exc)[:60]))
                continue
        if ext is None or len(data) < 200:
            print("logo: not a usable image:", url)
            continue
        (HERE / ("logo" + ext)).write_bytes(data)
        print("logo: saved logo%s (%d bytes) from %s (score %d)" % (ext, len(data), url, score))
        return
    print("logo: nothing found on the page - the built-in HC badge will be used")


# ------------------------------------------------------------------ font
def parse_faces(css):
    faces = []
    for block in re.findall(r"@font-face\s*\{([^}]*)\}", css, flags=re.I | re.S):
        fam = re.search(r"font-family\s*:\s*([^;]+);?", block, flags=re.I)
        if not fam:
            continue
        family = fam.group(1).strip().strip("'\"")
        wt = re.search(r"font-weight\s*:\s*([^;]+);?", block, flags=re.I)
        weight = (wt.group(1).strip() if wt else "400").lower()
        style = re.search(r"font-style\s*:\s*([^;]+);?", block, flags=re.I)
        if style and "italic" in style.group(1).lower():
            continue
        ur = re.search(r"unicode-range\s*:\s*([^;]+);?", block, flags=re.I)
        urls = re.findall(r"url\(\s*['\"]?([^)'\"]+)['\"]?\s*\)", block)
        if urls:
            faces.append(dict(family=family, weight=weight, urange=ur.group(1) if ur else "", urls=urls))
    return faces


def weight_value(w):
    w = w.replace("normal", "400").replace("bold", "700")
    nums = [int(x) for x in re.findall(r"\d+", w)]
    return nums or [400]


def is_latin(urange):
    return (not urange) or ("U+0000" in urange.upper()) or ("U+0020" in urange.upper())


def body_family(css):
    m = re.search(r"(?:^|[}\s,])(?:body|html|:root)\s*\{[^}]*?font-family\s*:\s*([^;}]+)", css, flags=re.I | re.S)
    if m:
        first = m.group(1).split(",")[0].strip().strip("'\"")
        return first
    return None


def to_ttf(data):
    """woff/woff2 -> ttf bytes (needs fontTools; brotli for woff2)"""
    from fontTools.ttLib import TTFont
    f = TTFont(io.BytesIO(data))
    f.flavor = None
    out = io.BytesIO()
    f.save(out)
    return out.getvalue()


def internal_name(ttf_bytes):
    from fontTools.ttLib import TTFont
    f = TTFont(io.BytesIO(ttf_bytes))
    for nid in (16, 1):
        for rec in f["name"].names:
            if rec.nameID == nid:
                try:
                    return rec.toUnicode()
                except Exception:
                    pass
    return None


def fetch_font(page, base):
    fdir = HERE / "fonts"
    if fdir.is_dir() and any(p.suffix.lower() in (".ttf", ".otf") for p in fdir.iterdir()):
        print("font: using the font files already in the repo")
        return
    css_all = "\n".join(page.styles)
    sheets = [urllib.parse.urljoin(base, l["href"]) for l in page.links if "stylesheet" in l.get("rel", "").lower() and l.get("href")]
    # follow @import once
    for u in list(sheets):
        try:
            css = get(u)
        except Exception as exc:
            print("font: could not read stylesheet %s (%s)" % (u, str(exc)[:50]))
            continue
        for imp in re.findall(r"@import\s+(?:url\()?['\"]?([^'\")\s;]+)", css):
            try:
                css += "\n" + get(urllib.parse.urljoin(u, imp))
            except Exception:
                pass
        # make url(...) inside this sheet absolute
        css = re.sub(r"url\(\s*['\"]?(?!data:|https?:|//)([^)'\"]+)['\"]?\s*\)",
                     lambda m: "url(%s)" % urllib.parse.urljoin(u, m.group(1)), css)
        css = re.sub(r"url\(\s*['\"]?//([^)'\"]+)['\"]?\s*\)", lambda m: "url(https://%s)" % m.group(1), css)
        css_all += "\n" + css
    faces = [f for f in parse_faces(css_all) if not any(w in f["family"].lower() for w in ICON_FONT_WORDS)]
    if not faces:
        wanted = body_family(css_all)
        print("font: no downloadable web font found on the site (it uses %s)" % (wanted or "a system font"))
        return
    wanted = body_family(css_all)
    fams = []
    for f in faces:
        if f["family"] not in fams:
            fams.append(f["family"])
    family = next((x for x in fams if wanted and x.lower() == wanted.lower()), fams[0])
    mine = [f for f in faces if f["family"] == family and is_latin(f["urange"])] or [f for f in faces if f["family"] == family]

    def pick(target):
        best, bd = None, 10 ** 9
        for f in mine:
            ws = weight_value(f["weight"])
            d = 0 if min(ws) <= target <= max(ws) else min(abs(w - target) for w in ws)
            if d < bd:
                best, bd = f, d
        return best

    chosen = []
    for target, label in ((400, "Regular"), (700, "Bold")):
        f = pick(target)
        if f and f not in [c[0] for c in chosen]:
            chosen.append((f, label))
    fdir.mkdir(exist_ok=True)
    internal = None
    saved = 0
    for f, label in chosen:
        ordered = sorted(f["urls"], key=lambda u: (0 if u.lower().split("?")[0].endswith((".ttf", ".otf")) else 1))
        for u in ordered:
            try:
                data = get(u, binary=True)
                if u.lower().split("?")[0].endswith((".woff", ".woff2")) or data[:4] in (b"wOFF", b"wOF2"):
                    data = to_ttf(data)
                name = internal_name(data)
                internal = internal or name
                (fdir / ("%s-%s.ttf" % (re.sub(r"\W+", "", family), label))).write_bytes(data)
                saved += 1
                print("font: saved %s %s from %s" % (family, label, u))
                break
            except Exception as exc:
                print("font: could not use %s (%s)" % (u, str(exc)[:70]))
    if saved:
        (fdir / "family.txt").write_text((internal or family) + "\n", encoding="utf-8")
        print("font: family name =", internal or family)
    else:
        print("font: could not download %s - the comic font will be used" % family)


def main():
    base = SITE
    try:
        html = get(SITE)
    except Exception as exc:
        print("brand: could not open %s (%s) - using the built-in look" % (SITE, str(exc)[:80]))
        return
    page = Page(html)
    page.feed(html)
    for step in (fetch_logo, fetch_font):
        try:
            step(page, base)
        except Exception as exc:          # never stop the workflow
            print("brand: %s failed: %s" % (step.__name__, str(exc)[:100]))


if __name__ == "__main__":
    main()
