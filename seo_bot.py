"""SEO bot for a calculator website. Tasks (set TASK):
  audit     crawl the site and write a prioritised SEO report            (no keys needed)
  content   write SEO content + schema markup for calculators             (needs GEMINI_API_KEY)
  keywords  find keyword ideas and group them                             (needs GEMINI_API_KEY)
  promo     write Google Ads / social media copy                          (needs GEMINI_API_KEY)
  all       everything above
Everything is saved in the output/ folder. The bot never changes your website and never spends money."""
import os, re, sys, json, csv, time, random, datetime
import urllib.parse as up
import requests
from bs4 import BeautifulSoup

SITE = (os.environ.get("SITE_URL") or "https://humpycalculator.com").strip().rstrip("/")
OUT = "output"
UA = {"User-Agent": "SEOBot/1.0 (site owner audit)"}
MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-flash-lite-latest", "gemini-flash-latest"]
SKIP_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico", ".css", ".js", ".json", ".xml", ".pdf", ".zip", ".mp4", ".mp3", ".woff", ".woff2", ".ttf", ".txt")
CATS = {"math": "Math", "physics": "Physics", "chemistry": "Chemistry", "finance": "Finance", "health": "Health", "conversion": "Unit Converters"}

def run_number():
    n = os.environ.get("GITHUB_RUN_NUMBER"); return int(n) if n and n.isdigit() else datetime.date.today().toordinal()
def slugify(t): return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", t.lower())).strip("-")
def host(u): return up.urlparse(u).netloc.lower().replace("www.", "")
def norm_url(u):
    p = up.urlparse(u); path = p.path or "/"
    return up.urlunparse((p.scheme, p.netloc.lower(), path, "", "", ""))
def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w", encoding="utf-8").write(text)

# ======================= AI helper =======================
def gemini_json(prompt, must=False):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        print("No GEMINI_API_KEY: skipping the AI part."); return None
    for m in MODELS:
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                              json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json"}}, timeout=90)
        except requests.exceptions.RequestException as e:
            print("Problem with", m, "-", type(e).__name__, "- trying next"); continue
        if r.status_code in (404, 429, 500, 503): print("Model", m, "returned", r.status_code, "- trying next"); continue
        if r.status_code != 200: print("Model", m, "error", r.status_code, r.text[:200]); continue
        try: return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"].replace("```json", "").replace("```", "").strip())
        except Exception: print("Model", m, "gave unreadable answer - trying next")
    print("No Gemini model worked."); return None

# ======================= AUDIT =======================
def fetch(url):
    t0 = time.time()
    try: r = requests.get(url, headers=UA, timeout=25, allow_redirects=True); return r, time.time() - t0
    except requests.exceptions.RequestException as e: return None, time.time() - t0

def sitemap_urls(robots_text):
    maps = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", robots_text or "") or [SITE + "/sitemap.xml"]
    urls, seen, queue = [], set(), list(maps)
    while queue and len(seen) < 12:
        sm = queue.pop(0)
        if sm in seen: continue
        seen.add(sm); r, _ = fetch(sm)
        if r is None or r.status_code != 200: continue
        locs = re.findall(r"<loc>\s*(.*?)\s*</loc>", r.text, re.S)
        if "<sitemapindex" in r.text: queue += locs
        else: urls += locs
    return urls, bool(seen and urls)

