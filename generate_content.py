"""Step 1 of the promo bot: generate the TEXT content for one calculator.

What it makes (in promo_bot/output/<slug>/):
  - content.json       machine-readable pack
  - content.md         human-readable pack you copy/paste into Facebook
  - video_script.json  slide-by-slide script used by make_video.py

Design rule: the MATH is always computed here in Python, never by the AI,
so the numbers shown in your videos are always correct. The AI (optional)
only writes the wording of hooks and posts.

Works with zero keys (template mode). If GEMINI_API_KEY is set, it asks
Gemini for fresher wording and falls back to templates if anything fails.
"""
import argparse
import json
import os
import re
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import urlencode

import requests

ROOT = Path(__file__).resolve().parent

GRADE_POINTS = {
    "A": "4.0", "A-": "3.7", "B+": "3.3", "B": "3.0", "B-": "2.7",
    "C+": "2.3", "C": "2.0", "D": "1.0", "F": "0.0",
}
SAMPLE_COURSES = [("Math", 3, "A"), ("Physics", 4, "B"),
                  ("English", 3, "A-"), ("History", 2, "B+")]


def q(value, places="0.01"):
    return Decimal(value).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def compute_gpa_example(courses):
    rows, total_points, total_credits = [], Decimal("0"), Decimal("0")
    for name, credits, grade in courses:
        gp = Decimal(GRADE_POINTS[grade])
        pts = Decimal(credits) * gp
        total_points += pts
        total_credits += Decimal(credits)
        rows.append({"course": name, "credits": credits, "grade": grade,
                     "grade_points": str(gp), "points": str(q(pts, "0.1"))})
    gpa = total_points / total_credits
    return {"rows": rows, "total_points": str(q(total_points, "0.1")),
            "total_credits": str(total_credits), "gpa": str(q(gpa))}


def tracking_url(base, slug, medium):
    params = {"utm_source": "facebook", "utm_medium": medium,
              "utm_campaign": slug}
    sep = "&" if "?" in base else "?"
    return base + sep + urlencode(params)


# ---------------------------------------------------------------- templates
def template_content(calc, ex, link):
    name = calc["name"]
    gpa = ex["gpa"]
    return {
        "video_hooks": [
            "Want your exact GPA without confusing math?",
            "Here is how your GPA is really calculated.",
            "Stop guessing your grades. Do this instead.",
        ],
        "facebook_posts": [
            f"How is your GPA calculated? Multiply each course's credits by "
            f"its grade points, add everything up, then divide by total "
            f"credits. Our free {name} shows every step. {link}",
            f"Example: 4 courses, 12 credits, GPA {gpa}. Want to see how we "
            f"got there? The full step-by-step is on Humpy Calculator. {link}",
            f"Semester over and you want to know where you stand? Try the "
            f"free {name} with formula and steps. {link}",
        ],
        "faqs": [
            {"q": "How do you calculate GPA?",
             "a": "Multiply each course's credit hours by its grade points, "
                  "add the results, then divide by the total credit hours."},
            {"q": "What is a good GPA?",
             "a": "It depends on your school and goals, but on a 4.0 scale "
                  "3.0 is usually seen as solid and 3.5 or more as strong."},
            {"q": "What is the difference between semester and cumulative GPA?",
             "a": "Semester GPA covers one term. Cumulative GPA covers all "
                  "terms combined, weighted by credit hours."},
        ],
        "hashtags": ["#GPA", "#GPACalculator", "#StudyTips", "#CollegeLife",
                     "#StudentLife"],
    }


# --------------------------------------------------------------------- AI
def ai_content(calc, ex, link):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
    prompt = f"""You write social media copy for a free website called
Humpy Calculator. Calculator: {calc['name']}. Audience: {calc['audience']}.
Link to include in posts: {link}
Worked example (already computed, do NOT recalculate or change numbers):
{json.dumps(ex)}

Return ONLY JSON with these keys:
  "video_hooks": 5 short spoken hooks (max 12 words each),
  "facebook_posts": 5 posts (max 280 characters each, include the link),
  "faqs": 3 objects with "q" and "a" (a = 1-2 plain sentences),
  "hashtags": 6 hashtags.
Rules: friendly, simple English. No fake statistics, no claims like
'#1', 'best' or 'trusted by millions'. Do not promise anything the
calculator may not do. Each post should be different in angle."""
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           f"{model}:generateContent")
    try:
        r = requests.post(
            url,
            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
            json={"contents": [{"parts": [{"text": prompt}]}],
                  "generationConfig": {"responseMimeType": "application/json",
                                       "temperature": 0.9}},
            timeout=60)
        r.raise_for_status()
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
        data = json.loads(text)
        for k in ("video_hooks", "facebook_posts", "faqs", "hashtags"):
            if not isinstance(data.get(k), list) or not data[k]:
                raise ValueError(f"missing key {k}")
        return data
    except Exception as e:  # never crash the workflow because of the AI
        print(f"[warn] AI step failed, using templates instead: {e}",
              file=sys.stderr)
        return None


