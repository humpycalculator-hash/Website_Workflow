# Humpy Calculator promo bot (all 53 calculators)

Writes Facebook-ready posts, hooks, hashtags, a posting calendar and short
vertical videos for **every calculator on humpycalculator.com**.
**You review and post everything yourself.** The bot never posts, never
spends money, and never changes your website.

## Files

| File | Job |
|---|---|
| `.github/workflows/promo-content.yml` | The button. Runs the two scripts on GitHub and saves the results |
| `promo_bot/generate_all_content.py` | Step 1. One file for all 53 calculators: worked examples, posts, hooks, calendar, video scripts |
| `promo_bot/make_video.py` | Step 2. Turns video scripts into MP4 videos (slides + free voiceover + ffmpeg) |
| `promo_bot/requirements.txt` | Python packages |

## How it works

```
generate_all_content.py
   |-- output/<slug>/content.md        posts, hooks, hashtags, FAQ ideas
   |-- output/<slug>/video_script.json 6-slide script for the video
   |-- output/calendar.csv             265 posts (5 per calculator), categories mixed
   |-- output/summary.md               counts + things to double-check
   `-- output/_index.json              order for rendering videos
make_video.py
   `-- output/<slug>/video.mp4  and  slides/*.png
```

1. Each calculator is registered once in `generate_all_content.py` with its
   name, category, formula and a worked example. **The math is always
   computed in Python, never by an AI**, so numbers in posts and videos are
   correct. Most examples are the same ones your website shows.
2. Posts use built-in templates. If you add a `GEMINI_API_KEY` secret, an AI
   rewrites the wording instead. Every AI post is checked (must contain the
   link, no banned words like "best" or "#1"); if a check fails, templates
   are used for that calculator.
3. Every link carries tracking tags (`utm_content=<slug>`), so Google
   Analytics shows which calculator post brought visitors.
4. Videos are 6 slides: hook, formula, example, working, answer, call to
   action. Voiceover uses edge-tts. If it fails, the slide is silent but the
   on-screen text still works.

## Run it

1. Copy these files into your `Website_Workflow` repo (same folders), then
   delete the old `promo_bot/generate_content.py` and `promo_bot/calculators.json`.
2. Actions tab -> **Promo content and video (all calculators)** -> Run workflow.
3. Choose:
   - **scope**: `all`, one category, or `single` (then type a slug like `gpa`)
   - **video_limit**: how many videos to render (default 6). Text is always
     written for the whole scope. Rendering all 53 takes much longer.
4. Download the artifact when the run is green. Start with `calendar.csv`.

Slugs: percentage, square-root, exponent, log, fraction-simplifier, gpa, sgpa,
cgpa, average, area-perimeter, algebra-solver, speed, force, kinetic-energy,
potential-energy, work-done, acceleration, momentum, density, pressure,
mechanical-power, ohms-law, electrical-power, frequency, wave-speed,
gravitational-force, free-fall, projectile-motion, molar-mass, molarity, ph,
ideal-gas-law, emi, mortgage, compound-interest, sales-tax, vat, discount,
margin, salary-to-hourly, bmi, bmr, calorie-needs, body-fat, ideal-weight,
water-intake, length, weight, temperature, currency, volume, data-storage, area.

## Things to know

- **All links point to the 6 category pages**, because your calculators live
  inside those pages. See the SEO note below.
- **Check `summary.md` after each run.** It lists examples where I assumed how
  your tool takes input (for example Log, CGPA, Ideal Weight formula). Compare
  them with your site once and edit the example in `generate_all_content.py`
  if they differ.
- Finance and health posts end with a short disclaimer automatically.
- edge-tts is free but unofficial and could stop working. Free-tier limits
  (GitHub Actions, Gemini) change, so check them.
- Facebook rewards variety: post one calculator per day from `calendar.csv`,
  not the same video again and again.

## SEO note (important)

Your site has 6 calculator pages, each holding 4 to 17 calculators behind a
"Select operation" menu. Google ranks pages, so "GPA calculator" competes
using your whole Math page. Giving the biggest searches (GPA, CGPA, percentage,
BMI, EMI) their own page is the most important step for ranking. This also
explains why the audit bot reported many calculators as "missing": it looks
for separate URLs and finds none.

## Roadmap

- [x] Phase 1: GPA content and video
- [x] Phase 2 (this version): content, calendar and videos for all 53 calculators
- [ ] Phase 3: dedicated pages for the top calculators (GPA first), with FAQ schema
- [ ] Phase 4: fix the audit bot's "missing calculators" check; add Search Console data
- [ ] Phase 5: better video styles, weekly schedule, results tracking

## Project log (paste into a new chat to restore context)

- Project: Humpy Calculator (humpycalculator.com), built by the user and two
  friends. Goal: rank high on Google for "GPA calculator" and promote on the
  Humpy Calculator Facebook page. Posting stays manual.
- Repo: humpycalculator-hash/Website_Workflow. Earlier SEO audit (2026-11-28):
  health score 90/100; long titles on 4 category pages, thin /formulas/ page,
  About not linked, weak internal linking, no ads.txt.
- Site structure: 6 category pages (math 11, physics 17, chemistry 4,
  finance 8, health 6, conversion 7 = 53 calculators), no separate calculator URLs.
- 2026-11-28: promo bot v2 built: one generator file for all 53 calculators,
  batch video maker, workflow with scope and video_limit. Tested locally with
  silent video. Voiceover and AI text still to be tested on GitHub.
