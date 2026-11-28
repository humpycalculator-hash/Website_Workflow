# Humpy Calculator promo bot

Makes Facebook-ready posts, captions and a short vertical video for one
calculator at a time. **You review and post everything yourself.** The bot
never posts, never spends money, and never changes your website.

## How it works (the big picture)

```
calculators.json ──► generate_content.py ──► content.md      (posts to copy)
                          │                  content.json
                          └──────────────► video_script.json
                                                  │
                                           make_video.py ──► video.mp4
                                                             slides/*.png
```

1. **`calculators.json`** is the list of calculators you want to promote.
   Each has a name, a page URL, and target keywords.
2. **`generate_content.py`** works out a real example in code (for GPA:
   4 courses, 12 credits, GPA 3.48), then writes Facebook posts, hooks,
   hashtags and FAQ ideas. If a `GEMINI_API_KEY` secret exists, an AI writes
   the wording; if not, built-in templates are used. The math is never done
   by the AI, so numbers in your videos are always right.
3. **`make_video.py`** draws six slides (1080x1920, the vertical format),
   adds a free voiceover (edge-tts), and joins them with ffmpeg.
   If the voiceover fails, you still get a silent video with on-screen text.
4. **`.github/workflows/promo-content.yml`** is the button. It starts a
   fresh computer on GitHub, installs the tools, runs steps 2 and 3, and
   saves the results for you to download.

## Setup (one time, about 10 minutes)

1. Copy the `.github` folder and the `promo_bot` folder into your
   `Website_Workflow` repo (keep the folder names). Commit and push.
2. *(Optional)* For AI-written posts: get a free API key in Google AI
   Studio, then in GitHub go to Settings -> Secrets and variables ->
   Actions -> New repository secret, name it `GEMINI_API_KEY`. If the model
   name has changed, set a `GEMINI_MODEL` value in the workflow `env`.
3. Go to the **Actions** tab -> **Promo content and video** -> **Run
   workflow**.
4. When it turns green, open the run and download the artifact named
   `promo-gpa-calculator`. Inside: `video.mp4`, `content.md`, `slides/`.
5. Check the video and text, then post them on your Facebook page.

## Things to know

- **The tracked link** in posts adds `utm_` tags so Google Analytics can show
  which visitors came from Facebook. Change `url` in `calculators.json` to
  your dedicated GPA calculator page as soon as it exists. Right now it
  points at the Math category page.
- **edge-tts is free but unofficial.** It uses Microsoft's online voices
  without an API key. It can break or change. That's why the video still
  builds without it.
- **Free limits change.** Check current GitHub Actions minutes and the
  Gemini free tier before relying on them.
- **Facebook rewards variety.** Don't post the same video repeatedly. Rotate
  hooks and posts from `content.md`.

## Roadmap (the long journey)

- [x] Phase 1: GPA content pack and a simple step-by-step video
- [ ] Phase 2: A strong dedicated GPA calculator page (copy, formula, worked
      example, FAQs, FAQ schema). This is what actually ranks in Google.
- [ ] Phase 3: Fix the audit bot's false "missing calculator" results, and add
      Search Console data so we know which keywords and pages to focus on
- [ ] Phase 4: More calculators (percentage, CGPA, EMI...) using the same
      workflow, plus long-tail keyword targets
- [ ] Phase 5: Better videos (more styles, background visuals), weekly
      schedule, results tracking

## Project log (paste this into a new chat to restore context)

- Project: Humpy Calculator (humpycalculator.com), built by the user and two
  friends. Goal: rank high on Google for "GPA calculator" and promote on the
  Humpy Calculator Facebook page.
- Repo: humpycalculator-hash/Website_Workflow. Existing SEO audit bot output:
  audit report, action plan, promo pack. Audit health score was 90/100 on
  2026-11-28. Known issues: long titles on 4 category pages, thin /formulas/
  page, About page not linked, weak internal linking, no ads.txt.
- Decision: posting stays manual. The bot only generates files.
- Decision: videos are simple templated slide videos (free, no GPU).
- 2026-11-28: Built promo_bot v1 (this folder). Tested locally in template
  mode with silent video. Voiceover and AI text still to be tested on GitHub.