def page_info(url, r, secs):
    info = dict(url=url, status=r.status_code, secs=round(secs, 2), bytes=len(r.content), redirects=len(r.history), final=norm_url(r.url), xrobots=r.headers.get("X-Robots-Tag", ""))
    info.update(title="", desc="", canonical="", robots="", viewport=False, lang="", h1=[], h2=0, words=0, imgs=0, imgs_noalt=0, empty_links=0, links=[], og=False, twitter=False, schema=[], csr=False)
    if "html" not in r.headers.get("Content-Type", "html"): return info
    soup = BeautifulSoup(r.text, "html.parser")
    t = soup.find("title"); info["title"] = t.get_text(" ", strip=True) if t else ""
    m = soup.find("meta", attrs={"name": re.compile("^description$", re.I)}); info["desc"] = (m.get("content") or "").strip() if m else ""
    c = soup.find("link", rel=lambda v: v and "canonical" in v); info["canonical"] = (c.get("href") or "").strip() if c else ""
    m = soup.find("meta", attrs={"name": re.compile("^robots$", re.I)}); info["robots"] = (m.get("content") or "").lower() if m else ""
    info["viewport"] = bool(soup.find("meta", attrs={"name": re.compile("^viewport$", re.I)}))
    info["lang"] = (soup.html.get("lang") or "") if soup.html else ""
    info["og"] = bool(soup.find("meta", property="og:title")); info["twitter"] = bool(soup.find("meta", attrs={"name": "twitter:card"}))
    info["h1"] = [h.get_text(" ", strip=True) for h in soup.find_all("h1")]; info["h2"] = len(soup.find_all("h2"))
    for img in soup.find_all("img"):
        info["imgs"] += 1
        if not (img.get("alt") or "").strip(): info["imgs_noalt"] += 1
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")): continue
        full = up.urljoin(r.url, href); info["links"].append(norm_url(full) if full.startswith("http") else full)
        if not (a.get_text(strip=True) or a.get("aria-label") or a.find("img", alt=True)): info["empty_links"] += 1
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            d = json.loads(s.string or "{}"); items = d.get("@graph", [d]) if isinstance(d, dict) else d
            for it in items:
                ty = it.get("@type") if isinstance(it, dict) else None
                info["schema"] += (ty if isinstance(ty, list) else [ty]) if ty else []
        except Exception: pass
    for s in soup(["script", "style", "noscript"]): s.decompose()
    info["words"] = len(re.findall(r"\w+", soup.get_text(" ")))
    info["csr"] = info["words"] < 120 and bool(soup.find(id=re.compile("^(root|app|__next)$")))
    return info

