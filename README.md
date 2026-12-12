# Humpy Calculator — Cartoon 3D Intro Ad

This GitHub Actions project creates a portrait 3D animated advertisement with:
- A cartoon student struggling with a calculation.
- A friendly robot entering and introducing Humpy Calculator.
- Feature showcase cards.
- A final `humpycalculator.com` end card.
- Two natural-sounding English neural voices generated with Edge TTS.

## Output

The workflow uploads an artifact named **HumpyCalculator-3D-Intro-Ad** containing:

`humpycalculator_intro_1080x1920.mp4`

Target format: 1080 × 1920, 25 fps, approximately 55 seconds.

## 1. Create the GitHub repository

1. Open GitHub and create a new repository, for example `HumpyCalculator-Intro-Ad`.
2. Download and extract this ZIP file.
3. Upload the extracted files and folders to the root of the repository.
4. Commit the files to the `main` branch.

Your repository should look like this:

```text
HumpyCalculator-Intro-Ad/
├── .github/
│   └── workflows/
│       └── render-intro-ad.yml
├── blender/
│   └── intro_ad.py
├── scripts/
│   └── generate_voice.py
└── README.md
```

## 2. Run the animation

1. Open the repository on GitHub.
2. Select **Actions**.
3. Choose **Humpy Calculator - 3D Intro Advertisement**.
4. Click **Run workflow**.
5. Select the `main` branch and click **Run workflow** again.
6. Open the running workflow and wait for the job to finish.

The first render may take a while. The workflow uses a cloud runner, but Blender rendering at 1080 × 1920 is computationally intensive. If GitHub cancels the job for time or resource limits, reduce the render resolution in `blender/intro_ad.py` to 720 × 1280 for a test.

## 3. Download the video

When the workflow shows a green check:
1. Open the completed workflow run.
2. Scroll to **Artifacts**.
3. Download **HumpyCalculator-3D-Intro-Ad**.
4. Extract the ZIP to get the MP4.

## 4. Change the voices

Open `scripts/generate_voice.py`.

Current voices:
- Boy: `en-US-GuyNeural`
- Robot: `en-US-AriaNeural`

Both are natural human-like English voices. The robot voice is intentionally not robotic or metallic, matching your choice.

## 5. Edit the dialogue

The lines are in the `LINES` list in `scripts/generate_voice.py`. Edit the text but keep the Python list structure and voice names intact.

## 6. Edit the website features shown

The current feature claims are deliberately general:
- Useful online calculators.
- Different calculation categories.
- Quick results and step-by-step help where available.

Check that each statement matches the live website before publishing. If a particular calculator does not provide steps, change the wording to avoid promising that feature universally.

## Important notes

- This is a first complete, automatically generated 3D version using procedural cartoon characters made from Blender shapes. It is not a studio-quality character rig or a detailed Pixar-style production.
- The scene is a single continuous 3D set with animated entrances, floating feature cards, and an end card; it is not a sequence of fully modeled cinematic locations.
- The workflow uses GitHub-hosted Ubuntu runners and does not require your Windows laptop to render.
- No API key or paid AI API is required. Edge TTS needs internet access during the workflow.
- This intro-ad workflow is separate from your existing daily HumpyAdAgent scheduled task.