# ------------------------------------------------------------ video script
def build_video_script(calc, ex, hook, link_text):
    rows = ex["rows"]
    course_lines = [
        f"{r['course']} ({r['grade']}): {r['credits']} x {r['grade_points']} = {r['points']}"
        for r in rows
    ]
    spoken_rows = ". ".join(
        f"{r['course']}, {r['credits']} credits, grade {r['grade']}, "
        f"gives {r['points']} points" for r in rows)
    return {
        "title": calc["name"],
        "voice": "en-US-AriaNeural",
        "slides": [
            {"title": "GPA in 3 steps", "lines": [hook],
             "voice": hook},
            {"title": "The formula",
             "lines": ["GPA =", "total grade points", "divided by", "total credits"],
             "voice": "Here is the formula. GPA equals total grade points, "
                      "divided by total credits."},
            {"title": "Step 1: credits x points", "lines": course_lines,
             "voice": "Step one. Multiply each course's credits by its grade "
                      f"points. {spoken_rows}."},
            {"title": "Step 2: add them up",
             "lines": [f"Points: {ex['total_points']}",
                       f"Credits: {ex['total_credits']}"],
             "voice": f"Step two. Add everything up. That is "
                      f"{ex['total_points']} points over {ex['total_credits']} credits."},
            {"title": "Step 3: divide",
             "lines": [f"{ex['total_points']} / {ex['total_credits']}",
                       f"GPA = {ex['gpa']}"],
             "voice": f"Step three. Divide. {ex['total_points']} divided by "
                      f"{ex['total_credits']} equals {ex['gpa']}."},
            {"title": "Try it with your grades",
             "lines": ["Free GPA calculator", "with every step shown", link_text],
             "voice": "Want to try it with your own grades? Use the free GPA "
                      "calculator on Humpy Calculator."},
        ],
    }


def write_markdown(path, calc, ex, content, link):
    lines = [f"# Promo pack: {calc['name']}", "",
             f"Tracked link: {link}", "",
             "## Worked example (computed by code)", ""]
    for r in ex["rows"]:
        lines.append(f"- {r['course']}: {r['credits']} credits, grade "
                     f"{r['grade']} -> {r['points']} points")
    lines += [f"- Total: {ex['total_points']} points / {ex['total_credits']} "
              f"credits = **GPA {ex['gpa']}**", "", "## Facebook posts", ""]
    for i, p in enumerate(content["facebook_posts"], 1):
        lines.append(f"{i}. {p}\n")
    lines += ["## Hashtags", "", " ".join(content["hashtags"]), "",
              "## Video hooks", ""]
    lines += [f"- {h}" for h in content["video_hooks"]]
    lines += ["", "## FAQ ideas (also good for the calculator page)", ""]
    for f in content["faqs"]:
        lines.append(f"**{f['q']}**  \n{f['a']}\n")
    lines += ["> Review everything before posting. This bot never posts for you."]
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--calculator", default="gpa-calculator")
    args = ap.parse_args()

    cfg = json.loads((ROOT / "calculators.json").read_text(encoding="utf-8"))
    calc = next((c for c in cfg["calculators"] if c["slug"] == args.calculator), None)
    if not calc:
        names = ", ".join(c["slug"] for c in cfg["calculators"])
        sys.exit(f"Unknown calculator '{args.calculator}'. Available: {names}")
    if calc["type"] != "gpa":
        sys.exit("Only the 'gpa' type is built so far (see README roadmap).")

    ex = compute_gpa_example(SAMPLE_COURSES)
    link = tracking_url(calc["url"], calc["slug"], "social")

    content = ai_content(calc, ex, link)
    mode = "ai"
    if content is None:
        content, mode = template_content(calc, ex, link), "template"
    print(f"[info] content mode: {mode}")

    out = ROOT / "output" / calc["slug"]
    out.mkdir(parents=True, exist_ok=True)
    pack = {"calculator": calc["name"], "mode": mode, "tracked_link": link,
            "example": ex, **content}
    (out / "content.json").write_text(json.dumps(pack, indent=2), encoding="utf-8")
    write_markdown(out / "content.md", calc, ex, content, link)

    script = build_video_script(calc, ex, content["video_hooks"][0],
                                cfg["brand"]["site"].replace("https://", ""))
    (out / "video_script.json").write_text(json.dumps(script, indent=2),
                                           encoding="utf-8")
    print(f"[ok] wrote content for {calc['name']} to {out}")


if __name__ == "__main__":
    main()