def audit():
    issues = []
    def add(sev, url, code, msg, fix): issues.append(dict(severity=sev, url=url, code=code, message=msg, fix=fix))
    print(f"Auditing {SITE} ...")
    r, _ = fetch(SITE + "/robots.txt"); robots = r.text if (r is not None and r.status_code == 200) else ""
    if r is None or r.status_code != 200: add("medium", SITE + "/robots.txt", "NO_ROBOTS", "robots.txt was not found.", "Add a robots.txt file that allows crawling and lists your sitemap.")
    elif re.search(r"(?is)user-agent:\s*\*\s*(?:[^\n]*\n)*?\s*disallow:\s*/\s*$", robots, re.M): add("high", SITE + "/robots.txt", "ROBOTS_BLOCK_ALL", "robots.txt appears to block all crawlers.", "Remove 'Disallow: /' for User-agent: *.")
    smap, has_sitemap = sitemap_urls(robots)
    if not has_sitemap: add("high", SITE + "/sitemap.xml", "NO_SITEMAP", "No readable sitemap.xml was found.", "Create an XML sitemap listing every calculator page and submit it in Google Search Console.")
    if not SITE.startswith("https://"): add("high", SITE, "NO_HTTPS", "The site is not on https.", "Serve the whole site over HTTPS and redirect http to https.")
    seen, queue, pages, inbound = set(), [SITE + "/"] + [norm_url(u) for u in smap if host(u) == host(SITE)], {}, {}
    queue = list(dict.fromkeys(queue)); base = host(SITE)
    while queue and len(pages) < MAX_PAGES:
        url = queue.pop(0)
        if url in seen: continue
        seen.add(url); r, secs = fetch(url); time.sleep(0.2)
        if r is None: pages[url] = dict(url=url, status=0, secs=secs, links=[]); continue
        info = page_info(url, r, secs); pages[url] = info
        for l in info["links"]:
            if not l.startswith("http") or host(l) != base or l.lower().split("?")[0].endswith(SKIP_EXT): continue
            inbound.setdefault(l, set()).add(url)
            if l not in seen and l not in queue: queue.append(l)
    ok = {u: p for u, p in pages.items() if p["status"] == 200}
    titles, descs = {}, {}
    for u, p in ok.items():
        if p["title"]: titles.setdefault(p["title"].lower(), []).append(u)
        if p["desc"]: descs.setdefault(p["desc"].lower(), []).append(u)
    for u, p in pages.items():
        if p["status"] == 0: add("high", u, "UNREACHABLE", "The page could not be loaded.", "Check the server and DNS."); continue
        if p["status"] >= 400:
            srcs = sorted(inbound.get(u, []))[:3]; add("high", u, "BROKEN_PAGE", f"Returns HTTP {p['status']}" + (f" (linked from {', '.join(srcs)})" if srcs else ""), "Fix the page, redirect it (301) to a working page, or remove the links to it."); continue
        if p["status"] != 200: continue
        path = up.urlparse(u).path; is_calc = "/calculators/" in path and len([x for x in path.split("/") if x]) >= 3
        if not p["title"]: add("high", u, "NO_TITLE", "Missing <title>.", "Add a unique title of 30-60 characters with the main keyword.")
        elif len(p["title"]) > 62: add("medium", u, "TITLE_LONG", f"Title is {len(p['title'])} characters (may be cut off in Google).", "Shorten to about 60 characters.")
        elif len(p["title"]) < 25: add("low", u, "TITLE_SHORT", f"Title is only {len(p['title'])} characters.", "Use 30-60 characters and include the main keyword.")
        if not p["desc"]: add("medium", u, "NO_DESC", "Missing meta description.", "Write a 120-155 character summary that makes people click.")
        elif len(p["desc"]) > 160: add("low", u, "DESC_LONG", f"Meta description is {len(p['desc'])} characters.", "Keep it under 160 characters.")
        if not p["h1"]: add("high", u, "NO_H1", "No H1 heading.", "Add one clear H1 that names what the page does.")
        elif len(p["h1"]) > 1: add("low", u, "MULTI_H1", f"{len(p['h1'])} H1 headings.", "Use a single H1 and H2 for sections.")
        elif is_calc:
            slug_words = [w for w in up.urlparse(u).path.strip("/").split("/")[-1].split("-") if w and w != "calculator"]
            if slug_words and not any(w in p["h1"][0].lower() for w in slug_words): add("low", u, "H1_MISMATCH", f"H1 '{p['h1'][0][:50]}' does not match the page topic.", "Put the calculator's main keyword in the H1.")
        if u == SITE + "/" and p["h1"] and "calculator" not in " ".join(p["h1"]).lower(): add("low", u, "HOME_H1_KEYWORD", f"Homepage H1 '{p['h1'][0][:60]}' does not say what the site is.", "Add the words 'calculators' or 'online calculators' to the H1 or the first paragraph.")
        if not p["viewport"]: add("high", u, "NO_VIEWPORT", "No mobile viewport tag.", "Add <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">.")
        if not p["canonical"]: add("medium", u, "NO_CANONICAL", "No canonical link.", "Add <link rel=\"canonical\"> pointing to the page's own preferred URL.")
        elif norm_url(up.urljoin(u, p["canonical"])).rstrip("/") != u.rstrip("/"): add("medium", u, "CANONICAL_DIFF", f"Canonical points to {p['canonical']}.", "Make sure this is intended; otherwise point it to this page.")
        if "noindex" in p["robots"] or "noindex" in p["xrobots"].lower(): add("high" if u in [norm_url(x) for x in smap] else "medium", u, "NOINDEX", "Page is set to noindex.", "Remove noindex if you want this page in Google.")
        if p["csr"]: add("medium", u, "CLIENT_RENDERED", "Almost no text in the HTML: the page is built by JavaScript.", "Server-side render or pre-render the main text so crawlers and AI tools can read it.")
        elif p["words"] < 250 and (is_calc or u != SITE + "/"): add("medium", u, "THIN_CONTENT", f"Only {p['words']} words of text.", "Add a short explanation, the formula, a worked example and a few FAQs (300+ words).")
        if is_calc and not p["schema"]: add("medium", u, "NO_SCHEMA", "No structured data (JSON-LD).", "Add WebApplication, FAQPage and BreadcrumbList markup (the 'content' task writes it for you).")
        if p["imgs_noalt"]: add("low", u, "IMG_NO_ALT", f"{p['imgs_noalt']} of {p['imgs']} images have no alt text.", "Add short descriptive alt text.")
        if p["empty_links"]: add("low", u, "EMPTY_LINK", f"{p['empty_links']} link(s) with no text.", "Give each link visible text or an aria-label so search engines understand it.")
        if p["secs"] > 1.5: add("medium", u, "SLOW", f"Server answered in {p['secs']} s.", "Improve hosting/caching; aim for under 1 second.")
        if p["bytes"] > 1_000_000: add("medium", u, "HEAVY_HTML", f"HTML is {p['bytes'] // 1000} KB.", "Reduce page weight.")
        if not p["og"]: add("low", u, "NO_OG", "No Open Graph tags (sharing preview).", "Add og:title, og:description and og:image.")
        if inbound.get(u) is None and u != SITE + "/" and u in [norm_url(x) for x in smap]: add("medium", u, "ORPHAN", "In the sitemap but no page links to it.", "Link to it from its category page and from related calculators.")
        elif len(inbound.get(u, [])) == 1 and u != SITE + "/": add("low", u, "FEW_LINKS", "Only one page links here.", "Add internal links from related calculators.")
    for t, us in titles.items():
        if len(us) > 1: add("medium", us[0], "DUP_TITLE", f"{len(us)} pages share the title '{t[:50]}'.", "Give every page its own title: " + ", ".join(us[1:4]))
    for d, us in descs.items():
        if len(us) > 1: add("low", us[0], "DUP_DESC", f"{len(us)} pages share the same meta description.", "Write unique descriptions: " + ", ".join(us[1:4]))
    all_links = " ".join(l.lower() for p in ok.values() for l in p["links"])
    for key, label in (("privacy", "Privacy Policy"), ("about", "About page"), ("contact", "Contact page"), ("terms", "Terms page")):
        if key not in all_links: add("medium", SITE, "ADS_READINESS_" + key.upper(), f"No link to a {label} was found.", f"Add a {label} and link it in the footer (needed for AdSense approval and trust).")
    r, _ = fetch(SITE + "/ads.txt")
    if r is None or r.status_code != 200: add("low", SITE + "/ads.txt", "NO_ADS_TXT", "No ads.txt found.", "If you use Google AdSense, add ads.txt with your publisher line.")
    # content gaps: calculators in calculators.txt that no crawled URL seems to cover
    gaps, urls_text = [], " ".join(pages).lower()
    for cat, name in load_calculators():
        words = [w for w in slugify(re.sub(r"\(.*?\)", "", name)).split("-") if w not in ("calculator", "converter", "and", "to", "of")]
        if words and not all(w in urls_text for w in words): gaps.append((cat, name))
    write_audit_reports(pages, issues, gaps, has_sitemap, len(smap))
    return issues

def write_audit_reports(pages, issues, gaps, has_sitemap, n_sitemap):
    H = sum(i["severity"] == "high" for i in issues); M = sum(i["severity"] == "medium" for i in issues); L = sum(i["severity"] == "low" for i in issues)
    n = max(1, len(pages)); score = max(0, round(100 - (5 * H + 2 * M + 0.5 * L) / n * 6))
    order = {"high": 0, "medium": 1, "low": 2}; groups = {}
    for i in issues: groups.setdefault((i["severity"], i["code"]), []).append(i)
    lines = [f"# SEO audit for {SITE}", f"_{datetime.date.today()} - {len(pages)} pages crawled, {n_sitemap} URLs in the sitemap_", "",
             f"## Health score: {score}/100", f"- High priority issues: **{H}**\n- Medium: **{M}**\n- Low: **{L}**", "", "## Fix these first (grouped)"]
    for (sev, code), items in sorted(groups.items(), key=lambda kv: (order[kv[0][0]], -len(kv[1]))):
        lines += [f"\n### [{sev.upper()}] {code} - {len(items)} page(s)", f"{items[0]['message']}", f"**Fix:** {items[0]['fix']}", "Examples: " + ", ".join(i["url"] for i in items[:4])]
    if gaps:
        lines += ["", "## Calculators that may be missing from your site (content opportunities)", "These names from calculators.txt were not found in any crawled URL. Check before building:"]
        lines += [f"- {name} ({cat})" for cat, name in gaps[:40]]
    lines += ["", "## Pages", "| URL | Status | Title chars | Desc chars | Words | H1 | Schema |", "|---|---|---|---|---|---|---|"]
    for u, p in list(pages.items())[:80]:
        lines.append(f"| {u} | {p['status']} | {len(p.get('title', ''))} | {len(p.get('desc', ''))} | {p.get('words', 0)} | {len(p.get('h1', []))} | {','.join(map(str, p.get('schema', []))) or '-'} |")
    write(f"{OUT}/audit_report.md", "\n".join(lines) + "\n")
    with open(f"{OUT}/audit_issues.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["severity", "code", "url", "message", "fix"]); w.writeheader()
        for i in sorted(issues, key=lambda x: order[x["severity"]]): w.writerow({k: i[k] for k in ("severity", "code", "url", "message", "fix")})
    with open(f"{OUT}/audit_pages.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["url", "status", "seconds", "title", "description", "words", "h1", "schema", "internal_links"])
        for u, p in pages.items(): w.writerow([u, p["status"], p["secs"], p.get("title", ""), p.get("desc", ""), p.get("words", 0), " | ".join(p.get("h1", [])), ",".join(map(str, p.get("schema", []))), len(p.get("links", []))])
    print(f"AUDIT DONE: score {score}/100 | high {H}, medium {M}, low {L} | {len(pages)} pages")
    top = [f"[{i['severity']}] {i['code']} {i['url']}: {i['message']}" for i in sorted(issues, key=lambda x: order[x['severity']])[:25]]
    plan = gemini_json("You are an SEO consultant for a free calculator website. Below are the top technical issues found by an audit. Write a practical to-do list for this week: "
                       "the 6 most valuable fixes in priority order, each with: what to do, why it matters in one sentence, and how long it takes. Be concrete and short. "
                       'Return ONLY JSON: {"todo":[{"action":"","why":"","time":""}]}. Issues:\n' + "\n".join(top))
    if plan and plan.get("todo"):
        write(f"{OUT}/action_plan.md", "# This week's SEO to-do list\n\n" + "\n".join(f"{k}. **{t.get('action', '')}**  \n   Why: {t.get('why', '')}  \n   Time: {t.get('time', '')}\n" for k, t in enumerate(plan["todo"], 1)))

# ======================= content / keywords / promo =======================
def load_calculators():
    out = []
    if os.path.exists("calculators.txt"):
        for l in open("calculators.txt", encoding="utf-8"):
            if l.strip() and not l.startswith("#") and "|" in l:
                c, n = [x.strip() for x in l.split("|", 1)]; out.append((c.lower(), n))
    return out

def pick(n):
    custom = (os.environ.get("CALCULATORS") or "").strip()
    if custom: return [((next((c for c, nm in load_calculators() if nm.lower() == x.strip().lower()), "math")), x.strip()) for x in custom.split(",") if x.strip()]
    allc = load_calculators()
    if not allc: return []
    start = ((run_number() - 1) * n) % len(allc)
    return [allc[(start + k) % len(allc)] for k in range(n)]

def cut(text, n):
    text = " ".join(str(text).split())
    if len(text) <= n: return text
    c = text[:n]; return c.rsplit(" ", 1)[0] if " " in c[n - 12:] else c

def content_task(n=3):
    for cat, name in pick(n):
        print("Writing content for", name)
        d = gemini_json(f'''Write SEO page content for the free online calculator "{name}" (category: {cat}) on a site called Humpy Calculator, whose special feature is that every answer shows the formula and a step-by-step solution.
Rules: write for real people, simple clear English, no keyword stuffing, no made-up statistics, reviews, ratings or awards. Be accurate and double-check every number in the worked example by calculating it step by step.
Return ONLY JSON: {{"title_options":["3 titles, each at most 60 characters, main keyword first"],"meta_description":"at most 155 characters, mentions step-by-step","h1":"short H1",
"intro":"80-120 words explaining what the calculator does and who uses it","how_to_use":["3-5 short steps"],"formula":"the formula in plain text","formula_explained":"60-100 words explaining each part of the formula",
"worked_example":{{"problem":"a realistic example","steps":["each calculation step with real numbers"],"answer":"the final answer"}},"common_mistakes":["3 short points"],
"faqs":[{{"q":"question people really search","a":"answer in 30-60 words"}}],"related_calculators":["4 names of related calculators"],"keywords":["8 keyword ideas including long-tail ones"]}} with exactly 5 FAQs.''')
        if not d: continue
        slug = slugify(name); cat_slug = cat if cat in CATS else "math"; url = f"{SITE}/calculators/{cat_slug}/{slug}/"
        titles = [cut(t, 60) for t in d.get("title_options", [])][:3] or [cut(name, 60)]; meta = cut(d.get("meta_description", ""), 155)
        faqs = [f for f in d.get("faqs", []) if f.get("q") and f.get("a")][:6]
        ld = [{"@context": "https://schema.org", "@type": "WebApplication", "name": name, "url": url, "description": meta, "applicationCategory": "EducationalApplication", "operatingSystem": "Any", "browserRequirements": "Requires JavaScript",
               "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}},
              {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in faqs]},
              {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": 1, "name": "Home", "item": SITE + "/"},
               {"@type": "ListItem", "position": 2, "name": CATS.get(cat_slug, "Calculators"), "item": f"{SITE}/calculators/{cat_slug}/"}, {"@type": "ListItem", "position": 3, "name": name, "item": url}]}]
        ex = d.get("worked_example", {}) or {}
        md = [f"# {name}: SEO content pack", f"_Suggested URL (change it to your real one): {url}_", "", "## Title options (pick one, max 60 characters)"] + [f"- {t}  ({len(t)})" for t in titles]
        md += ["", f"## Meta description ({len(meta)} characters)", meta, "", f"## H1\n{d.get('h1', name)}", "", "## Introduction", d.get("intro", ""), "", "## How to use"] + [f"{k}. {s}" for k, s in enumerate(d.get("how_to_use", []), 1)]
        md += ["", "## Formula", f"`{d.get('formula', '')}`", "", d.get("formula_explained", ""), "", "## Worked example", f"**Problem:** {ex.get('problem', '')}", ""] + [f"- {s}" for s in ex.get("steps", [])] + [f"\n**Answer:** {ex.get('answer', '')}"]
        md += ["", "## Common mistakes"] + [f"- {s}" for s in d.get("common_mistakes", [])] + ["", "## FAQ"] + [f"**{f['q']}**  \n{f['a']}\n" for f in faqs]
        md += ["## Link these related calculators from this page"] + [f"- {s}" for s in d.get("related_calculators", [])] + ["", "## Keyword ideas"] + [f"- {s}" for s in d.get("keywords", [])]
        if cat_slug in ("health", "finance"): md += ["", "## Add this disclaimer on the page", "This calculator gives estimates for general information only. It is not medical or financial advice. Talk to a qualified professional before making decisions." ]
        md += ["", "## Structured data (paste into the page inside <script type=\"application/ld+json\"> tags)", "```json", json.dumps(ld, indent=2, ensure_ascii=False), "```", "",
               "> Before publishing: check every number and formula yourself, add something only your site has (your own examples, screenshots, a short tip), and keep the text readable by people first."]
        write(f"{OUT}/content/{cat_slug}-{slug}.md", "\n".join(md) + "\n"); write(f"{OUT}/content/{cat_slug}-{slug}.jsonld.json", json.dumps(ld, indent=2, ensure_ascii=False))
        print("  saved", f"{OUT}/content/{cat_slug}-{slug}.md")

def autocomplete(q):
    try:
        r = requests.get("https://suggestqueries.google.com/complete/search", params={"client": "firefox", "q": q, "hl": "en"}, headers=UA, timeout=15)
        return [s for s in r.json()[1] if isinstance(s, str)] if r.status_code == 200 else []
    except Exception: return []

def keywords_task(n=12):
    seeds = [name for _, name in pick(n)]; found = {}
    for s in seeds:
        base = s.lower().replace("calculator", "").strip()
        for q in (s.lower(), f"{s.lower()} with steps", f"how to calculate {base}", f"{base} formula"):
            for sug in autocomplete(q): found.setdefault(sug.lower(), s)
            time.sleep(0.4)
    print(f"Collected {len(found)} real search suggestions from Google autocomplete")
    d = gemini_json("You are an SEO strategist for a free calculator website called Humpy Calculator (math, physics, chemistry, finance, health, unit converters; every answer shows the formula and steps). "
                    "Group these real search suggestions into 8-12 keyword clusters. For each cluster give: a name, the search intent (learn / calculate / compare), the best page to create or improve, "
                    "a priority (high/medium/low) with a one-line reason, and 5 keywords from the list. Also list 10 extra long-tail ideas that fit our 'with steps' angle. "
                    'Return ONLY JSON: {"clusters":[{"name":"","intent":"","page":"","priority":"","reason":"","keywords":[""]}],"extra_ideas":[""]}. Suggestions:\n' + "\n".join(list(found)[:150]) if found else
                    "Create keyword ideas for these calculators: " + ", ".join(seeds) + ". " + 'Return ONLY JSON: {"clusters":[{"name":"","intent":"","page":"","priority":"","reason":"","keywords":[""]}],"extra_ideas":[""]}')
    md = ["# Keyword ideas", f"_Based on {len(found)} Google autocomplete suggestions for: {', '.join(seeds)}_", ""]
    if d:
        for c in d.get("clusters", []): md += [f"## {c.get('name', '')}  [{c.get('priority', '')}]", f"- Intent: {c.get('intent', '')}\n- Page: {c.get('page', '')}\n- Why: {c.get('reason', '')}\n- Keywords: " + "; ".join(c.get("keywords", [])), ""]
        md += ["## Extra long-tail ideas"] + [f"- {x}" for x in d.get("extra_ideas", [])]
    write(f"{OUT}/keywords.md", "\n".join(md) + "\n")
    with open(f"{OUT}/keyword_suggestions.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["suggestion", "from"]); [w.writerow([k, v]) for k, v in found.items()]
    print("  saved keywords.md")

def promo_task(n=2):
    for cat, name in pick(n):
        print("Writing promotion copy for", name)
        d = gemini_json(f'''Write promotion copy for the free online calculator "{name}" ({cat}) from Humpy Calculator (https://humpycalculator.com), which shows the formula and a step-by-step solution for every answer.
Be honest: no guarantees, no fake numbers, no "best in the world" claims, nothing misleading (Google Ads and Meta policies apply). For finance and health calculators never promise results.
Return ONLY JSON: {{"headlines":["15 Google Ads headlines, each at most 30 characters"],"descriptions":["4 descriptions, each at most 90 characters"],"keywords":["12 phrase-match keywords"],"negative_keywords":["8 negative keywords"],
"social_posts":["5 Facebook or Instagram captions, each with a hook, a benefit and 3 hashtags"],"pinterest":[{{"title":"at most 100 characters","description":"at most 300 characters"}}],"x_posts":["3 posts under 270 characters"],"video_hooks":["5 hooks for a 20 second video"]}} with 3 pinterest items.''')
        if not d: continue
        hl = list(dict.fromkeys(cut(h, 30) for h in d.get("headlines", [])))[:15]; ds = list(dict.fromkeys(cut(x, 90) for x in d.get("descriptions", [])))[:4]
        md = [f"# Promotion pack: {name}", "", "## Google Ads - responsive search ad", "Headlines (30 characters max each):"] + [f"- {h}  ({len(h)})" for h in hl] + ["", "Descriptions (90 characters max each):"] + [f"- {x}  ({len(x)})" for x in ds]
        md += ["", "Keywords (phrase match):"] + [f'- "{k}"' for k in d.get("keywords", [])] + ["", "Negative keywords:"] + [f"- {k}" for k in d.get("negative_keywords", [])]
        md += ["", "## Facebook / Instagram captions"] + [f"{k}. {s}\n" for k, s in enumerate(d.get("social_posts", []), 1)] + ["## Pinterest pins"] + [f"- **{cut(p.get('title', ''), 100)}**: {cut(p.get('description', ''), 300)}" for p in d.get("pinterest", [])]
        md += ["", "## X posts"] + [f"- {cut(x, 270)}" for x in d.get("x_posts", [])] + ["", "## Video hooks (use with the video bot)"] + [f"- {x}" for x in d.get("video_hooks", [])]
        md += ["", "> You paste these into your own Google Ads / Meta accounts. This bot never runs ads or spends money. Check each text against the platform's ad policies before using it."]
        write(f"{OUT}/promo/{slugify(name)}.md", "\n".join(md) + "\n"); print("  saved", f"{OUT}/promo/{slugify(name)}.md")

MAX_PAGES = int(os.environ.get("MAX_PAGES") or 120)
def main():
    task = (os.environ.get("TASK") or "audit").strip().lower(); os.makedirs(OUT, exist_ok=True)
    print("Task:", task, "| Site:", SITE)
    if task in ("audit", "all"): audit()
    if task in ("content", "all"): content_task()
    if task in ("keywords", "all"): keywords_task()
    if task in ("promo", "all"): promo_task()
    if task not in ("audit", "content", "keywords", "promo", "all"): print("Unknown task. Use: audit, content, keywords, promo or all."); sys.exit(1)

if __name__ == "__main__":
    main()
