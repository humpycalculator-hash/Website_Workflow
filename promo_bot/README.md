# Humpy Calculator promo bot (all 53 calculators)

Writes Facebook-ready posts, hooks, hashtags, a posting calendar and **animated
explainer videos (short and long)** for every calculator on humpycalculator.com.
**You review and post everything yourself.** The bot never posts, never spends
money, and never changes your website.

## Files

| File | Job |
|---|---|
| `.github/workflows/promo-content.yml` | The button. Runs the two scripts on GitHub and saves the results |
| `promo_bot/generate_all_content.py` | Step 1. One file for all 53 calculators: worked examples, posts, hooks, calendar, video scripts |
| `promo_bot/make_video.py` | Step 2. Draws the animated videos, adds the voice and captions |
| `promo_bot/requirements.txt` | Python packages |

## What you get

```
output/calendar.csv            265 posts (5 per calculator), categories mixed
output/summary.md              counts + things to double-check
output/<slug>/content.md       posts, hooks, hashtags, FAQ ideas
output/<slug>/video_short.mp4  about 15-25 s: hook, formula, example + answer, call to action
output/<slug>/video_long.mp4   about 35-50 s: adds step-by-step working and a quick tip
output/<slug>/thumbnail.png    cover image: calculator name + the answer
```

## How the videos work

- 9:16 (1080x1920), 24 fps. Colours change per category (Math gold, Physics
  cyan, Chemistry green, Finance orange, Health pink, Converters violet).
- Each formula, input and step **slides in one at a time**, and the voice says
  it at the same moment. Captions highlight the word being spoken. A progress
  bar runs along the top.
- Voice: edge-tts (free, unofficial). If it is unavailable the video is still
  made, silent, with the same animation and captions.
- All numbers are computed by code, never by AI.

## Run it

1. Put the files in your repo exactly like this (folder names matter):
   `.github/workflows/promo-content.yml`, `promo_bot/generate_all_content.py`,
   `promo_bot/make_video.py`, `promo_bot/requirements.txt`.
   Delete any old `promo_bot/generate_content.py` and `promo_bot/calculators.json`.
2. Actions tab -> **Promo content and video (all calculators)** -> Run workflow.
3. Choose **scope** (`all`, one category, or `single` plus a slug like `gpa`),
   **video_limit** (how many calculators get videos, default 3) and
   **video_version** (`both`, `short` or `long`).
4. Download the artifact when the run is green. Start with `calendar.csv`.

Each calculator renders two videos and each takes roughly 1 to 3 minutes on
GitHub, so start small and raise `video_limit` gradually.

Slugs: percentage, square-root, exponent, log, fraction-simplifier, gpa, sgpa,
cgpa, average, area-perimeter, algebra-solver, speed, force, kinetic-energy,
potential-energy, work-done, acceleration, momentum, density, pressure,
mechanical-power, ohms-law, electrical-power, frequency, wave-speed,
gravitational-force, free-fall, projectile-motion, molar-mass, molarity, ph,
ideal-gas-law, emi, mortgage, compound-interest, sales-tax, vat, discount,
margin, salary-to-hourly, bmi, bmr, calorie-needs, body-fat, ideal-weight,
water-intake, length, weight, temperature, currency, volume, data-storage, area.

## Things to know

- Posts use built-in templates. Add a `GEMINI_API_KEY` secret and an AI rewrites
  the wording (checked for the link and banned words; falls back to templates).
- All links point to the 6 category pages, because your calculators live
  inside those pages. See the SEO note below.
- Check `summary.md` after each run. It lists examples where I assumed how
  your tool takes input (Log, CGPA, Ideal Weight formula and a few others).
- Finance and health posts end with a short disclaimer automatically.
- edge-tts is free but unofficial and could stop working. Free limits for
  GitHub Actions and Gemini change, so check them.
- Post one calculator per day from `calendar.csv`. Do not repeat the same video.

## SEO note (important)

Your site has 6 calculator pages, each holding 4 to 17 calculators behind a
"Select operation" menu. Google ranks pages, so "GPA calculator" competes using
your whole Math page. Giving the biggest searches (GPA, CGPA, percentage, BMI,
EMI) their own page is the most important step for ranking.

## Training choices so far (the style the bot should follow)

- Language: English only for now. Tone: like a helpful teacher.
- Posts: medium length, 3 to 4 lines.
- Videos: clean animated explainer, short and long versions.
- Still to decide: sample posts you like, which calculators to focus on first.

## Roadmap

- [x] Phase 1: GPA content and video
- [x] Phase 2: content, calendar and videos for all 53 calculators
- [x] Phase 3: animated explainer videos (short and long) with captions
- [ ] Phase 4: `style_guide.md` so the bot learns your taste (examples, banned words)
- [ ] Phase 5: dedicated pages for the top calculators (GPA first), with FAQ schema
- [ ] Phase 6: fix the audit bot's "missing calculators" check; add Search Console data

## Project log (paste into a new chat to restore context)

- Project: Humpy Calculator (humpycalculator.com), built by the user and two
  friends. Goal: rank high on Google for "GPA calculator" and promote on the
  Humpy Calculator Facebook page. Posting stays manual.
- Repo: humpycalculator-hash/Website_Workflow. Earlier SEO audit (2026-11-28):
  health score 90/100; long titles on 4 category pages, thin /formulas/ page,
  About not linked, weak internal linking, no ads.txt.
- Site structure: 6 category pages (math 11, physics 17, chemistry 4,
  finance 8, health 6, conversion 7 = 53 calculators), no separate calculator URLs.
- Style choices: English only, helpful-teacher tone, 3-4 line posts, animated
  explainer videos in short and long versions.
- 2026-11-29: built animated video maker v3 (short and long, captions,
  thumbnail). Tested locally with silent video and a fake voice. The real
  voice and AI text still need a first run on GitHub.
- Known first-run issue: files must be in the right folders (the workflow now
  checks this and lists what it finds).
