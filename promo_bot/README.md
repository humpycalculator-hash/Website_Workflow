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
| `promo_bot/package_results.py` | Step 3. Tidies everything into the simple `promo-ready` folder |
| `promo_bot/style_guide.json` | Your style settings. Edit this file to teach the bot |
| `promo_bot/requirements.txt` | Python packages |

## What you get (kept simple)

Download the artifact called **promo-ready**. It has only 3 things:

```
START_HERE.txt   plain-English guide, list of videos, things to check
posts.csv        every post, one per row (open in Excel or Google Sheets)
videos/          NAME-short.mp4 (about 20 s), NAME-long.mp4 (about 45 s), NAME-cover.png
```

A second download called **extra-details** holds the working files. Ignore it.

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
   `promo_bot/make_video.py`, `promo_bot/package_results.py`, `promo_bot/style_guide.json`,
   `promo_bot/requirements.txt`.
   Delete any old `promo_bot/generate_content.py` and `promo_bot/calculators.json`.
2. Actions tab -> **Promo content and video (all calculators)** -> Run workflow.
3. Choose **scope** (`all`, one category, or `single` plus a slug like `gpa`),
   **video_limit** (how many calculators get videos, default 3),
   **video_start** (skip this many first, so run 2 can use 3 to continue) and
   **video_version** (`both`, `short` or `long`).
4. When the run is green, scroll down and download **promo-ready**. Open `START_HERE.txt` first.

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

## Teaching the bot your style: `promo_bot/style_guide.json`

Open this file in GitHub (pencil icon) and edit it. It is read on every run.

| Setting | What it does |
|---|---|
| `language`, `tone`, `post_lines` | Your style choices (English, helpful teacher, 3 to 4 lines) |
| `focus_first` | Calculators that go first in the calendar and in video order (now: gpa, cgpa, sgpa) |
| `banned_words` | Words the bot must never use |
| `extra_rules` | Any extra rules in plain English |
| `good_examples` | Paste posts you like. The AI copies their style |
| `bad_examples` | Paste posts you dislike. The AI avoids that style |
| `brand_hashtag` | Added to every post |

Honest limit: without a `GEMINI_API_KEY`, the bot uses built-in templates. They
follow your tone, length, banned words and focus list, but they cannot learn from
your example posts. Only the AI mode learns from `good_examples` / `bad_examples`.

Style choices so far: English only, helpful-teacher tone, 3 to 4 line posts
(finance and health posts get one extra disclaimer line), animated explainer
videos in short and long versions.

## Roadmap

- [x] Phase 1: GPA content and video
- [x] Phase 2: content, calendar and videos for all 53 calculators
- [x] Phase 3: animated explainer videos (short and long) with captions
- [x] Phase 4: `style_guide.json` (tone, banned words, focus list, examples)
- [ ] Phase 4b: add your liked example posts and test the AI mode on GitHub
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
  explainer videos in short and long versions. Focus calculators: gpa, cgpa, sgpa.
  Posts are now 3-4 lines (5 for finance/health with a disclaimer line).
- 2026-11-29: built animated video maker v3 (short and long, captions,
  thumbnail). Tested locally with silent video and a fake voice. The real
  voice and AI text still need a first run on GitHub.
- Known first-run issue: files must be in the right folders (the workflow now
  checks this and lists what it finds).
