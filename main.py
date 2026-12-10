"""Humpy Calculator - AI Ad Agent.

One run = one finished ad:
  1. PLAN     pick the next calculator, language, voice and ad angle
  2. WRITE    Gemini writes the script; the agent checks it (numbers, length,
              language, banned claims) and makes the model rewrite it if needed
  3. VOICE    neural voice-over -> cleaned, compressed, loudness-normalised
  4. SOUND    synthesized sound effects + music bed, mixed under the voice
  5. RENDER   Chromium draws every frame of the cartoon ad in 4K (2160x3840)
  6. CHECK    ffprobe verifies resolution, length and audio
  7. DELIVER  video + caption + QA report to your Telegram

Run:  python main.py        (needs config.json and calculators.csv beside it)
Env:  GEMINI_API_KEY (required), TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID (optional),
      QUALITY=4k|1080p, FORCE_LANG=hindi|urdu|english, FORCE_INDEX=<row number>
"""
import asyncio
import csv
import datetime
import json
import multiprocessing as mp
import os
import random
import re
import shutil
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
WORK = OUT / "work"
LOG = ROOT / "posts_log.csv"
PERF = ROOT / "performance.csv"      # you paste Instagram numbers here -> the agent learns from them
CFG = json.load(open(ROOT / "config.json", encoding="utf-8"))

QUALITY = (os.getenv("QUALITY") or CFG.get("quality", "4k")).strip().lower()
SCALE = 2 if QUALITY == "4k" else 1          # 1080x1920 x SCALE  ->  2160x3840 for 4K

LANGS = {
    "hindi": {"label": "Hindi, written in Devanagari script", "gtts": "hi", "rate": "+4%",
              "voices": ["hi-IN-MadhurNeural", "hi-IN-SwaraNeural"], "script": r"[\u0900-\u097F]"},
    "urdu": {"label": "Urdu, written in Urdu (Perso-Arabic) script", "gtts": "ur", "rate": "+4%",
             "voices": ["ur-PK-AsadNeural", "ur-PK-UzmaNeural"], "script": r"[\u0600-\u06FF]"},
    "english": {"label": "English", "gtts": "en", "rate": "+6%",
                "voices": ["en-US-AndrewNeural", "en-US-AriaNeural"], "script": None},
}

# The agent rotates ad angles so daily videos never feel repeated.
ANGLES = [
    ("pain point", "open with a relatable frustration this calculator removes"),
    ("speed challenge", "'solve it in 10 seconds' energy, fast and punchy"),
    ("student life", "speak to students with exams, assignments and deadlines"),
    ("common mistake", "people often get this wrong by hand; show it done right, with steps"),
    ("did you know", "start with a surprising fact connected to the topic"),
    ("everyday life", "a real situation where a normal person needs this answer"),
]

SITUATIONS = {   # what the viewer sees in scene 1, so the script and the picture tell the same story
    "finance": "a person at a desk, stressed by bills and a loan offer",
    "math": "a student at a desk with homework and a deadline",
    "physics": "a student in a science lab puzzled by a physics problem",
    "chemistry": "a student in a chemistry lab unsure about a calculation",
    "health": "a person at the gym wondering about their body numbers",
    "conversion": "a traveler with a suitcase, confused by different units or currencies",
}

PERSONA_GENDER = {"boy": "m", "girl": "f", "hijab": "f", "shop": "m", "office": "m", "dupatta": "f", "gym": "m", "uncle": "m"}
PERSONA_DESC = {
    "boy": "a young man in a teal t-shirt", "girl": "a young woman with long dark hair", "hijab": "a young woman in a purple headscarf",
    "shop": "a shopkeeper in a red cap with a moustache", "office": "an office worker with glasses and a red tie",
    "dupatta": "a young woman with a bun and a yellow dupatta", "gym": "a fit young man with a white headband",
    "uncle": "a grey-haired uncle with glasses and a beard",
}
SETTING_DESC = {
    "couch": "sitting on a purple couch at home", "travel": "sitting on a couch next to a packed suitcase", "bench": "sitting on a gym bench",
    "desk": "sitting at a wooden desk with papers and a laptop", "lab": "sitting at a science lab bench", "bank": "sitting behind a bank counter",
    "shop": "sitting behind a shop counter with a SALE sign", "car": "sitting in a parked car behind the steering wheel",
}
# used only when calculators.csv has no story columns (older files): one default story look per category
CATEGORY_LOOK = {
    "finance": ("office", "desk", "calendar", "coin"), "math": ("girl", "desk", "blackboard", "pi"),
    "physics": ("boy", "lab", "atom", "rocket"), "chemistry": ("hijab", "lab", "periodic", "flask"),
    "health": ("gym", "bench", "heart", "heart"), "conversion": ("boy", "travel", "map", "globe"),
}


def story_look(row):
    d = CATEGORY_LOOK.get((row.get("category") or "").strip().lower(), ("boy", "couch", "calendar", "coin"))
    return {"persona": (row.get("persona") or d[0]).strip(), "setting": (row.get("setting") or d[1]).strip(),
            "decor": (row.get("decor") or d[2]).strip(), "thought": (row.get("thought") or d[3]).strip()}


def pick_voices(lang, persona):
    """(character voice, narrator voice): the character speaks scene 1, the narrator the rest - opposite genders."""
    v = CFG.get("voices", {}).get(lang) or LANGS[lang]["voices"]
    v = [v] if isinstance(v, str) else list(v)
    male, female = v[0], (v[1] if len(v) > 1 else v[0])
    return (male, female) if PERSONA_GENDER.get(persona, "m") == "m" else (female, male)


BANNED = re.compile(r"\b(best|number one|no\.? ?1|#1|guarantee\w*|100 ?%|miracle|cure[sd]?)\b", re.I)


TIMES, _LAP = {}, [time.time()]


def lap(name):
    """Records how many seconds the step since the previous lap took (shown in the log and report)."""
    now = time.time()
    TIMES[name] = round(now - _LAP[0], 1)
    _LAP[0] = now
    print(f"[time] {name}: {TIMES[name]} s", flush=True)


def run(cmd):
    try:
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    except subprocess.CalledProcessError as e:
        print(e.stderr[-2500:])
        raise


# ================================================================ 1. PLAN
def learn_from_results():
    """Reads performance.csv (numbers copied from Instagram Insights) and joins it with posts_log.csv.
    Returns the best angles and the best hooks once there are at least 6 scored posts."""
    if not PERF.exists() or not LOG.exists():
        return {}
    log = {str(r.get("index", "")).strip(): r for r in csv.DictReader(open(LOG, encoding="utf-8"))}
    scored = []
    for r in csv.DictReader(open(PERF, encoding="utf-8-sig")):
        try:
            views = float(r.get("views") or 0)
            if views <= 0:
                continue
            eng = (float(r.get("likes") or 0) + 2 * float(r.get("comments") or 0)
                   + 3 * float(r.get("saves") or 0) + 4 * float(r.get("shares") or 0)) / max(views, 50)
            score = 100 * eng * (0.7 + 0.3 * min(1.0, views / 5000))
        except ValueError:
            continue
        row = log.get(str(r.get("index", "")).strip())
        if row and row.get("angle"):
            scored.append((score, row))
    if len(scored) < 6:
        return {"posts": len(scored)}
    by = {}
    for sc, row in scored:
        by.setdefault(row["angle"], []).append(sc)
    ranking = sorted(by, key=lambda a: -sum(by[a]) / len(by[a]))
    hooks = [row["hook"] for sc, row in sorted(scored, key=lambda x: -x[0])[:3] if row.get("hook")]
    return {"posts": len(scored), "ranking": ranking, "hooks": hooks}


def plan_brief():
    rows = [r for r in csv.DictReader(open(ROOT / "calculators.csv", encoding="utf-8-sig")) if r.get("name")]
    if not LOG.exists():
        LOG.write_text("date,index,language,calculator,angle,hook\n", encoding="utf-8")
    done = sum(1 for _ in open(LOG, encoding="utf-8")) - 1
    test = bool(os.getenv("FORCE_INDEX") or os.getenv("FORCE_LANG"))   # manual test runs are not logged
    n = int(os.getenv("FORCE_INDEX") or done)
    langs = CFG["languages"]
    lang = (os.getenv("FORCE_LANG") or langs[(n + n // len(rows)) % len(langs)]).strip().lower()
    if lang not in LANGS:
        raise SystemExit(f"Unknown language '{lang}'. Use hindi, urdu or english.")
    angle = ANGLES[n % len(ANGLES)]
    learn = learn_from_results()
    if learn.get("ranking"):                     # 60% of the time use one of your two best-performing angles
        rnd = random.Random(n)
        if rnd.random() < 0.6:
            best = rnd.choice(learn["ranking"][:2])
            angle = next((a for a in ANGLES if a[0] == best), angle)
    return {"n": n, "row": rows[n % len(rows)], "lang": lang, "angle": angle, "test": test,
            "top_hooks": learn.get("hooks", []), "learn": learn}


# ================================================================ 2. WRITE + SELF-CHECK
def write_script(brief, feedback, style=""):
    row, lang, (angle, angle_hint) = brief["row"], brief["lang"], brief["angle"]
    given_in = (row.get("example_inputs") or "").strip()
    given_out = (row.get("example_result") or "").strip()
    if given_in and given_out:
        example = (f"Use EXACTLY this example (translate the labels only, keep every number):\n"
                   f"inputs: {given_in}\nresult: {given_out}")
    else:
        example = ("Invent a simple, realistic example with 2-3 inputs and easy round numbers. "
                   "Calculate the result very carefully and double-check the arithmetic.")
    style_line = f"Creative style for this version: {style}.\n" if style else ""
    hooks_line = ("Hooks that performed best on this account so far (learn the pattern, do not copy): "
                  + " | ".join(brief["top_hooks"]) + ".\n") if brief.get("top_hooks") else ""
    look = story_look(row)
    seed = (row.get("story") or "").strip() or SITUATIONS.get((row.get("category") or "").strip().lower(), "a person looking worried at their phone")
    fmt = (row.get("format") or "relatable moment").strip()
    sit = f"{PERSONA_DESC.get(look['persona'], 'a person')} {SETTING_DESC.get(look['setting'], 'looking worried')}"
    sit_old = SITUATIONS.get((row.get("category") or "").strip().lower(), "a person looking worried at their phone")
    en_field = ('\n "english_subtitles": ["5 short English lines, one per scene, translating the five narrations"],'
                if lang != "english" and CFG.get("bilingual", True) else "")
    fix = ("\nYour previous attempt was rejected. Fix ALL of these problems:\n- " + "\n- ".join(feedback)
           if feedback else "")
    prompt = f"""You are the creative director of an ad agency writing a short vertical video ad (Instagram Reel, about 25 seconds) for ONE free online calculator.
Website: {CFG['site_name']}  ({CFG['site_url']})
Calculator: {row['name']}  (category: {row.get('category', '')})
What it does: {row.get('description', '')}
Ad angle: {angle} - {angle_hint}.
{style_line}{hooks_line}Story seed - tell THIS specific story, not a generic one: {seed}
Story format: {fmt}.
On screen in scene 1: {sit}. The hook must fit that picture.
Scene 1 is spoken by the CHARACTER in first person (their inner thoughts, using 'I'); scenes 2 to 5 are spoken by a narrator. A short everyday character name is welcome if it feels natural.
Tell ONE micro-story:
1 HOOK - the character's own words: a relatable moment of doubt or stress in that situation, ending on a curiosity gap.
2 PURPOSE - the 'aha': what this calculator is for, in plain words, and what you can stop worrying about.
3 DEMO - how simple it is: type the numbers, tap once.
4 RESULT - the payoff: certainty, the answer plus the steps, time saved.
5 CTA - one clear action with a reason: open the link in bio, it is free and shows every step.
Language for ALL text and narration: {LANGS[lang]['label']}.
{example}
Voice-over rules: the narration is read aloud by a voice actor. Short, natural spoken sentences. Say numbers the way a person says them aloud, spelled out as words in the target language (never digits) and say units in full. The on-screen inputs and result keep digits 0-9.
Claim rules: no fake claims, no "best", no "number one", no guarantees, no testimonials. Mention the website name once, in the last scene. The site shows the formula and a step-by-step solution for every answer, and nothing you type leaves the browser: you may mention one of these, never invent other features. For health and finance, call results an estimate and never give medical or financial advice.{fix}
Return ONLY JSON in this shape:
{{"hook_text": "max 9 words, a relatable problem or question shown on screen",
 "hook_narration": "8-14 words, spoken",
 "purpose_text": "max 7 words, what this calculator is for, shown as a title",
 "purpose_narration": "14-24 words, explains in simple words what this calculator is for and how it helps; no digits",
 "demo_narration": "15-25 words, says what the user types in",
 "inputs": [{{"label": "short label", "value": "value with unit"}}],
 "result_label": "short label",
 "result_value": "the result, e.g. 10,138 or 22.9",
 "result_narration": "15-25 words, says the instant result",
 "cta_narration": "10-18 words, invites viewers to try it free on the website, link in bio",
 "caption": "engaging Instagram caption, ends with a question",{en_field}
 "hashtags": ["#..."]}}
Use at most 4 inputs. 10-14 hashtags. The ad has 5 scenes: hook, purpose, demo, result, call to action."""
    return gemini_json(prompt)


def gemini_json(prompt):
    """Asks Gemini (free tier) and returns parsed JSON. Tries several model names so renames do not break the run."""
    models = [m for m in [os.getenv("GEMINI_MODEL"), "gemini-3.5-flash", "gemini-3.5-flash-lite",
                          "gemini-flash-latest"] if m]
    last = None
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        for attempt in range(3):
            r = requests.post(
                url, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=120,
                json={"contents": [{"parts": [{"text": prompt}]}],
                      "generationConfig": {"responseMimeType": "application/json"}})
            if r.status_code in (429, 500, 503) and attempt < 2:
                time.sleep(20 * (attempt + 1))
                continue
            break
        if r.status_code in (400, 404):
            print(f"model {model} unavailable ({r.status_code}): {r.text[:200]}")
            last = r
            continue
        r.raise_for_status()
        data = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
        return data[0] if isinstance(data, list) else data
    last.raise_for_status()


def nums(text):
    return {x.replace(",", "").rstrip(".") for x in re.findall(r"\d[\d,]*\.?\d*", str(text))}


def example_parts(row):
    ex_in = (row.get("example_inputs") or "").strip()
    ex_out = (row.get("example_result") or "").strip()
    if not (ex_in and "=" in ex_out):
        return None
    items = [x.split("=", 1) for x in ex_in.split(";") if "=" in x]
    label, value = ex_out.split("=", 1)
    return items, label.strip(), value.strip()


def qa_script(d, brief):
    """The agent's own review. Returns a list of problems (empty = approved)."""
    lang, row = brief["lang"], brief["row"]
    need = ["hook_text", "hook_narration", "purpose_text", "purpose_narration", "demo_narration", "inputs", "result_label", "result_value",
            "result_narration", "cta_narration", "caption", "hashtags"]
    miss = [k for k in need if not d.get(k)]
    if miss:
        return [f"missing fields: {', '.join(miss)}"]
    issues = []
    ins = d["inputs"]
    if not (isinstance(ins, list) and 1 <= len(ins) <= 4 and
            all(isinstance(i, dict) and i.get("label") and i.get("value") for i in ins)):
        return ["inputs must be a list of 1-4 items, each with label and value"]
    narr_keys = ["hook_narration", "purpose_narration", "demo_narration", "result_narration", "cta_narration"]
    for k in narr_keys:
        w = len(str(d[k]).split())
        if not 6 <= w <= 32:
            issues.append(f"{k} has {w} words (needs about 8-25)")
        if re.search(r"\d", str(d[k])):
            issues.append(f"{k} contains digits: spell numbers out as spoken words")
    if len(str(d["hook_text"]).split()) > 10:
        issues.append("hook_text must be at most 10 words")
    if len(str(d["purpose_text"]).split()) > 9:
        issues.append("purpose_text must be at most 8 words")
    pat = LANGS[lang]["script"]
    texts = [str(d[k]) for k in narr_keys] + [str(d["hook_text"]), str(d["purpose_text"])]
    if pat and not all(re.search(pat, t) for t in texts):
        issues.append(f"all narration and hook_text must be written in {LANGS[lang]['label']}")
    if lang == "english" and any(re.search(r"[\u0900-\u097F\u0600-\u06FF]", t) for t in texts):
        issues.append("English videos must not contain Hindi or Urdu script")
    if BANNED.search(" ".join(texts + [str(d["caption"])])):
        issues.append("remove banned claim words (best, number one, guarantee, 100%, miracle, cure)")
    if not (isinstance(d["hashtags"], list) and len(d["hashtags"]) >= 8):
        issues.append("need at least 8 hashtags")
    if lang != "english" and CFG.get("bilingual", True):
        en = d.get("english_subtitles")
        if not (isinstance(en, list) and len(en) >= 5):
            issues.append("english_subtitles must be a list of 5 English lines")
    ex = example_parts(row)
    if ex:
        items, _, value = ex
        shown = nums(" ".join(str(i["value"]) for i in ins))
        want = nums(" ".join(v for _, v in items))
        if not want <= shown or not nums(value) <= nums(d["result_value"]):
            issues.append("numbers differ from the required example (numbers)")
    return issues


def apply_example(d, row):
    """Last resort: put the verified numbers from calculators.csv into the script."""
    ex = example_parts(row)
    if not ex:
        return False
    items, label, value = ex
    d["inputs"] = [{"label": a.strip(), "value": b.strip()} for a, b in items][:4]
    d["result_label"], d["result_value"] = label, value
    return True


# ================================================================ 2b. CREATIVE TEAM (several agents)
# Writers (3 styles, in parallel) -> automatic checks -> Judge (a DIFFERENT free model if you add a key) -> Editor.
STYLES = [
    ("emotional story", "a warm, human micro-story that makes the viewer feel understood"),
    ("curiosity question", "open with a sharp question or surprising 'wait, what?' that makes people need the answer"),
    ("bold challenge", "a confident 'try it in 10 seconds' challenge, fast and punchy, without exaggerated claims"),
]
WEIGHTS = {"hook": 2.0, "clarity": 1.0, "emotion": 1.0, "cta": 1.5, "language": 1.5, "fit": 1.0}

# Free OpenAI-compatible APIs that can act as the judge. Add one key as the CRITIC_API_KEY secret.
CRITIC_PROVIDERS = {
    "groq": {"base": "https://api.groq.com/openai/v1", "prefer": ["llama-3.3-70b", "gpt-oss-120b", "llama-4", "qwen", "llama"]},
    "cerebras": {"base": "https://api.cerebras.ai/v1", "prefer": ["qwen-3-235b", "qwen-3-32b", "llama-4-scout", "gpt-oss"]},
    "mistral": {"base": "https://api.mistral.ai/v1", "prefer": ["mistral-large", "mistral-medium", "mistral-small", "open-mistral"]},
    "huggingface": {"base": "https://router.huggingface.co/v1", "prefer": ["Qwen2.5-72B", "Llama-3.3-70B", "Qwen3", "Llama"]},
}


def _loads_loose(text):
    text = str(text)
    a, b = text.find("{"), text.rfind("}")
    return json.loads(text[a:b + 1])


def _pick_model(base, headers, prefer):
    """Asks the provider which models exist today and picks the best match, so model renames never break the run."""
    r = requests.get(base + "/models", headers=headers, timeout=30)
    r.raise_for_status()
    ids = [m["id"] for m in r.json().get("data", []) if not re.search(r"whisper|guard|embed|tts|vision|moderat", m["id"], re.I)]
    for want in prefer:
        for i in ids:
            if want.lower() in i.lower():
                return i
    return ids[0]


def critic_json(prompt):
    """Second opinion. Uses another provider's free model when CRITIC_API_KEY is set (independent judgement),
    otherwise Gemini. Returns (json, who)."""
    prov = (os.getenv("CRITIC_PROVIDER") or CFG.get("critic_provider") or "").strip().lower()
    key = os.getenv("CRITIC_API_KEY")
    if prov in CRITIC_PROVIDERS and key:
        try:
            cfg, headers = CRITIC_PROVIDERS[prov], {"Authorization": "Bearer " + key}
            model = os.getenv("CRITIC_MODEL") or CFG.get("critic_model") or _pick_model(cfg["base"], headers, cfg["prefer"])
            r = requests.post(cfg["base"] + "/chat/completions", headers=headers, timeout=90,
                              json={"model": model, "temperature": 0.2, "messages": [{"role": "user", "content": prompt}]})
            r.raise_for_status()
            return _loads_loose(r.json()["choices"][0]["message"]["content"]), f"{prov}:{model}"
        except Exception as e:
            print(f"critic {prov} failed ({str(e)[:120]}); using Gemini instead")
    return gemini_json(prompt), "gemini"


def _summary(c):
    keys = ["hook_text", "hook_narration", "purpose_text", "purpose_narration", "demo_narration",
            "result_narration", "cta_narration", "caption"]
    return {k: c.get(k) for k in keys}


def judge(valid, brief):
    lang = LANGS[brief["lang"]]["label"]
    cands = [dict(id=i, **_summary(c)) for i, (_, c) in enumerate(valid)]
    prompt = f"""You are a strict, independent ad judge for a short vertical video ad promoting a free online calculator ({brief['row']['name']}).
Language of the ad: {lang}. Story seed: {brief['row'].get('story') or 'a worried person'}.
Score EVERY candidate from 1 to 10 on: hook (stops the scroll), clarity (one idea, simple words), emotion (feels human),
cta (clear reason to visit the website), language (natural, native-sounding), fit (matches the picture and the calculator).
Be critical: use the whole scale and do not give everyone the same score.
Candidates:
{json.dumps(cands, ensure_ascii=False)}
Return ONLY JSON: {{"scores": [{{"hook": 0, "clarity": 0, "emotion": 0, "cta": 0, "language": 0, "fit": 0, "note": "short reason"}}]}}
with exactly {len(cands)} entries, in the same order."""
    data, who = critic_json(prompt)
    sc = data["scores"]
    if len(sc) != len(valid):
        raise ValueError("judge returned the wrong number of scores")
    totals = [sum(float(x.get(k, 5)) * w for k, w in WEIGHTS.items()) / sum(WEIGHTS.values()) for x in sc]
    return totals, who, [x.get("note", "") for x in sc]


def polish(best, brief):
    """Editor agent: a native-language copy edit. Accepted only if every automatic check still passes."""
    lang = LANGS[brief["lang"]]["label"]
    prompt = f"""You are a native-speaker copy editor for ads in {lang}. Improve the script below: make the phrasing natural and punchy,
fix awkward or translated-sounding sentences, keep the meaning, keep every number, keep the same JSON keys and structure,
keep narration free of digits, and keep each line about the same length. Do not add claims.
Script JSON:
{json.dumps(best, ensure_ascii=False)}
Return ONLY the improved JSON with the same keys."""
    cand = gemini_json(prompt)
    if qa_script(cand, brief):
        return None
    if nums(" ".join(str(i["value"]) for i in cand["inputs"])) != nums(" ".join(str(i["value"]) for i in best["inputs"])) \
            or nums(cand["result_value"]) != nums(best["result_value"]):
        return None
    return cand


def creative_team(brief):
    """Returns (script, info). Raises if no writer produced a script that passes the automatic checks."""
    n = max(1, min(int(CFG.get("variants", 3)), len(STYLES)))
    styles = STYLES[:n]

    def write(st):
        try:
            return write_script(brief, [], f"{st[0]} - {st[1]}")
        except Exception as e:
            print(f"writer '{st[0]}' failed: {str(e)[:120]}")
            return None
    with ThreadPoolExecutor(max_workers=n) as ex:
        cands = list(ex.map(write, styles))
    valid = []
    for st, c in zip(styles, cands):
        if c is None:
            continue
        problems = qa_script(c, brief)
        print(f"  writer '{st[0]}': {'passed checks' if not problems else problems}")
        if not problems:
            valid.append((st, c))
    if not valid:
        raise RuntimeError("no writer produced a script that passed the checks")
    info = {"writers": n, "passed_checks": len(valid)}
    pick = 0
    if len(valid) > 1:
        try:
            totals, who, notes = judge(valid, brief)
            pick = max(range(len(valid)), key=lambda i: totals[i])
            info.update(judge=who, scores={valid[i][0][0]: round(totals[i], 1) for i in range(len(valid))}, why=notes[pick])
        except Exception as e:
            print("judge failed, keeping the first valid script:", str(e)[:120])
            info["judge"] = "failed"
    info["winner"] = valid[pick][0][0]
    best = valid[pick][1]
    try:
        better = polish(best, brief)
        if better is not None:
            best, info["edited"] = better, True
    except Exception as e:
        print("editor skipped:", str(e)[:120])
    print("creative team:", json.dumps(info, ensure_ascii=False))
    return best, info


# ================================================================ 3. VOICE
def synth_voice(text, lang, path, voices=None):
    cfg = LANGS[lang]
    voices = voices or CFG.get("voices", {}).get(lang) or cfg["voices"]
    voices = [voices] if isinstance(voices, str) else voices
    rate = CFG.get("voice_rate", {}).get(lang, cfg["rate"])
    try:
        import edge_tts
        for v in voices:
            try:
                asyncio.run(edge_tts.Communicate(text, v, rate=rate).save(str(path)))
                if path.exists() and path.stat().st_size > 1000:
                    return v
            except Exception as e:
                print(f"voice {v} failed: {e}")
    except ImportError:
        pass
    from gtts import gTTS   # cloud IPs are sometimes blocked by Microsoft -> fallback
    gTTS(text, lang=cfg["gtts"]).save(str(path))
    return "gTTS"


VOICE_FX = ("silenceremove=start_periods=1:start_duration=0.02:start_threshold=-45dB,"
            "highpass=f=75,lowpass=f=12500,acompressor=threshold=0.1:ratio=3:attack=5:release=90:makeup=2,"
            "alimiter=limit=0.92")


def duration(path):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                      "-of", "csv=p=0", str(path)]).strip())


# ================================================================ 4. RENDER (4K)
HTML = r"""<!doctype html><html><head><meta charset="utf-8"><style>
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:1080px;height:1920px;overflow:hidden;background:#000}
body{font-family:'Noto Sans','Noto Sans Devanagari','Noto Naskh Arabic','Noto Color Emoji','DejaVu Sans',sans-serif;color:#fff;position:relative}
#stage{position:absolute;inset:0;overflow:hidden}
#cvf{position:absolute;left:0;top:0;width:1080px;height:1920px}
.scene{position:absolute;inset:0;opacity:0}
.art,.syms,.ui{position:absolute;inset:0;overflow:hidden}
.art svg{position:absolute;left:0;top:0}
.sym{position:absolute;left:0;top:0;font-weight:800;font-size:110px;color:rgba(255,255,255,.16)}
.center{position:absolute;left:64px;right:64px;top:230px;bottom:580px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:40px;text-align:center}
.topbox{position:absolute;left:64px;right:64px;top:226px;display:flex;flex-direction:column;align-items:center;gap:14px;text-align:center}
.hook{display:flex;flex-wrap:wrap;justify-content:center;gap:0 24px;font-size:90px;font-weight:800;line-height:1.22;
 text-shadow:0 8px 0 #151a3a,5px 5px 0 #151a3a,-5px 5px 0 #151a3a,5px -5px 0 #151a3a,-5px -5px 0 #151a3a}
.w{display:inline-block}
.card{width:880px;padding:44px;border-radius:56px;background:#fff;color:#151a3a;border:8px solid #151a3a;box-shadow:14px 14px 0 #151a3a;display:flex;flex-direction:column;gap:28px}
.chead{display:flex;align-items:center;gap:22px;justify-content:center}
.ce{font-size:78px}.cn{font-size:54px;font-weight:800}
.field{text-align:start}
.lab{font-size:36px;font-weight:700;opacity:.7;margin-bottom:8px}
.val{min-height:104px;padding:20px 34px;border-radius:26px;background:#eef2ff;border:5px solid #151a3a;font-size:58px;font-weight:800;color:#151a3a}
.btnwrap{position:relative;align-self:center}
.btn{position:relative;overflow:hidden;display:flex;align-items:center;justify-content:center;padding:28px 86px;border-radius:999px;font-size:54px;font-weight:800;color:#151a3a;background:var(--acc);border:7px solid #151a3a;box-shadow:0 10px 0 #151a3a}
.shine{position:absolute;left:0;top:-10%;width:110px;height:120%;background:linear-gradient(90deg,transparent,rgba(255,255,255,.75),transparent)}
.cursor{position:absolute;left:55%;top:62%;font-size:100px;opacity:0;z-index:3;line-height:1}
.ripple{position:absolute;left:55%;top:62%;width:130px;height:130px;border:7px solid #151a3a;border-radius:50%;opacity:0;z-index:2}
.rays{position:absolute;left:-660px;top:-250px;width:2400px;height:2400px;border-radius:50%;
 background:repeating-conic-gradient(rgba(255,255,255,.24) 0deg 10deg,rgba(255,255,255,0) 10deg 20deg);
 -webkit-mask-image:radial-gradient(circle,#000 18%,transparent 62%);mask-image:radial-gradient(circle,#000 18%,transparent 62%)}
.okc{width:150px;height:150px;border-radius:50%;background:#4ade80;color:#151a3a;font-size:100px;font-weight:800;display:flex;align-items:center;justify-content:center;border:8px solid #151a3a;box-shadow:0 10px 0 #151a3a}
.react{position:absolute;right:-34px;top:-80px;font-size:120px;line-height:1}
.rcard{position:relative;padding:36px 56px;border-radius:56px;background:#fff;color:#151a3a;border:8px solid #151a3a;box-shadow:14px 14px 0 #151a3a;display:flex;flex-direction:column;align-items:center;gap:8px;max-width:940px}
.rl{font-size:54px;font-weight:800;opacity:.75}
.num{font-size:200px;font-weight:800;color:#151a3a;direction:ltr;unicode-bidi:isolate;line-height:1.05;text-shadow:9px 9px 0 var(--acc)}
.rn{font-size:44px;font-weight:700;opacity:.6}
.brand{font-size:74px;font-weight:800;line-height:1.15;text-shadow:0 7px 0 #151a3a,4px 4px 0 #151a3a,-4px 4px 0 #151a3a,4px -4px 0 #151a3a,-4px -4px 0 #151a3a}
.tag{font-size:34px;font-weight:700;text-shadow:0 4px 0 #151a3a,3px 3px 0 #151a3a,-3px 3px 0 #151a3a}
.big2{font-size:60px;padding:26px 96px}
.url{font-size:50px;font-weight:800;padding:12px 48px;border-radius:999px;border:6px solid #151a3a;background:#fff;color:#151a3a;box-shadow:0 8px 0 #151a3a;direction:ltr}
.sub{position:absolute;left:56px;right:56px;top:1400px;text-align:center;padding:24px 32px;border-radius:30px;background:rgba(21,26,58,.93);border:4px solid rgba(255,255,255,.9)}
.sn{font-size:46px;font-weight:800;line-height:1.35}
.en{font-size:32px;font-weight:600;opacity:.85;margin-top:8px;direction:ltr;unicode-bidi:plaintext;line-height:1.3}
.phone{width:620px;height:1085px;filter:drop-shadow(0 34px 38px rgba(0,0,0,.5))}
.phone svg{display:block}
.abar{font-size:46px;font-weight:700;padding:14px 44px;border-radius:999px;background:#fff;color:#151a3a;border:6px solid #151a3a;box-shadow:0 8px 0 #151a3a;direction:ltr;min-width:620px;min-height:92px;text-align:start}
.abar::before{content:"🔒  ";font-size:36px}
.chips3{display:flex;gap:14px;flex-wrap:wrap;justify-content:center}
.chip3{font-size:34px;font-weight:800;padding:8px 26px;border-radius:999px;background:#fff;color:#151a3a;border:5px solid #151a3a;box-shadow:0 6px 0 #151a3a}
.ptitle{font-size:58px;font-weight:800;padding:12px 40px;border-radius:999px;background:#fff;color:#151a3a;border:7px solid #151a3a;box-shadow:0 9px 0 #151a3a;max-width:940px;line-height:1.2}
.panel{width:880px;height:664px;border-radius:48px;background:#fff;border:8px solid #151a3a;box-shadow:14px 14px 0 #151a3a;overflow:hidden}
.viz{width:864px;height:648px}
.viz svg{display:block;width:864px;height:648px}
.fchip{font-size:40px;font-weight:700;padding:16px 36px;border-radius:26px;background:#151a3a;color:#fff;max-width:940px;direction:ltr;line-height:1.25}
.card.compact{gap:18px;padding:34px}
.compact .val{min-height:84px;padding:14px 30px;font-size:50px}
.compact .lab{font-size:32px;margin-bottom:4px}
#wipe{position:absolute;left:50%;top:50%;width:2800px;height:2600px;margin:-1300px 0 0 -1400px;opacity:0;
 background:linear-gradient(90deg,transparent 0%,var(--acc) 20%,var(--acc) 40%,#fff 50%,var(--acc2) 60%,var(--acc2) 80%,transparent 100%)}
#vig{position:absolute;inset:0;background:radial-gradient(ellipse at center,transparent 58%,rgba(0,0,0,.42) 100%)}
#grain{position:absolute;inset:0;opacity:.06}
#prog{position:absolute;left:0;top:0;height:10px;width:0;background:linear-gradient(90deg,var(--acc),var(--acc2))}
</style></head><body>
<div id="stage"></div><canvas id="cvf" width="1080" height="1920"></canvas>
<div id="wipe"></div><div id="vig"></div><div id="grain"></div><div id="prog"></div>
<script>
// ===== cartoon art builders (pure string functions) =====
const INK='#151a3a';
const SW=`stroke="${INK}" stroke-width="8" stroke-linejoin="round" stroke-linecap="round"`;
const SW5=`stroke="${INK}" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"`;
function mix(hex,t,to){const n=parseInt(hex.slice(1),16),r=n>>16,g=(n>>8)&255,b=n&255,T=to=='w'?255:0;const f=v=>Math.round(v+(T-v)*t);return '#'+[f(r),f(g),f(b)].map(v=>v.toString(16).padStart(2,'0')).join('')}
function badge(sym,fill){return `<circle r="72" fill="${fill}" ${SW}/><text y="28" font-size="86" font-weight="800" text-anchor="middle" fill="${INK}">${sym}</text>`}
const coin=`<circle r="74" fill="#ffd166" ${SW}/><circle r="50" fill="none" stroke="#e0a526" stroke-width="6"/><text y="28" font-size="80" font-weight="800" text-anchor="middle" fill="#b9791a">$</text>`;
function PROPS(C){return {
 finance:[coin,
  `<path d="M-85 -5L0 -82L85 -5Z" fill="#ff5d8f" ${SW}/><rect x="-62" y="-5" width="124" height="90" fill="#fff" ${SW}/><rect x="-20" y="28" width="40" height="57" fill="${C.acc}" ${SW}/>`,
  `<rect x="-76" y="10" width="42" height="64" fill="${C.acc}" ${SW}/><rect x="-21" y="-22" width="42" height="96" fill="#fff" ${SW}/><rect x="34" y="-64" width="42" height="138" fill="${C.acc2}" ${SW}/>`,
  badge('%','#fff'),coin],
 health:[
  `<path d="M0 62C-112 -12 -72 -92 0 -36C72 -92 112 -12 0 62Z" fill="#ff4d6d" ${SW}/>`,
  `<rect x="-70" y="-12" width="140" height="24" fill="#cbd5e1" ${SW}/><rect x="-100" y="-48" width="34" height="96" rx="10" fill="${C.acc2}" ${SW}/><rect x="66" y="-48" width="34" height="96" rx="10" fill="${C.acc2}" ${SW}/>`,
  `<path d="M0 -40C-80 -70 -90 40 -40 70C-15 85 15 85 40 70C90 40 80 -70 0 -40Z" fill="#4ade80" ${SW}/><path d="M0 -40Q5 -75 30 -85" fill="none" ${SW}/>`,
  `<path d="M0 -80C60 -10 70 30 40 65C15 90 -15 90 -40 65C-70 30 -60 -10 0 -80Z" fill="#7dd3fc" ${SW}/>`,
  `<circle r="72" fill="#fff" ${SW}/><path d="M-50 5H-20L-8 -32L12 40L24 5H50" fill="none" stroke="#ff4d6d" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>`],
 physics:[
  `<path d="M0 -100C50 -50 50 20 30 70H-30C-50 20 -50 -50 0 -100Z" fill="#fff" ${SW}/><circle cy="-30" r="20" fill="${C.acc}" ${SW}/><path d="M-30 30L-70 82L-30 70ZM30 30L70 82L30 70Z" fill="#ff5d8f" ${SW}/><path d="M-18 76Q0 145 18 76Z" fill="#ffb703" ${SW}/>`,
  `<g fill="none" ${SW}><ellipse rx="92" ry="34"/><ellipse rx="92" ry="34" transform="rotate(60)"/><ellipse rx="92" ry="34" transform="rotate(120)"/></g><circle r="20" fill="#ff5d8f" ${SW}/>`,
  `<ellipse rx="104" ry="28" transform="rotate(-18)" fill="none" ${SW}/><circle r="58" fill="#ff9f43" ${SW}/><path d="M-100 8Q0 40 100 -26" transform="rotate(-8)" fill="none" ${SW}/>`,
  `<path d="M12 -92L-50 10H-5L-22 92L56 -22H8Z" fill="#ffd166" ${SW}/>`,
  badge('Ω','#fff')],
 chemistry:[
  `<path d="M-52 22H52L80 62Q92 92 60 92H-60Q-92 92 -80 62Z" fill="#4ade80"/><path d="M-26 -92H26V-30L80 62Q92 92 60 92H-60Q-92 92 -80 62L-26 -30Z" fill="none" ${SW}/>`,
  `<g transform="rotate(25)"><rect x="-26" y="-90" width="52" height="170" rx="26" fill="#fff" ${SW}/><rect x="-16" y="0" width="32" height="72" rx="16" fill="${C.acc}"/></g>`,
  `<path d="M-50 30L0 -40L50 30" fill="none" ${SW}/><circle cx="-50" cy="30" r="26" fill="#ff5d8f" ${SW}/><circle cy="-40" r="32" fill="#fff" ${SW}/><circle cx="50" cy="30" r="26" fill="${C.acc}" ${SW}/>`,
  `<circle cx="-30" cy="20" r="34" fill="#fff" opacity=".9" ${SW}/><circle cx="34" cy="-20" r="24" fill="#fff" opacity=".9" ${SW}/><circle cx="40" cy="44" r="16" fill="#fff" opacity=".9" ${SW}/>`,
  badge('pH','#fff')],
 math:[badge('π','#fff'),badge('Σ','#ffd166'),
  `<path d="M-70 70L-70 -70L70 70Z" fill="#ffd166" ${SW}/><path d="M-44 42L-44 -12L10 42Z" fill="#fff" ${SW}/>`,
  badge('√',null?'':'#9be7ff'),badge('÷','#ff8fab')],
 conversion:[
  `<circle r="72" fill="#4cc9f0" ${SW}/><ellipse rx="32" ry="72" fill="none" stroke="${INK}" stroke-width="6"/><path d="M-72 0H72M-62 -36H62M-62 36H62" stroke="${INK}" stroke-width="6" fill="none"/>`,
  `<circle r="72" fill="#fff" ${SW}/><path d="M-40 -18H34M14 -40L38 -18L14 4M40 22H-34M-14 0L-38 22L-14 44" fill="none" ${SW}/>`,
  `<rect x="-18" y="-90" width="36" height="120" rx="18" fill="#fff" ${SW}/><circle cy="52" r="34" fill="#ff4d6d" ${SW}/><rect x="-7" y="-40" width="14" height="90" fill="#ff4d6d"/>`,
  `<rect x="-92" y="-32" width="184" height="64" rx="10" fill="#ffd166" ${SW}/><path d="M-60 -32V-8M-30 -32V-14M0 -32V-8M30 -32V-14M60 -32V-8" stroke="${INK}" stroke-width="6"/>`,
  badge('=','#fff')]};}
const PAL={finance:['#34d399','#047857'],health:['#fb7185','#9f1239'],physics:['#6366f1','#0b1030'],chemistry:['#2dd4bf','#0f766e'],math:['#60a5fa','#1e3a8a'],conversion:['#fdba74','#c2410c']};
const SLOTS=[[190,335,1.0],[890,325,0.95],[540,290,0.8],[165,1265,0.95],[915,1255,1.0]];

function world(cat,pre,C){
  const pal=PAL[cat]||PAL.math,list=(PROPS(C)[cat]||PROPS(C).math);
  let s=`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 1920" width="1080" height="1920"><defs>
<linearGradient id="${pre}sk" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${pal[0]}"/><stop offset="1" stop-color="${pal[1]}"/></linearGradient>
<radialGradient id="${pre}hl"><stop offset="0" stop-color="#fff" stop-opacity=".35"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient></defs>
<rect width="1080" height="1920" fill="url(#${pre}sk)"/><circle cx="540" cy="860" r="760" fill="url(#${pre}hl)"/>`;
  if(cat=='physics'){for(let i=0;i<46;i++){s+=`<circle cx="${(i*149)%1080}" cy="${(i*263)%1700+40}" r="${2+i%4}" fill="#fff" opacity="${0.35+(i%5)*0.12}"/>`}}
  else{for(let i=0;i<3;i++){s+=`<g id="${pre}c${i}"><ellipse cx="0" cy="0" rx="120" ry="44" fill="#fff" opacity=".85"/><ellipse cx="-70" cy="14" rx="80" ry="34" fill="#fff" opacity=".85"/><ellipse cx="74" cy="16" rx="86" ry="32" fill="#fff" opacity=".85"/></g>`}}
  s+=`<path d="M0 1560Q540 1430 1080 1560V1920H0Z" fill="#000" opacity=".2"/>`;
  list.forEach((p,i)=>{s+=`<g id="${pre}p${i}" transform="translate(${SLOTS[i][0]} ${SLOTS[i][1]}) scale(0)">${p}</g>`});
  return s+'</svg>';
}

// ===== STORY SCENES: every calculator gets its own character, place, wall poster and thought-bubble item =====
const PERSONAS={
 boy:{skin:'#f6c8a0',hair:'#2d1b14',style:'short',shirt:null},
 girl:{skin:'#f0c09a',hair:'#2a1810',style:'long',shirt:'#ff8fab',clip:'#ffd166'},
 hijab:{skin:'#e8b88f',hair:'#2a1810',style:'hijab',shirt:'#34d399',scarf:'#7c3aed'},
 shop:{skin:'#d9a273',hair:'#1c1410',style:'cap',shirt:'#ffd166',cap:'#ef4444',mustache:true},
 office:{skin:'#f1c29a',hair:'#222',style:'short',shirt:'#e5e7eb',tie:'#ef4444',glasses:true},
 dupatta:{skin:'#e0aa7b',hair:'#1f140e',style:'bun',shirt:'#fb7185',dupatta:'#fde68a'},
 gym:{skin:'#c98d5f',hair:'#111',style:'short',shirt:'#ef4444',band:'#fff'},
 uncle:{skin:'#e2b48c',hair:'#9ca3af',style:'short',shirt:'#60a5fa',glasses:true,beard:true}};

function ICONS(C){const P=PROPS(C);const S=SW,S5=SW5;return {
 coin:P.finance[0],house:P.finance[1],bars:P.finance[2],percent:P.finance[3],heart:P.health[0],dumbbell:P.health[1],apple:P.health[2],drop:P.health[3],pulse:P.health[4],
 rocket:P.physics[0],atom:P.physics[1],planet:P.physics[2],bolt:P.physics[3],omega:P.physics[4],flask:P.chemistry[0],tube:P.chemistry[1],molecule:P.chemistry[2],bubbles:P.chemistry[3],ph:P.chemistry[4],
 pi:P.math[0],sigma:P.math[1],triangle:P.math[2],sqrt:P.math[3],div:P.math[4],globe:P.conversion[0],arrows:P.conversion[1],thermo:P.conversion[2],ruler:P.conversion[3],eq:P.conversion[4],
 tag:`<path d="M-70 -60H30L80 0L30 60H-70Q-90 60 -90 40V-40Q-90 -60 -70 -60Z" fill="#fff3c4" ${S}/><circle cx="-60" cy="0" r="12" fill="#fff" ${S}/>`,
 car:`<rect x="-85" y="-10" width="170" height="55" rx="24" fill="${C.acc}" ${S}/><rect x="-45" y="-58" width="95" height="52" rx="20" fill="#fff" ${S}/><circle cx="-48" cy="46" r="24" fill="${INK}"/><circle cx="48" cy="46" r="24" fill="${INK}"/>`,
 scale:`<rect x="-85" y="-45" width="170" height="90" rx="26" fill="#e5e7eb" ${S}/><rect x="-35" y="-28" width="70" height="30" rx="8" fill="#9be7ff" ${S5}/><path d="M-20 24H20" stroke="${INK}" stroke-width="6"/>`,
 cap:`<path d="M0 -50L95 -10L0 30L-95 -10Z" fill="#1f2a5a" ${S}/><path d="M-50 12V52Q0 78 50 52V12" fill="#1f2a5a" ${S}/><path d="M88 -8V50" stroke="#ffd166" stroke-width="8"/>`,
 bulb:`<circle cy="-20" r="55" fill="#ffe066" ${S}/><rect x="-26" y="30" width="52" height="38" rx="8" fill="#9ca3af" ${S}/>`,
 clock:`<circle r="70" fill="#fff" ${S}/><path d="M0 -44V0L32 20" stroke="${INK}" stroke-width="9" fill="none" stroke-linecap="round"/>`,
 wave:`<circle r="72" fill="#fff" ${S}/><path d="M-52 0Q-36 -40 -18 0T18 0T52 0" stroke="${C.acc2}" stroke-width="10" fill="none" stroke-linecap="round"/>`,
 cube:`<path d="M0 -70L70 -35V35L0 70L-70 35V-35Z" fill="#fbbf24" ${S}/><path d="M0 -70V0M0 0L70 -35M0 0L-70 -35" stroke="${INK}" stroke-width="6" fill="none"/>`,
 ball:`<circle r="62" fill="#ff5d8f" ${S}/><path d="M-62 0H62M0 -62V62" stroke="${INK}" stroke-width="5" opacity=".4"/>`,
 crate:`<rect x="-62" y="-62" width="124" height="124" fill="#ffd166" ${S}/><path d="M-62 -62L62 62M62 -62L-62 62" stroke="${INK}" stroke-width="6"/>`,
 tire:`<circle r="70" fill="${INK}"/><circle r="34" fill="#9ca3af" stroke="#fff" stroke-width="6"/>`,
 disk:`<rect x="-62" y="-70" width="124" height="140" rx="14" fill="#374151" ${S}/><rect x="-40" y="-70" width="80" height="50" fill="#e5e7eb" ${S5}/><circle cy="30" r="16" fill="#9ca3af"/>`,
 balloon:`<path d="M0 -75C50 -75 66 -20 40 20C25 40 10 48 0 52C-10 48 -25 40 -40 20C-66 -20 -50 -75 0 -75Z" fill="#ff5d8f" ${S}/><path d="M0 52L-8 72H8Z" fill="#ff5d8f" ${S5}/>`,
 field:`<path d="M-80 30L-30 -50L70 -40L85 40Z" fill="#4ade80" ${S}/><path d="M-30 -50L-10 40M70 -40L25 40" stroke="${INK}" stroke-width="5" opacity=".4"/>`,
 egg:`<path d="M0 -70C40 -70 60 -10 55 25C50 55 25 70 0 70C-25 70 -50 55 -55 25C-60 -10 -40 -70 0 -70Z" fill="#fff3b0" ${S}/>`}}

function decor(name,C){
  const T=(x,y,sz,t,f)=>`<text x="${x}" y="${y}" font-size="${sz}" font-weight="800" text-anchor="middle" fill="${f}">${t}</text>`;
  const bg=(f,r)=>`<rect width="260" height="300" rx="${r||22}" fill="${f}" ${SW}/>`;
  switch(name){
  case 'calendar':{let g=bg('#fff')+`<path d="M0 80V22Q0 0 22 0H238Q260 0 260 22V80Z" fill="#ff5d6c" ${SW}/>`+T(130,58,44,'DUE','#fff');
    for(let r=0;r<4;r++)for(let c=0;c<5;c++)g+=`<rect x="${20+c*44}" y="${100+r*48}" width="36" height="36" rx="6" fill="#eef2ff"/>`;
    return g+`<circle cx="${20+2*44+18}" cy="${100+2*48+18}" r="26" fill="none" stroke="#ff4d6d" stroke-width="7"/>`}
  case 'blackboard':return `<rect width="260" height="300" rx="14" fill="#1f5d4a" stroke="#8a5a2b" stroke-width="14"/>${T(130,110,64,'π r²','#fff')}${T(130,185,46,'x + 5 = 20','#e8f5e9')}${T(130,255,50,'√144 = 12','#fff3b0')}`;
  case 'atom':return bg('#1b2a6b')+`<g transform="translate(130 150)"><g fill="none" stroke="#fff" stroke-width="6"><ellipse rx="96" ry="34"/><ellipse rx="96" ry="34" transform="rotate(60)"/><ellipse rx="96" ry="34" transform="rotate(120)"/></g><circle r="18" fill="#ffd166" stroke="${INK}" stroke-width="5"/></g>`;
  case 'periodic':{const cols=['#ff6b6b','#ffd166','#4ade80','#60a5fa','#c084fc','#ff9f43'];let g=bg('#fff')+T(130,48,34,'PERIODIC','#151a3a');
    for(let r=0;r<4;r++)for(let c=0;c<5;c++)g+=`<rect x="${22+c*44}" y="${70+r*54}" width="38" height="46" rx="6" fill="${cols[(r*5+c*2)%6]}" stroke="${INK}" stroke-width="3"/>`;return g}
  case 'heart':return bg('#fff')+`<g transform="translate(130 120) scale(.9)"><path d="M0 62C-112 -12 -72 -92 0 -36C72 -92 112 -12 0 62Z" fill="#ff4d6d" ${SW}/></g><path d="M20 225H80L100 190L130 255L155 215H240" fill="none" stroke="#22c55e" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/>`;
  case 'map':return bg('#7dd3fc')+`<path d="M30 80Q70 40 120 70Q150 90 110 130Q70 150 50 120Z" fill="#4ade80" stroke="${INK}" stroke-width="4"/><path d="M140 160Q200 120 235 170Q230 235 175 255Q145 215 140 160Z" fill="#4ade80" stroke="${INK}" stroke-width="4"/><path d="M60 215Q95 200 105 240Q85 265 60 245Z" fill="#4ade80" stroke="${INK}" stroke-width="4"/><g transform="translate(180 105)"><path d="M0 40C-30 0 -30 -30 0 -30C30 -30 30 0 0 40Z" fill="#ff4d6d" stroke="${INK}" stroke-width="5"/><circle cy="-8" r="9" fill="#fff"/></g>`;
  case 'sale':return bg('#ef4444')+T(130,125,84,'SALE','#fff')+`<circle cx="130" cy="214" r="58" fill="#ffd166" ${SW}/>`+T(130,236,70,'%',INK);
  case 'bank':return bg('#1d4ed8')+`<path d="M30 110L130 50L230 110Z" fill="#fff" ${SW}/>`+[0,1,2,3].map(i=>`<rect x="${48+i*46}" y="120" width="26" height="80" fill="#fff" stroke="${INK}" stroke-width="4"/>`).join('')+`<rect x="30" y="205" width="200" height="22" fill="#fff" ${SW5}/>`+T(130,274,44,'BANK','#fff');
  case 'chart':return bg('#fff')+[0,1,2,3,4].map(i=>`<rect x="${26+i*44}" y="${230-i*38}" width="32" height="${i*38+20}" rx="6" fill="${[C.acc2,C.acc,'#ffd166','#ff5d8f','#4ade80'][i]}" stroke="${INK}" stroke-width="4"/>`).join('')+`<path d="M24 110L100 78L150 96L230 36" fill="none" stroke="#22c55e" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/>`;
  case 'road':return bg('#e5e7eb')+`<circle cx="130" cy="130" r="86" fill="#fff" stroke="#ef4444" stroke-width="18"/>`+T(130,158,84,'80',INK)+T(130,272,34,'km/h',INK);
  case 'weights':return bg('#fff')+`<g transform="translate(130 130)"><rect x="-90" y="-12" width="180" height="24" fill="#cbd5e1" ${SW}/><rect x="-116" y="-52" width="40" height="104" rx="12" fill="#374151" ${SW}/><rect x="76" y="-52" width="40" height="104" rx="12" fill="#374151" ${SW}/></g>`+T(130,270,56,'FIT','#ef4444');
  case 'tape':return bg('#ffd166')+Array.from({length:12},(_,i)=>`<path d="M${20+i*20} 150V${i%2?190:210}" stroke="${INK}" stroke-width="5"/>`).join('')+`<path d="M12 150H248" stroke="${INK}" stroke-width="7"/>`+T(130,100,56,'cm',INK)+T(130,262,40,'0  10  20',INK);
  case 'thermo':return bg('#fff')+`<rect x="106" y="40" width="48" height="170" rx="24" fill="#fff" ${SW}/><circle cx="130" cy="232" r="38" fill="#ff4d6d" ${SW}/><rect x="120" y="100" width="20" height="110" fill="#ff4d6d"/>`+T(52,110,40,'40',INK)+T(52,190,40,'20',INK)+T(208,110,40,'°C',INK);
  case 'degree':return `<rect width="260" height="300" rx="14" fill="#fff3d6" stroke="#b45309" stroke-width="10"/>`+T(130,70,34,'DEGREE','#92400e')+`<g transform="translate(130 160) scale(.9)">${ICONS(C).cap}</g><circle cx="130" cy="250" r="26" fill="#ef4444" ${SW5}/>`;
  case 'pie':return bg('#fff')+`<circle cx="130" cy="150" r="96" fill="#e8ebff" ${SW}/><path d="M130 150L130 54A96 96 0 0 1 226 150Z" fill="${C.acc2}" ${SW}/><path d="M130 150L226 150A96 96 0 0 1 160 241Z" fill="#ffd166" ${SW}/>`;
  case 'bolt':return bg('#111827')+`<path d="M150 30L70 160H125L105 270L195 125H140Z" fill="#ffd166" ${SW}/>`;
  case 'wave':return bg('#fff')+`<path d="M14 150Q45 60 76 150T138 150T200 150T246 150" fill="none" stroke="${C.acc2}" stroke-width="12" stroke-linecap="round"/><path d="M14 150H246" stroke="${INK}" stroke-width="4" opacity=".3"/>`+T(130,260,44,'f = 1/T',INK);
  case 'planet':return bg('#1b2a6b')+`<circle cx="130" cy="150" r="64" fill="#ff9f43" ${SW}/><ellipse cx="130" cy="150" rx="110" ry="26" transform="rotate(-18 130 150)" fill="none" ${SW}/>`+[[40,40],[220,50],[50,260],[216,250]].map(p=>`<circle cx="${p[0]}" cy="${p[1]}" r="5" fill="#fff"/>`).join('');
  case 'bill':return bg('#fff')+T(130,52,36,'BILL','#ef4444')+[0,1,2,3].map(i=>`<path d="M30 ${90+i*36}H230" stroke="${INK}" stroke-width="5" opacity=".5"/>`).join('')+`<circle cx="190" cy="236" r="40" fill="#ef4444" ${SW5}/>`+T(190,252,40,'Rs','#fff');
  case 'clock':return `<rect width="260" height="300" rx="22" fill="none"/><circle cx="130" cy="150" r="118" fill="#fff" ${SW}/><path d="M130 150V70M130 150L190 180" stroke="${INK}" stroke-width="12" stroke-linecap="round"/>`+[0,1,2,3].map(i=>`<circle cx="${130+96*Math.sin(i*1.5708)}" cy="${150-96*Math.cos(i*1.5708)}" r="7" fill="${INK}"/>`).join('');
  default:return decor('calendar',C)}}

function counter(top,body,items,sign){
  return `<ellipse cx="540" cy="1432" rx="480" ry="38" fill="#000" opacity=".25"/>
<rect x="130" y="1219" width="820" height="200" rx="14" fill="${body}" ${SW}/>
<rect x="160" y="1245" width="360" height="150" rx="8" fill="${top}" ${SW5}/><rect x="560" y="1245" width="360" height="150" rx="8" fill="${top}" ${SW5}/>
<rect x="320" y="1262" width="40" height="12" rx="6" fill="${INK}"/><rect x="720" y="1262" width="40" height="12" rx="6" fill="${INK}"/>
<rect x="110" y="1185" width="860" height="42" rx="12" fill="${top}" ${SW}/><rect x="126" y="1191" width="828" height="9" rx="4" fill="#fff" opacity=".4"/>${items}${sign||''}`}

function furn(sit,I,C){
  const couch=C.acc2,dk=mix(couch,0.28,'k'),lt=mix(couch,0.2,'w'),wood='#c58b4e',woodD='#9a6a35';
  const chair=`<rect x="395" y="905" width="290" height="300" rx="64" fill="${dk}" ${SW}/>`;
  if(sit=='couch'||sit=='travel'){
    let b=`<rect x="200" y="880" width="680" height="330" rx="90" fill="${couch}" ${SW}/>
<rect x="130" y="1010" width="170" height="300" rx="60" fill="${dk}" ${SW}/><rect x="780" y="1010" width="170" height="300" rx="60" fill="${dk}" ${SW}/>
<rect x="230" y="1190" width="620" height="125" rx="42" fill="${lt}" ${SW}/><rect x="250" y="1196" width="580" height="14" rx="7" fill="#fff" opacity=".25"/>
<rect x="165" y="1306" width="28" height="42" fill="${INK}"/><rect x="887" y="1306" width="28" height="42" fill="${INK}"/>`;
    if(sit=='travel')b+=`<g transform="translate(1000 1318)"><rect x="-62" y="-118" width="124" height="176" rx="18" fill="#ff9f43" ${SW}/><path d="M-26 -118V-146H26V-118" fill="none" ${SW}/><path d="M-62 -60H62M-62 -14H62" stroke="${INK}" stroke-width="6"/><circle cx="-36" cy="64" r="11" fill="${INK}"/><circle cx="36" cy="64" r="11" fill="${INK}"/></g>`;
    return {back:b,front:'',legs:true}}
  if(sit=='bench')return {back:`<rect x="290" y="1208" width="500" height="54" rx="24" fill="${couch}" ${SW}/><rect x="310" y="1214" width="460" height="12" rx="6" fill="#fff" opacity=".25"/><rect x="330" y="1262" width="30" height="118" fill="${INK}"/><rect x="720" y="1262" width="30" height="118" fill="${INK}"/>
<g transform="translate(860 1368)"><rect x="-80" y="-14" width="160" height="22" rx="8" fill="#cbd5e1" ${SW}/><rect x="-104" y="-44" width="36" height="82" rx="10" fill="#374151" ${SW}/><rect x="68" y="-44" width="36" height="82" rx="10" fill="#374151" ${SW}/></g>
<g transform="translate(190 1372)"><rect x="-90" y="-26" width="180" height="36" rx="12" fill="#e5e7eb" ${SW}/><rect x="-44" y="-18" width="88" height="16" rx="5" fill="#9be7ff"/></g>`,front:'',legs:true};
  if(sit=='car'){
    return {back:chair+`<rect x="470" y="820" width="140" height="120" rx="44" fill="${dk}" ${SW}/>`,legs:false,
     front:`<path d="M0 1262Q540 1180 1080 1262V1920H0Z" fill="#1f2937" ${SW}/><path d="M60 1272Q540 1200 1020 1272" fill="none" stroke="#4b5563" stroke-width="10"/>
<g transform="translate(540 1332)"><ellipse rx="210" ry="74" fill="none" stroke="${INK}" stroke-width="40"/><ellipse rx="210" ry="74" fill="none" stroke="#4b5563" stroke-width="26"/><circle r="42" fill="#4b5563" ${SW5}/><path d="M-42 0H-190M42 0H190M0 42V70" stroke="#4b5563" stroke-width="18"/></g>`}}
  if(sit=='shop')return {back:chair+`<g>`+[880,1050].map(y=>`<rect x="690" y="${y}" width="330" height="16" fill="${woodD}" ${SW5}/>`).join('')+[[710,'#ff5d8f'],[780,'#4ade80'],[850,'#60a5fa'],[920,'#ffd166']].map(b=>`<rect x="${b[0]}" y="800" width="58" height="80" rx="8" fill="${b[1]}" ${SW5}/><rect x="${b[0]+4}" y="970" width="58" height="80" rx="8" fill="${b[1]}" ${SW5}/>`).join('')+`</g>`,legs:false,
    front:counter(woodD,wood,`<g transform="translate(830 1128)"><rect x="-80" y="-24" width="160" height="50" rx="8" fill="#9ca3af" ${SW5}/><rect x="-60" y="-100" width="120" height="76" rx="10" fill="#1b2340" ${SW5}/><rect x="-50" y="-90" width="100" height="56" rx="6" fill="#9be7ff"/></g><g transform="translate(205 1170)"><rect x="-70" y="-26" width="140" height="26" fill="#fff" ${SW5}/><rect x="-62" y="-52" width="124" height="26" fill="#fff3c4" ${SW5}/></g><g transform="translate(330 1138) scale(.55)">${I.tag}</g>`,`<g transform="translate(540 1320) scale(.9)"><rect x="-130" y="-46" width="260" height="92" rx="18" fill="#ef4444" ${SW}/><text y="22" font-size="64" font-weight="800" text-anchor="middle" fill="#fff">SALE</text></g>`)};
  if(sit=='bank')return {back:chair,legs:false,
    front:counter('#cbd5e1','#1e3a8a',`<g transform="translate(220 1183) rotate(-4)"><rect x="-76" y="-18" width="152" height="18" fill="#fff" ${SW5}/><rect x="-70" y="-34" width="140" height="18" fill="#fff" ${SW5}/><rect x="-26" y="-30" width="52" height="12" fill="#ef4444"/></g><g transform="translate(360 1138) scale(.55)">${I.coin}</g><g transform="translate(780 1176)"><rect x="-70" y="-14" width="140" height="14" rx="6" fill="#ffd166" ${SW5}/><text y="-20" font-size="30" font-weight="800" text-anchor="middle" fill="${INK}">TELLER</text></g>`,
    `<rect x="100" y="830" width="880" height="360" fill="#bfe9ff" opacity=".12"/><path d="M100 1190V830H980V1190" fill="none" stroke="${INK}" stroke-width="10"/><path d="M180 1190L330 830M240 1190L360 830" stroke="#fff" stroke-width="14" opacity=".18"/>`)};
  const lab=sit=='lab';const top=lab?'#e5e9f2':wood,body=lab?'#cfd6e6':woodD;
  const items=lab?`<g transform="translate(225 1138) scale(.62)">${I[IC_A]}</g><g transform="translate(335 1138) scale(.62)">${I[IC_B]}</g><g transform="translate(800 1140) scale(.6)">${I.flask}</g>`
   :`<g transform="translate(185 1183) rotate(-4)"><rect x="-76" y="-18" width="152" height="18" fill="#fff" ${SW5}/><rect x="-70" y="-34" width="140" height="18" fill="#fff3c4" ${SW5}/><rect x="-64" y="-50" width="128" height="18" fill="#fff" ${SW5}/></g><g transform="translate(318 1138) scale(.6)">${I[IC_B]}</g>
<rect x="745" y="1168" width="200" height="16" rx="8" fill="#9ca3af" ${SW5}/><rect x="765" y="1048" width="160" height="124" rx="10" fill="#1b2340" ${SW5}/><rect x="775" y="1058" width="140" height="104" rx="6" fill="#9be7ff"/><rect x="792" y="1118" width="22" height="34" fill="${C.acc2}"/><rect x="824" y="1096" width="22" height="56" fill="${C.acc}"/><rect x="856" y="1074" width="22" height="78" fill="#4ade80"/>`;
  return {back:chair,front:counter(top,body,items),legs:false}}
let IC_A='flask',IC_B='house';

function room(mood,pre,C,st){
  st=st||{};const per=PERSONAS[st.persona]||PERSONAS.boy,sit=st.setting||'couch',I=ICONS(C),th=st.thought||'coin';
  IC_A=th;IC_B=th;const F=furn(sit,I,C),stress=mood=='stress',car=sit=='car';
  const skin=per.skin,hair=per.hair,pants='#2b3a67',shirt=per.shirt||C.acc,dkSkin=mix(skin,0.22,'k'),ltSkin=mix(skin,0.3,'w');
  let s=`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 1920" width="1080" height="1920"><defs>
<linearGradient id="${pre}wl" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${C.bg2}"/><stop offset="1" stop-color="${C.bg1}"/></linearGradient>
<linearGradient id="${pre}fl" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#000" stop-opacity=".18"/><stop offset="1" stop-color="#000" stop-opacity=".55"/></linearGradient>
<linearGradient id="${pre}bm" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff6c8" stop-opacity=".30"/><stop offset="1" stop-color="#fff6c8" stop-opacity="0"/></linearGradient>
<linearGradient id="${pre}sk" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7dd3fc"/><stop offset="1" stop-color="#fef3c7"/></linearGradient>
<radialGradient id="${pre}lg"><stop offset="0" stop-color="#fff3b0" stop-opacity=".5"/><stop offset="1" stop-color="#fff3b0" stop-opacity="0"/></radialGradient>
<radialGradient id="${pre}hd" cx=".38" cy=".3" r=".8"><stop offset="0" stop-color="${ltSkin}"/><stop offset="1" stop-color="${dkSkin}"/></radialGradient>
<linearGradient id="${pre}tg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".32"/><stop offset="1" stop-color="#000" stop-opacity=".22"/></linearGradient></defs>
<g id="${pre}zg"><rect width="1080" height="1920" fill="url(#${pre}wl)"/>`;
  if(car){s+=`<rect y="560" width="1080" height="700" fill="url(#${pre}sk)"/><path d="M0 980L1080 980V1260H0Z" fill="#6b7280"/><path d="M380 980L700 980L1080 1260H0Z" fill="#4b5563"/><path d="M530 990H550L590 1250H500Z" fill="#fff" opacity=".8"/><circle cx="220" cy="930" r="60" fill="#4ade80" ${SW5}/><circle cx="880" cy="920" r="74" fill="#4ade80" ${SW5}/>
<path d="M0 560L180 560L40 1260H0Z" fill="#1f2937"/><path d="M1080 560L900 560L1040 1260H1080Z" fill="#1f2937"/><rect x="480" y="600" width="120" height="40" rx="14" fill="#1f2937" ${SW5}/><rect y="500" width="1080" height="70" fill="#1f2937"/>`}
  else s+=`<rect y="1290" width="1080" height="630" fill="url(#${pre}fl)"/><rect y="1284" width="1080" height="12" fill="#000" opacity=".25"/><path d="M80 770H340L640 1300H190Z" fill="url(#${pre}bm)"/><circle cx="960" cy="800" r="330" fill="url(#${pre}lg)"/>
<g transform="translate(80 470)">${decor(st.decor||'calendar',C)}</g><rect x="985" y="800" width="12" height="500" fill="${INK}"/><path d="M935 705H1045L1022 802H958Z" fill="#ffd166" ${SW}/>`;
  s+=`<ellipse cx="540" cy="1405" rx="430" ry="46" fill="#000" opacity=".25"/>${F.back}`;
  if(F.legs)s+=`<rect x="400" y="1165" width="280" height="72" rx="36" fill="${pants}" ${SW}/><rect x="408" y="1215" width="70" height="158" rx="32" fill="${pants}" ${SW}/><rect x="602" y="1215" width="70" height="158" rx="32" fill="${pants}" ${SW}/><ellipse cx="443" cy="1388" rx="62" ry="26" fill="#fff" ${SW}/><ellipse cx="637" cy="1388" rx="62" ry="26" fill="#fff" ${SW}/>`;
  s+=`<rect x="498" y="900" width="84" height="60" fill="${skin}" ${SW5}/><ellipse cx="540" cy="935" rx="40" ry="16" fill="${dkSkin}" opacity=".55"/>
<rect x="385" y="915" width="310" height="285" rx="70" fill="${shirt}" ${SW}/><rect x="385" y="915" width="310" height="285" rx="70" fill="url(#${pre}tg)"/>`;
  if(per.tie)s+=`<path d="M522 925H558L564 962L540 1030L516 962Z" fill="${per.tie}" ${SW5}/>`;
  if(per.dupatta)s+=`<path d="M430 925L690 1130L690 1190L430 985Z" fill="${per.dupatta}" ${SW5}/>`;
  s+=`<path d="M415 975Q335 1085 470 1118" fill="none" stroke="${INK}" stroke-width="74" stroke-linecap="round"/><path d="M415 975Q335 1085 470 1118" fill="none" stroke="${shirt}" stroke-width="58" stroke-linecap="round"/>
<path d="M665 975Q745 1085 610 1118" fill="none" stroke="${INK}" stroke-width="74" stroke-linecap="round"/><path d="M665 975Q745 1085 610 1118" fill="none" stroke="${shirt}" stroke-width="58" stroke-linecap="round"/>
<rect x="480" y="1035" width="120" height="190" rx="24" fill="${INK}"/><rect x="490" y="1048" width="100" height="164" rx="14" fill="#e8ecff"/>`;
  s+= stress? `<text x="540" y="1170" font-size="120" font-weight="800" text-anchor="middle" fill="#ff4d6d">?</text>`
        : `<path d="M508 1132L532 1160L576 1098" fill="none" stroke="#22c55e" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/>`;
  s+=`<circle cx="478" cy="1122" r="34" fill="${skin}" ${SW5}/><circle cx="602" cy="1122" r="34" fill="${skin}" ${SW5}/>${F.front}<g id="${pre}hg">`;
  if(per.style=='long')s+=`<path d="M412 770Q372 900 392 1010L452 1010Q450 900 470 810Z" fill="${hair}" ${SW}/><path d="M668 770Q708 900 688 1010L628 1010Q630 900 610 810Z" fill="${hair}" ${SW}/>`;
  if(per.style=='hijab')s+=`<ellipse cx="540" cy="810" rx="162" ry="172" fill="${per.scarf}" ${SW}/>`;
  s+=`<circle cx="410" cy="812" r="26" fill="${skin}" ${SW5}/><circle cx="670" cy="812" r="26" fill="${skin}" ${SW5}/><circle cx="540" cy="800" r="130" fill="url(#${pre}hd)" ${SW}/>`;
  if(per.style=='hijab')s+=`<path fill-rule="evenodd" d="M540 628C470 628 380 700 380 810C380 920 470 985 540 985C610 985 700 920 700 810C700 700 610 628 540 628ZM540 672C610 672 666 730 666 800C666 866 618 914 540 914C462 914 414 866 414 800C414 730 470 672 540 672Z" fill="${per.scarf}" ${SW}/><path d="M392 880Q384 990 470 1008L610 1008Q696 990 688 880Q540 960 392 880Z" fill="${per.scarf}" ${SW}/>`;
  else if(per.style=='cap')s+=`<path d="M410 770Q420 650 540 646Q660 650 670 770Q540 730 410 770Z" fill="${per.cap}" ${SW}/><path d="M396 768Q540 722 706 780Q620 752 420 786Z" fill="${per.cap}" ${SW}/>`;
  else{s+=`<path d="M408 800C398 690 470 660 540 662C610 660 682 690 672 800C650 735 600 712 540 712C480 712 430 735 408 800Z" fill="${hair}" ${SW}/><path d="M455 712Q500 684 560 690" fill="none" stroke="#fff" stroke-width="9" stroke-linecap="round" opacity=".35"/>`;
    if(per.style=='bun')s+=`<circle cx="540" cy="640" r="44" fill="${hair}" ${SW}/>`;
    if(per.clip)s+=`<rect x="600" y="690" width="46" height="16" rx="8" fill="${per.clip}" ${SW5}/>`;
    if(per.band)s+=`<path d="M410 758Q540 722 670 758L670 786Q540 750 410 786Z" fill="${per.band}" ${SW5}/>`}
  if(per.beard)s+=`<path d="M430 850Q440 962 540 975Q640 962 650 850Q600 918 540 918Q480 918 430 850Z" fill="#cbd5e1" ${SW5}/>`;
  if(!stress)s+=`<ellipse cx="450" cy="862" rx="24" ry="15" fill="#ff8fab" opacity=".65"/><ellipse cx="630" cy="862" rx="24" ry="15" fill="#ff8fab" opacity=".65"/>`;
  [488,592].forEach((cx,i)=>{const id=i?'eR':'eL';
    s+=`<g id="${pre}${id}"><ellipse cx="${cx}" cy="805" rx="32" ry="36" fill="#fff" ${SW5}/><circle cx="${cx}" cy="811" r="19" fill="#5b3a1e"/><circle cx="${cx}" cy="811" r="19" fill="none" stroke="#3b2412" stroke-width="2"/><circle cx="${cx}" cy="811" r="9" fill="#0a0a0a"/><circle cx="${cx-6}" cy="804" r="5" fill="#fff"/></g>`});
  s+= stress? `<path d="M448 762L512 742M632 762L568 742" ${SW} fill="none"/><path d="M500 887Q540 852 580 887" fill="none" ${SW}/>`
        : `<path d="M448 752Q480 728 514 748M632 752Q600 728 566 748" ${SW} fill="none"/><path d="M495 862Q540 938 585 862Z" fill="#7a1f2b" ${SW}/><path d="M505 866Q540 884 575 866L572 878Q540 896 508 878Z" fill="#fff"/>`;
  s+=`<path d="M535 832Q540 846 549 834" fill="none" ${SW5}/>`;
  if(per.mustache)s+=`<path d="M500 856Q540 836 580 856Q562 874 540 866Q518 874 500 856Z" fill="${hair}" ${SW5}/>`;
  if(per.glasses)s+=`<circle cx="488" cy="805" r="46" fill="#fff" fill-opacity=".14" ${SW5}/><circle cx="592" cy="805" r="46" fill="#fff" fill-opacity=".14" ${SW5}/><path d="M534 800Q540 792 546 800M442 800L414 790M638 800L666 790" fill="none" ${SW5}/>`;
  if(stress)s+=`<g id="${pre}sw"><path d="M676 715Q706 757 676 779Q646 757 676 715Z" fill="#8fe3ff" ${SW5}/></g>`;
  s+=`</g>`;
  s+=`<g id="${pre}tb" transform="translate(800 600) scale(0)"><g fill="#fff" ${SW}><circle cx="-70" cy="10" r="72"/><circle cx="0" cy="-34" r="86"/><circle cx="82" cy="0" r="72"/><circle cx="18" cy="44" r="76"/><circle cx="-40" cy="44" r="62"/></g>
<g fill="#fff"><circle cx="-70" cy="10" r="68"/><circle cx="0" cy="-34" r="82"/><circle cx="82" cy="0" r="68"/><circle cx="18" cy="44" r="72"/><circle cx="-40" cy="44" r="58"/></g>
<circle cx="-118" cy="130" r="22" fill="#fff" ${SW5}/><circle cx="-160" cy="176" r="13" fill="#fff" ${SW5}/><g transform="translate(-6 6) scale(.85)">${I[th]||I.coin}</g>`+(stress? `<text x="86" y="-22" font-size="110" font-weight="800" text-anchor="middle" fill="#ff4d6d" stroke="#fff" stroke-width="10" paint-order="stroke">?</text>`
    : `<circle cx="84" cy="-30" r="44" fill="#4ade80" ${SW5}/><path d="M64 -30L80 -14L106 -48" fill="none" stroke="#fff" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>`)+`</g>`;
  for(let i=0;i<3;i++){
    s+= stress? `<text id="${pre}f${i}" font-size="96" font-weight="800" text-anchor="middle" fill="#fff" stroke="${INK}" stroke-width="6" paint-order="stroke">?</text>`
          : `<path id="${pre}f${i}" d="M0 -30L9 -9L32 -9L14 5L20 28L0 15L-20 28L-14 5L-32 -9L-9 -9Z" fill="#ffd166" ${SW5}/>`;}
  for(let i=0;i<14;i++)s+=`<circle id="${pre}d${i}" cx="${200+(i*83)%380}" cy="${800+(i*127)%480}" r="${3+i%3*1.5}" fill="#fff" opacity=".5"/>`;
  return s+'</g></svg>';
}

// ===== PURPOSE GRAPHICS: pure functions (s = seconds since the graphic started) -> SVG markup, viewBox 880x660 =====
const GREEN='#4ade80',YEL='#ffd166',PINK='#ff5d8f',ORG='#ff9f43',BLUE='#60a5fa',GRAY='#e8ebff';
const seg=(s,a,b)=>clamp((s-a)/(b-a));
const eo=x=>1-Math.pow(1-x,3);
const bk=x=>{const c1=1.70158,c3=c1+1;return 1+c3*Math.pow(x-1,3)+c1*Math.pow(x-1,2)};
const esc=t=>String(t).replace(/&/g,'&amp;').replace(/</g,'&lt;');
const nn=t=>{const m=String(t).match(/-?\d[\d,]*\.?\d*/);return m?parseFloat(m[0].replace(/,/g,'')):NaN};
const allNums=t=>(String(t).match(/-?\d[\d,]*\.?\d*/g)||[]).map(x=>parseFloat(x.replace(/,/g,'')));
const fmt=(v,d)=>v.toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});
const decs=t=>{const m=String(t).match(/\.(\d+)/);return m?m[1].length:0};
function cntText(txt,p){const m=String(txt).match(/^([^\d\-]*)(-?[\d,]*\.?\d+)(.*)$/);if(!m||/^\//.test(m[3]))return String(txt);return m[1]+fmt(parseFloat(m[2].replace(/,/g,''))*p,decs(m[2]))+m[3]}
const SK=(w=6)=>`stroke="${INK}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round"`;
const tx=(x,y,sz,t,f=INK,a='middle',w=800,o='')=>`<text x="${x}" y="${y}" font-size="${sz}" font-weight="${w}" text-anchor="${a}" fill="${f}" ${o}>${esc(t)}</text>`;
const rc=(x,y,w,h,f,r=0,sw=6,o='')=>`<rect x="${x}" y="${y}" width="${Math.max(0,w)}" height="${Math.max(0,h)}" rx="${r}" fill="${f}" ${sw?SK(sw):''} ${o}/>`;
const ci=(x,y,r,f,sw=6,o='')=>`<circle cx="${x}" cy="${y}" r="${Math.max(0,r)}" fill="${f}" ${sw?SK(sw):''} ${o}/>`;
const ln=(x1,y1,x2,y2,w=6,c=INK,o='')=>`<path d="M${x1} ${y1}L${x2} ${y2}" stroke="${c}" stroke-width="${w}" stroke-linecap="round" fill="none" ${o}/>`;
const pg=(x,y,sc,inner)=>`<g transform="translate(${x} ${y}) scale(${Math.max(0.0001,sc)})">${inner}</g>`;
const trim=(t,n)=>{t=String(t);return t.length>n?t.slice(0,n-1)+'…':t};
function chip(x,y,w,label,val,f){return `<g transform="translate(${x} ${y})">${rc(-w/2,-38,w,76,f,22,5)}${tx(0,-9,22,trim(label,22),INK,'middle',600,'opacity=".7"')}${tx(0,24,String(val).length>16?20:(String(val).length>11?24:30),trim(val,22))}</g>`}
function chips(s,V,y,t0){const n=V.labels.length,sp=Math.min(280,840/n);let o='';
  V.labels.forEach((l,i)=>{const p=bk(seg(s,t0+i*0.25,t0+i*0.25+0.5));if(p<=0.01)return;
    o+=pg(440+(i-(n-1)/2)*sp,y,p,chip(0,0,sp-16,l,V.texts[i],i%2?'#fff3c4':'#d9f7ff'))});return o}
function rchip(s,t,V,y){const p=bk(seg(s,t,t+0.6));if(p<=0.01)return '';
  return pg(440,y,p,rc(-290,-44,580,88,GREEN,28,6)+tx(0,-8,22,trim(V.resLabel,40),INK,'middle',700,'opacity=".7"')+tx(0,30,38,cntText(V.resText,eo(seg(s,t,t+1.1)))))}
function arrowR(x,y,len,col,w=14){return `<path d="M${x} ${y}H${x+len}M${x+len-34} ${y-34}L${x+len} ${y}L${x+len-34} ${y+34}" stroke="${col}" stroke-width="${w}" fill="none" stroke-linecap="round" stroke-linejoin="round"/>`}
function ringSeg(cx,cy,r0,r1,a0,a1){const p=(r,a)=>`${cx+r*Math.cos(a)} ${cy+r*Math.sin(a)}`;const l=(a1-a0)>Math.PI?1:0;
  return `M${p(r1,a0)}A${r1} ${r1} 0 ${l} 1 ${p(r1,a1)}L${p(r0,a1)}A${r0} ${r0} 0 ${l} 0 ${p(r0,a0)}Z`}

function vPie(s,V){const pct=V.vals[0],base=V.vals[1],cx=270,cy=270,r=180,k=eo(seg(s,0.5,2.2)),ang=k*pct/100*6.2832,a0=-1.5708,a1=a0+ang;
  let o=ci(cx,cy,r,GRAY,6);
  if(ang>0.001){o+=`<path d="M${cx} ${cy}L${cx+r*Math.cos(a0)} ${cy+r*Math.sin(a0)}A${r} ${r} 0 ${ang>3.1416?1:0} 1 ${cx+r*Math.cos(a1)} ${cy+r*Math.sin(a1)}Z" fill="${V.C.acc2}" ${SK(6)}/>`}
  o+=tx(cx,cy+r+62,64,fmt(pct*k,0)+'%')+pg(650,190,bk(seg(s,0.2,0.8)),tx(0,0,120,fmt(base,decs(base))))+tx(650,250,32,trim(V.labels[1]||'',22),INK,'middle',600,'opacity=".7"');
  o+=rchip(s,2.4,V,596).replace('translate(440','translate(560');
  return o}
function vTag(s,V){const orig=V.vals[0],fin=V.res,pct=V.vals[1],up=fin>orig;
  let o=`<g transform="translate(440 300) rotate(${-4+4*Math.sin(s*2)})"><path d="M-250 -90H110L260 0L110 90H-250Q-280 90 -280 60V-60Q-280 -90 -250 -90Z" fill="#fff3c4" ${SK(8)}/>${ci(-215,0,20,'#fff',6)}`;
  o+=tx(-30,28,96,fmt(orig,decs(V.texts[0])),INK,'middle',800);
  o+=ln(-190,0,-190+380*eo(seg(s,1.7,2.3)),0,12,PINK)+`</g>`;
  o+=pg(700,150,bk(seg(s,1.0,1.7)),ci(0,0,78,up?PINK:GREEN,7)+tx(0,18,52,(up?'+':'−')+fmt(pct,decs(pct))+'%',INK));
  const q=eo(seg(s,2.3,3.6));
  o+=pg(440,540,bk(seg(s,2.3,2.9)),rc(-300,-70,600,140,GREEN,36,7)+tx(0,40,100,fmt(orig+(fin-orig)*q,decs(V.resText))));
  o+=tx(440,420,34,V.resLabel,INK,'middle',700,`opacity="${seg(s,2.2,2.6)}"`);return o}
function vGauge(s,V,kind){const cfg={bmi:[10,40,[[10,18.5,BLUE],[18.5,25,GREEN],[25,30,ORG],[30,40,'#ff4d6d']]],
  ph:[0,14,[[0,3,'#ef4444'],[3,6,ORG],[6,8,GREEN],[8,11,'#38bdf8'],[11,14,'#a78bfa']]],
  bf:[5,40,[[5,14,BLUE],[14,25,GREEN],[25,32,ORG],[32,40,'#ff4d6d']]]}[kind]||[0,100,[[0,100,GREEN]]];
  const [mn,mx,zs]=cfg,cx=440,cy=440;let o='';
  zs.forEach(z=>{const a0=Math.PI+(z[0]-mn)/(mx-mn)*Math.PI,a1=Math.PI+(z[1]-mn)/(mx-mn)*Math.PI;o+=`<path d="${ringSeg(cx,cy,190,300,a0,a1)}" fill="${z[2]}" ${SK(6)}/>`});
  const frac=clamp((V.res-mn)/(mx-mn)),k=bk(seg(s,0.6,2.6));
  const ang=Math.PI+frac*Math.PI*clamp(k,0,1.12);
  o+=`<g transform="translate(${cx} ${cy}) rotate(${ang*180/Math.PI})"><path d="M-14 0L0 -150L14 0Z" transform="rotate(90)" fill="${INK}"/><path d="M0 -12H260V12H0Z" fill="${INK}"/></g>`+ci(cx,cy,34,'#fff',8);
  o+=pg(cx,590,bk(seg(s,2.4,3.0)),tx(0,0,110,cntText(V.resText,eo(seg(s,2.4,3.4)))));
  o+=tx(cx,630,30,V.resLabel,INK,'middle',700,'opacity=".6"');return o}
function vBalance(s,V){const P=V.vals[0],rate=V.vals[1],mo=/year/i.test(V.texts[2]||'')?V.vals[2]*12:V.vals[2],i=rate/1200,E=V.res;let o='';
  o+=ln(50,520,830,520,8);
  for(let j=0;j<12;j++){const k=Math.round(j*mo/12),f=Math.pow(1+i,k),bal=Math.max(0,P*f-E*(f-1)/i),h=bal/P*340,t0=0.5+j*0.2,e=eo(seg(s,t0,t0+0.4));
    o+=rc(60+j*64,520-h*e,48,h*e,j<4?V.C.acc2:(j<8?V.C.acc:GREEN),10,5)}
  o+=pg(110,90,bk(seg(s,0.2,0.8)),`<path d="M-60 0L0 -60L60 0Z" fill="#ff5d8f" ${SK(7)}/>${rc(-44,0,88,70,'#fff',6,7)}`);
  o+=pg(700,110,bk(seg(s,3.0,3.6)),ci(0,0,62,YEL,7)+tx(0,14,44,'EMI'))+rchip(s,3.2,V,590).replace('translate(440','translate(470');return o}
function vGrowth(s,V){const pI=V.texts.findIndex(t=>/%/.test(t)),P=V.vals[0],r=(pI>=0?V.vals[pI]:5)/100,monthly=/month/i.test(V.texts.join(' '));
  let T=V.vals.find((v,i)=>/year/i.test(V.texts[i]||'')&&!/%/.test(V.texts[i]||''));const f=y=>monthly?P*Math.pow(1+r/12,12*y):P*Math.pow(1+r,y);
  if(!T){T=Math.max(1,Math.round(Math.log(V.res/P)/Math.log(monthly?1+r/12:1+r)/(monthly?12:1)))}
  const n=Math.min(8,Math.max(2,Math.round(T))),maxV=f(T);let o=ln(50,540,830,540,8);
  for(let j=0;j<=n;j++){const y=j*T/n,val=f(y),e=eo(seg(s,0.4+j*0.28,0.4+j*0.28+0.5)),ph=(P/maxV)*380,th=(val/maxV)*380,w=62,x=70+j*(740/(n+1));
    o+=rc(x,540-ph*e,w,ph*e,'#c7d2fe',8,5)+rc(x,540-th*e,w,(th-ph)*e,GREEN,8,5);
    if(e>0.9)o+=tx(x+w/2,540-th*e-14,26,j==0?'0':fmt(y,0)+'y',INK,'middle',700,'opacity=".7"')}
  o+=pg(110,90,bk(seg(s,3.2,3.8)),ci(0,0,60,YEL,7)+tx(0,16,48,'$'))+rchip(s,3.3,V,610).replace('translate(440','translate(420');return o}
function vConvert(s,V){const n=V.name.toLowerCase();let left=V.texts[0];if(/^[\d.,\s]+$/.test(left)&&V.texts[1]&&/from/i.test(V.labels[1]||''))left+=' '+V.texts[1];
  const lp=bk(seg(s,0.3,0.9)),rp=bk(seg(s,2.2,2.8));let o='';
  o+=pg(190,360,lp,rc(-160,-110,320,220,'#d9f7ff',36,7)+tx(0,-20,30,trim(V.labels[0],16),INK,'middle',600,'opacity=".65"')+tx(0,50,trim(left,10).length>8?44:58,trim(left,14)));
  o+=pg(690,360,rp,rc(-160,-110,320,220,GREEN,36,7)+tx(0,-20,30,trim(V.resLabel,16),INK,'middle',600,'opacity=".65"')+tx(0,50,trim(V.resText,10).length>8?44:58,cntText(trim(V.resText,14),eo(seg(s,2.2,3.4)))));
  for(let i=0;i<3;i++){const x=345+((s*120+i*60)%180),a=seg(s,0.9,1.3)*(1-seg(s,2.6,3.0));o+=`<path d="M${x-20} 330L${x+10} 360L${x-20} 390" stroke="${V.C.acc2}" stroke-width="16" fill="none" stroke-linecap="round" stroke-linejoin="round" opacity="${a*(1-(x-345)/200)}"/>`}
  const ip=bk(seg(s,0.9,1.5));let ic;
  if(/temp/.test(n)){const fill=eo(seg(s,1.2,3));ic=`${rc(-18,-110,36,150,'#fff',18,6)}${ci(0,60,36,'#ff4d6d',6)}${rc(-8,-110+150*(1-fill),16,150*fill,'#ff4d6d',8,0)}`}
  else if(/length/.test(n))ic=`${rc(-110,-26,220,52,YEL,8,6)}<path d="M-80 -26V-4M-50 -26V-12M-20 -26V-4M10 -26V-12M40 -26V-4M70 -26V-12" stroke="${INK}" stroke-width="5"/>`;
  else if(/currency|salary/.test(n))ic=ci(0,0,56,YEL,7)+tx(0,18,60,'$','#b9791a');
  else ic=ci(0,0,56,'#fff',7)+tx(0,16,/data/.test(n)?36:44,/weight/.test(n)?'kg':/volume/.test(n)?'L':/data/.test(n)?'GB':'m²');
  o+=pg(440,150,ip,ic);return o+rchip(s,3.4,V,600).replace('<g','<g opacity="0"') ;}
function vMover(s,V,v){let o=chips(s,V,70,0.2);const gy=470;
  const k=v=='car_acc'?Math.pow(seg(s,0.8,3.4),2):eo(seg(s,0.8,3.2)),x=130+520*k;
  o+=rc(30,gy+56,820,44,'#cbd5e1',14,6);for(let i=0;i<9;i++)o+=rc(((i*110-s*260)%990+990)%990-70,gy+72,54,10,'#fff',5,0);
  const moving=k>0.02&&k<0.98;
  if(v.startsWith('car')){o+=`<g transform="translate(${x} ${gy+34})">`+rc(-95,-72,190,62,V.C.acc,26,7)+rc(-50,-120,104,56,'#fff',22,7)+rc(-36,-108,34,32,'#bfe9ff',6,4)+rc(8,-108,34,32,'#bfe9ff',6,4);
    [-52,52].forEach(wx=>o+=`<g transform="translate(${wx} -6) rotate(${s*400})">${ci(0,0,28,INK,0)}${ci(0,0,12,'#fff',0)}${ln(-12,0,12,0,4,INK)}</g>`);o+='</g>';
    if(moving)for(let i=0;i<3;i++)o+=rc(x-190-i*46,gy-28+i*22,64,9,INK,4,0,'opacity=".3"')}
  else if(v=='crate'){o+=`<g transform="translate(${x} ${gy+56})">`+rc(-62,-124,124,124,YEL,10,7)+ln(-62,-124,62,0,6)+ln(62,-124,-62,0,6)+'</g>';
    const pu=1+0.08*Math.sin(s*10);o+=pg(x-120,gy-6,pu*seg(s,0.5,0.9),arrowR(-110,0,100,PINK,18)+tx(-130,-34,48,'F',PINK))}
  else{o+=`<g transform="translate(${x} ${gy-2}) rotate(${k*900})">`+ci(0,0,58,PINK,7)+`<path d="M-58 0H58M0 -58V58" stroke="${INK}" stroke-width="6" opacity=".35"/></g>`;
    if(moving)o+=pg(x+90,gy-95,1,arrowR(0,0,90,V.C.acc2,14))}
  return o+rchip(s,3.5,V,595)}
function vFall(s,V){let o=chips(s,V,60,0.2);o+=rc(120,500,640,36,'#cbd5e1',12,6);
  for(let i=0;i<=7;i++)o+=ln(150,120+i*50,i%2?175:195,120+i*50,5);o+=ln(150,120,150,500,6);
  const u=seg(s,0.8,3.0),y=120+330*u*u;
  for(let g=1;g<=3;g++){const ug=Math.max(0,u-0.07*g);o+=ci(440,120+330*ug*ug,50,PINK,0,`opacity="${0.18/g*2}"`)}
  const sq=u>=1?1-0.25*Math.exp(-(s-3.0)*8):1;
  o+=`<g transform="translate(440 ${y}) scale(${1+(1-sq)*0.8} ${sq})">`+ci(0,0,50,PINK,7)+`<path d="M-30 -20Q0 -40 30 -20" stroke="#fff" stroke-width="8" fill="none" stroke-linecap="round"/></g>`;
  return o+rchip(s,3.3,V,610)}
function vArc(s,V){let o=chips(s,V,60,0.2);o+=ln(60,520,830,520,8);
  const u=eo(seg(s,0.8,3.4));let d='M100 520';for(let k=1;k<=24;k++){const t=k/24;d+=`L${100+700*t} ${520-4*340*t*(1-t)}`}
  o+=`<path d="${d}" stroke="${V.C.acc2}" stroke-width="8" stroke-dasharray="4 18" stroke-linecap="round" fill="none"/>`;
  const x=100+700*u,y=520-4*340*u*(1-u);
  o+=ci(100,520,16,YEL,5)+`<path d="M150 520A50 50 0 0 0 144 495" stroke="${INK}" stroke-width="6" fill="none"/>`;
  o+=`<g transform="translate(${x} ${y-44}) rotate(${u*720})">`+ci(0,0,44,ORG,7)+`<path d="M-44 0H44" stroke="${INK}" stroke-width="5"/></g>`;
  if(u>=1)o+=pg(450,556,bk(seg(s,3.4,3.9)),ln(-350,0,350,0,6,GREEN)+tx(0,40,0.1,''));
  return o+rchip(s,3.5,V,610)}
function vCircuit(s,V){const x1=130,y1=190,x2=750,y2=450,L=2*(620+260);let o=chips(s,V,70,0.2);
  o+=`<path d="M${x1} ${y1}H${x2}V${y2}H${x1}Z" fill="none" ${SK(10)}/>`;
  o+=rc(x1-30,300,60,60,'#fff',0,0)+rc(x1-46,310,92,10,YEL,0,5)+rc(x1-26,336,52,10,V.C.acc,0,5)+tx(x1-90,340,40,'V',INK,'middle',800)+'';
  o+=rc(370,y1-24,160,48,'#fff',0,0)+`<path d="M380 ${y1}l15 -26l20 52l20 -52l20 52l20 -52l20 52l15 -26" fill="none" ${SK(8)}/>`+tx(450,y1-46,36,'R');
  const glow=clamp(seg(s,1.6,2.4));o+=ci(440,y2,50+6*Math.sin(s*8)*glow,'#fff3b0',0,`opacity="${0.5*glow}"`)+ci(440,y2,30,glow>0.3?YEL:'#fff',7);
  for(let i=0;i<18;i++){const d=((i/18+s*0.22*clamp(seg(s,0.4,1.0)))%1)*L;let px,py;
    if(d<620){px=x1+d;py=y1}else if(d<880){px=x2;py=y1+(d-620)}else if(d<1500){px=x2-(d-880);py=y2}else{px=x1;py=y2-(d-1500)}
    o+=ci(px,py,10,V.C.acc,4)}
  return o+rchip(s,3.4,V,595)}
function vWave(s,V){let o=chips(s,V,70,0.2),d='';const lam=300;
  for(let x=60;x<=820;x+=8)d+=(x==60?'M':'L')+x+' '+(350-110*Math.sin(6.2832*(x/lam)-s*4));
  o+=`<path d="${d}" stroke="${V.C.acc2}" stroke-width="12" fill="none" stroke-linecap="round"/>`+ln(60,350,820,350,3,INK,'opacity=".25"');
  const bp=seg(s,0.8,1.4);o+=`<g opacity="${bp}">`+ln(60+lam*0.25,215,60+lam*1.25,215,6)+ln(60+lam*0.25,205,60+lam*0.25,225,6)+ln(60+lam*1.25,205,60+lam*1.25,225,6)+tx(60+lam*0.75,190,40,'λ  /  T')+'</g>';
  const dx=60+((s*160)%760);o+=ci(dx,350-110*Math.sin(6.2832*(dx/lam)-s*4),18,PINK,6);return o+rchip(s,3.2,V,590)}
function vOrbit(s,V){let o=chips(s,V,70,0.2);const pul=1+0.12*Math.sin(s*6);
  o+=ci(200,360,100,V.C.acc2,8)+ci(690,360,46,ORG,7)+`<path d="M310 360H640" stroke="${INK}" stroke-width="5" stroke-dasharray="14 14"/>`;
  const p=seg(s,0.8,1.4);o+=`<g opacity="${p}">`+pg(380,360,pul,arrowR(-30,0,60,PINK,12))+pg(570,360,pul,`<g transform="scale(-1 1)">${arrowR(-30,0,60,PINK,12)}</g>`)+tx(470,330,44,'F',PINK)+'</g>';
  o+=tx(200,375,40,'m₁','#fff')+tx(690,372,28,'m₂','#fff')+tx(470,420,30,'r',INK,'middle',700,'opacity=".6"');return o+rchip(s,3.2,V,590)}
const MASS={H:1.008,C:12.011,N:14.007,O:15.999,Na:22.99,Mg:24.305,Al:26.982,S:32.06,Cl:35.45,K:39.098,Ca:40.078,Fe:55.845};
const ECOL={H:'#e8ebff',C:'#9ca3af',O:'#ff6b6b',N:'#60a5fa',Na:'#c084fc',Cl:'#4ade80',S:YEL};
function vAtoms(s,V){const els=[...String(V.texts[0]).matchAll(/([A-Z][a-z]?)(\d*)/g)].map(m=>({e:m[1],n:+(m[2]||1)})).slice(0,3);
  let o='';const sp=760/els.length;
  els.forEach((a,i)=>{const t0=0.5+i*0.6,p=bk(seg(s,t0,t0+0.5)),m=MASS[a.e],r=52+Math.min(44,(m||12)*1.6),x=440+(i-(els.length-1)/2)*sp;
    o+=pg(x,270,p,ci(0,0,r,ECOL[a.e]||BLUE,7)+tx(0,16,56,a.e)+(a.n>1?tx(r*0.7,-r*0.55,34,'×'+a.n,INK,'middle',800):''));
    if(m&&p>0.8)o+=tx(x,270+r+50,34,'×'+a.n+' = '+fmt(a.n*m,3),INK,'middle',700);
    if(i>0)o+=tx(x-sp/2,285,56,'+',INK,'middle',800,`opacity="${p}"`)});
  return o+rchip(s,2.9,V,560)}
function vBeaker(s,V){const mol=V.vals[0],vol=V.vals[1],lvl=0.35+0.45*clamp(vol/6);let o='';
  const top=140,bot=500,wl=bot-(bot-top)*lvl,xl=y=>270+(y-top)*(30/360),xr=y=>610-(y-top)*(30/360);
  const wy=bot-(bot-top)*lvl*eo(seg(s,0.3,1.4));
  o+=`<path d="M${xl(wy)} ${wy}L${xr(wy)} ${wy}L${xr(bot)} ${bot}L${xl(bot)} ${bot}Z" fill="#a5e8ff"/><path d="M270 ${top}L${300} ${bot}H580L610 ${top}" fill="none" ${SK(9)}/>`;
  const nd=Math.round(clamp(mol,0.5,6)*4);
  for(let i=0;i<nd;i++){const t0=1.2+i*0.12,u=eo(seg(s,t0,t0+0.7)),yy=60+(wl+40+(i*37)%(bot-wl-70)-60)*u,xx=330+(i*53)%240+10*Math.sin(s*2+i);if(u>0.01)o+=ci(xx,yy,14,V.C.acc2,4)}
  o+=tx(440,590,30,trim(V.labels[1]||'',20)+': '+V.texts[1],INK,'middle',700,'opacity=".7"');
  return o+rchip(s,3.2,V,100).replace('translate(440 100)','translate(440 60) scale(.8)')}
function vGas(s,V){let o='';const comp=eo(seg(s,1,3)),top=190+60*comp;
  o+=rc(250,top-26,380,26,'#9ca3af',8,6)+ln(440,top-26,440,110,10)+rc(400,86,80,26,INK,8,0)+`<path d="M250 ${top}V500H630V${top}" fill="none" ${SK(9)}/>`;
  for(let i=0;i<16;i++){const x=275+330*(0.5+0.5*Math.sin(1.7*s*(0.6+(i%5)*0.15)+i*1.3)),y=top+24+(476-top-24)*(0.5+0.5*Math.sin(2.1*s*(0.5+(i%4)*0.2)+i*2.1));o+=ci(x,y,13,i%3?V.C.acc2:PINK,4)}
  const tf=eo(seg(s,0.4,1.6));o+=rc(120,160+280*(1-tf),30,280*tf,'#ff4d6d',10,0)+`<path d="M120 160V440" stroke="${INK}" stroke-width="6" fill="none"/>`+ci(135,470,34,'#ff4d6d',6);
  o+=tx(440,560,30,trim(V.labels.map((l,i)=>V.texts[i]).join('  •  '),44),INK,'middle',700,'opacity=".7"');return o+rchip(s,3.2,V,615)}
function vBars(s,V,v){let data=[];
  if(v=='avg')data=allNums(V.texts[0]).map(x=>[x,1]);
  else if(v=='gpa')data=V.texts.map(t=>{const a=allNums(t);return [a[a.length-1],a[0]]});
  else data=V.texts.map(t=>{const a=allNums(t);return [a[0],a[1]]});
  data=data.filter(d=>isFinite(d[0])&&isFinite(d[1])).slice(0,6);
  const mx=v=='avg'?Math.max(...data.map(d=>d[0]),V.res)*1.15:Math.max(4,...data.map(d=>d[0])),tw=data.reduce((a,d)=>a+d[1],0);
  let o=ln(50,540,830,540,8),x=70;const gap=16,W=740-gap*(data.length-1);
  data.forEach((d,i)=>{const w=W*d[1]/tw,e=eo(seg(s,0.4+i*0.35,0.4+i*0.35+0.6)),h=d[0]/mx*380*e;
    o+=rc(x,540-h,w,h,[V.C.acc2,V.C.acc,YEL,PINK,GREEN,ORG][i%6],10,5);if(e>0.9)o+=tx(x+w/2,540-h-14,30,fmt(d[0],decs(d[0])),INK,'middle',800);x+=w+gap});
  const lp=seg(s,2.4+data.length*0.15,3.2+data.length*0.15),ly=540-V.res/mx*380;
  o+=`<path d="M50 ${ly}H${50+780*lp}" stroke="${PINK}" stroke-width="8" stroke-dasharray="18 12" fill="none" stroke-linecap="round"/>`;
  return o+rchip(s,3.4+data.length*0.15,V,610)}
function vShape(s,V){const circle=/circle/i.test(V.texts[0]);let o='';const k=eo(seg(s,0.5,2.2));
  if(circle){const r=V.vals[1],R=190;o+=ci(440,300,R,'#e8ebff',7)+`<path d="M440 300L${440+R*Math.cos(-1.5708)} ${300+R*Math.sin(-1.5708)}A${R} ${R} 0 ${k>0.5?1:0} 1 ${440+R*Math.cos(-1.5708+k*6.2832)} ${300+R*Math.sin(-1.5708+k*6.2832)}Z" fill="${V.C.acc}" ${SK(6)}/>`;
    o+=ln(440,300,630,300,8,PINK)+tx(535,285,38,'r = '+fmt(r,decs(r)),INK,'middle',800)}
  else{const L=V.vals[1],W=V.vals[2],cell=Math.min(480/L,300/W),x0=440-L*cell/2,y0=300-W*cell/2,cnt=Math.floor(L*W*k);
    for(let i=0;i<L*W;i++){const cx=i%L,cy=Math.floor(i/L);o+=rc(x0+cx*cell,y0+cy*cell,cell,cell,i<cnt?V.C.acc:'#e8ebff',0,3)}
    o+=rc(x0,y0,L*cell,W*cell,'none',0,8)+tx(440,y0-22,40,'l = '+L)+tx(x0-60,300,40,'w = '+W)}
  return o+tx(440,560,34,'?',INK,'middle',800,'opacity="0"')+rchip(s,2.5,V,600)}
function vSqrt(s,V){const n=V.vals[0],side=Math.max(1,Math.round(Math.sqrt(n))),cell=Math.min(36,380/side),x0=440-side*cell/2,y0=270-side*cell/2,cnt=Math.floor(n*eo(seg(s,0.4,2.4)));let o='';
  for(let i=0;i<Math.min(n,400);i++)o+=rc(x0+(i%side)*cell,y0+Math.floor(i/side)*cell,cell,cell,i<cnt?(Math.floor(i/side)%2?V.C.acc:V.C.acc2):'#e8ebff',0,2);
  o+=tx(440,y0-18,40,'√'+fmt(n,decs(n))+' ?',INK,'middle',800,`opacity="${seg(s,0.2,0.6)}"`)+tx(x0-50,270,44,side,PINK,'middle',800,`opacity="${seg(s,2.2,2.6)}"`)+tx(440,y0+side*cell+50,44,side,PINK,'middle',800,`opacity="${seg(s,2.2,2.6)}"`);
  return o+rchip(s,2.8,V,600)}
function vPower(s,V){const isLog=/log/i.test(V.name),b=isLog?V.vals[1]:V.vals[0],ex=isLog?Math.round(V.res):V.vals[1],n=Math.min(ex,10);let o=ln(50,520,830,520,8);
  const mxv=Math.pow(b,ex);
  for(let k=0;k<=n;k++){const e=eo(seg(s,0.4+k*0.22,0.4+k*0.22+0.4)),val=Math.pow(b,k),h=Math.max(8,val/mxv*330)*e,w=Math.min(60,720/(n+1)-8),x=70+k*(740/(n+1));
    o+=rc(x,520-h,w,h,k==n?GREEN:(k%2?V.C.acc:V.C.acc2),8,5);if(e>0.9&&(k>=n-2||k==0))o+=tx(x+w/2,520-h-14,26,fmt(val,0),INK,'middle',800)}
  o+=tx(440,590,40,isLog?b+' ^ ? = '+fmt(V.vals[0],0):b+' ^ '+ex,INK,'middle',800);return o+rchip(s,3.2,V,100).replace('translate(440 100)','translate(270 70) scale(.7)')}
function vFraction(s,V){const [a,b]=String(V.texts[0]).split('/').map(Number),m=String(V.resText).split('/').map(Number),c=m[0],d=m[1];let o='';
  const pie=(cx,cy,r,n,k,col,vis)=>{let q='';for(let i=0;i<n;i++){const a0=-1.5708+i*6.2832/n,a1=a0+6.2832/n;q+=`<path d="M${cx} ${cy}L${cx+r*Math.cos(a0)} ${cy+r*Math.sin(a0)}A${r} ${r} 0 0 1 ${cx+r*Math.cos(a1)} ${cy+r*Math.sin(a1)}Z" fill="${i<k?col:'#e8ebff'}" ${SK(n>12?3:6)}/>`}return `<g opacity="${vis}">${q}</g>`};
  const k1=Math.floor(a*eo(seg(s,0.5,1.8)));o+=pie(220,300,170,b,k1,V.C.acc2,bk(seg(s,0.3,0.6)))+tx(220,540,64,a+'/'+b,INK,'middle',800,`opacity="${seg(s,0.4,0.8)}"`);
  o+=arrowR(410,300,90,PINK,16).replace('<path',`<path opacity="${seg(s,1.9,2.3)}"`);
  const k2=Math.floor(c*eo(seg(s,2.4,3.2)));o+=pie(660,300,170,d,k2,GREEN,bk(seg(s,2.2,2.6)))+tx(660,540,64,c+'/'+d,INK,'middle',800,`opacity="${seg(s,2.4,2.8)}"`);return o}
function vGlass(s,V){const lit=V.res,f=clamp(lit/5)*0.75+0.15,k=eo(seg(s,0.5,2.8));let o='';const top=110,bot=470,wy=bot-(bot-top)*f*k;
  const xl=y=>300+(y-top)*(30/360),xr=y=>580-(y-top)*(30/360);
  o+=`<path d="M${xl(wy)} ${wy}L${xr(wy)} ${wy}L${xr(bot)} ${bot}L${xl(bot)} ${bot}Z" fill="#7dd3fc"/><path d="M300 ${top}L330 ${bot}H550L580 ${top}" fill="none" ${SK(9)}/>`;
  for(let i=0;i<6;i++){const u=((s*0.5+i*0.17)%1);o+=ci(340+(i*41)%200,bot-10-(bot-wy-30)*u,6+i%3*2,'#fff',3,`opacity="${0.8*(1-u)}"`)}
  const dp=seg(s,0.2,0.6)*(1-seg(s,1.6,1.9));o+=`<path d="M440 ${40+60*seg(s,0.2,1.8)}q20 30 0 44q-20 -14 0 -44z" fill="#38bdf8" ${SK(5)} opacity="${dp}"/>`;
  o+=tx(440,545,32,V.labels.map((l,i)=>V.texts[i]).join('  •  ').slice(0,46),INK,'middle',700,'opacity=".7"');return o+rchip(s,3.0,V,610)}
function vFlame(s,V){const p=bk(seg(s,0.4,1.4)),w=1+0.05*Math.sin(s*9);let o='';
  o+=pg(440,310,p*w,`<path d="M0 -190C60 -110 130 -70 130 20C130 100 70 150 0 150C-70 150 -130 100 -130 20C-130 -30 -90 -60 -70 -100C-50 -40 -20 -50 0 -190Z" fill="#ff9f43" ${SK(9)}/><path d="M0 -60C40 -10 80 10 80 60C80 110 40 140 0 140C-40 140 -80 110 -80 60C-80 20 -40 0 0 -60Z" fill="${YEL}" ${SK(6)}/>`);
  const ic=[[120,190,'#4ade80'],[760,200,'#ff5d8f'],[130,470,YEL],[750,470,'#7dd3fc']];
  ic.forEach((c,i)=>{const q=bk(seg(s,1.2+i*0.25,1.8+i*0.25));o+=pg(c[0],c[1]+6*Math.sin(s*2+i),q,ci(0,0,56,c[2],7)+tx(0,14,44,['🍎','💪','🥗','💧'][i]))});
  return o+tx(440,560,32,V.labels.map((l,i)=>V.texts[i]).join('  •  ').slice(0,44),INK,'middle',700,'opacity=".6"')+rchip(s,2.6,V,610)}
function vFormula(s,V){const f=V.formula||V.name,tot=f.replace(/\|/g,'').length,n=Math.floor(tot*eo(seg(s,0.4,2.6)));const L=[];
  f.split('|').forEach(part=>{let cur='';part.split(' ').forEach(w=>{if((cur+' '+w).trim().length>22&&cur){L.push(cur);cur=w}else cur=(cur+' '+w).trim()});if(cur)L.push(cur)});
  let o='',used=0;L.forEach((l,i)=>{const take=Math.max(0,Math.min(l.length,n-used));used+=l.length;o+=tx(440,150+i*90,64,l.slice(0,take)+((take<l.length&&take>0)?'|':''),INK,'middle',800)});
  o+=chips(s,V,430,2.4);return o+rchip(s,3.6,V,560)}
function viz(kind,s,V){const [k,v]=String(kind||'formula').split('_');
  const m={pie:vPie,tag:vTag,balance:vBalance,growth:vGrowth,convert:vConvert,fall:vFall,arc:vArc,circuit:vCircuit,wave:vWave,orbit:vOrbit,atoms:vAtoms,beaker:vBeaker,gas:vGas,shape:vShape,sqrt:vSqrt,power:vPower,fraction:vFraction,glass:vGlass,flame:vFlame,formula:vFormula};
  let body;try{body=k=='gauge'?vGauge(s,V,v):k=='mover'?vMover(s,V,v):k=='bars'?vBars(s,V,v):(m[k]||vFormula)(s,V)}catch(e){body=vFormula(s,V)}
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 660" width="880" height="660">${body}</svg>`}

// ===== PHONE MOCKUP of the website (demo scene): typed inputs, tap, result, steps =====
const TABS={math:'Math',finance:'Finance',physics:'Physics',chemistry:'Chemistry',health:'Health',conversion:'Convert'};
function phoneLayout(n){const fh=n>=4?84:100,y0=458;return {fh,y0,by:y0+n*fh+8,tb:0.7+n*1.3}}
function vPhone(s,V){
  const n=V.labels.length,L=phoneLayout(n),C=V.C,tb=L.tb,press=tb+0.9,by=L.by;let o='';
  o+=`<defs><linearGradient id="phg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3a4066"/><stop offset="1" stop-color="#0c0f1d"/></linearGradient>
<linearGradient id="hdg" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="${C.acc2}"/><stop offset="1" stop-color="${C.acc}"/></linearGradient>
<clipPath id="scr"><rect x="26" y="26" width="588" height="1068" rx="68"/></clipPath></defs>`;
  o+=rc(0,200,8,90,'#1a1d33',3,0)+rc(632,260,8,150,'#1a1d33',3,0)+rc(6,6,628,1108,'url(#phg)',92,6,'stroke="#05060d"')+rc(26,26,588,1068,'#f4f6ff',68,0);
  o+='<g clip-path="url(#scr)">';
  o+=tx(86,76,26,'9:41','#151a3a','middle',800)+rc(520,54,44,22,'#151a3a',6,0)+rc(566,60,5,10,'#151a3a',2,0)+[0,1,2,3].map(i=>rc(458+i*11,74-6-i*4,7,6+i*4,'#151a3a',2,0)).join('');
  o+=rc(250,44,140,38,'#05060d',19,0);
  o+=rc(52,104,536,62,'#e4e8f6',31,0)+`<rect x="82" y="127" width="18" height="15" rx="3" fill="#6b7280"/><path d="M85 127V121Q91 110 97 121V127" fill="none" stroke="#6b7280" stroke-width="3"/>`+tx(116,146,27,'humpycalculator.com','#151a3a','start',700);
  o+=`<rect x="26" y="188" width="588" height="88" fill="url(#hdg)"/>`+ci(86,232,30,'#fff',0)+tx(86,246,38,'π',C.acc2,'middle',800)+tx(134,246,34,'Humpy Calculator','#fff','start',800);
  const names=Object.values(TABS),wd=names.map(x=>x.length*13+36);let ax=44,tot=0;names.forEach((x,i)=>{if(x==TABS[V.cat])ax=tot;tot+=wd[i]+8});
  const shift=Math.min(0,584-(44+ax+wd[names.indexOf(TABS[V.cat])]))*eo(seg(s,0.3,1.2));let x=44+shift;
  names.forEach((nm,i)=>{const act=nm==TABS[V.cat];o+=rc(x,296,wd[i],46,act?C.acc2:'#e4e8f6',23,0)+tx(x+wd[i]/2,328,24,nm,act?'#fff':'#4b5563','middle',700);x+=wd[i]+8});
  const tp=eo(seg(s,0.2,0.7));o+=`<g opacity="${tp}">`+tx(58,404,(V.name.length>20?30:36),trim((V.emoji||'')+' '+V.name,32),'#151a3a','start',800)+'</g>';
  for(let i=0;i<n;i++){const t0=0.7+i*1.3,y=L.y0+i*L.fh,p=eo(seg(s,t0,t0+0.4)),bh=L.fh-44,txt=[...V.texts[i]],k=Math.min(txt.length,Math.floor(Math.max(0,s-(t0+0.4))*10)),act=s>=t0+0.3&&s<t0+0.4+txt.length/10+0.35;
    o+=`<g opacity="${p}" transform="translate(0 ${(1-p)*30})">`+tx(60,y+22,22,trim(V.labels[i],36),'#151a3a','start',600,'opacity=".6"')+
      `<rect x="56" y="${y+30}" width="528" height="${bh}" rx="18" fill="#fff" stroke="${act?C.acc2:'#cfd5ea'}" stroke-width="${act?5:3}"/>`+
      tx(80,y+30+bh/2+12,34,txt.slice(0,k).join('')+((s>=t0+0.4&&k<txt.length)?'|':''),'#151a3a','start',800)+'</g>'}
  const bp=bk(seg(s,tb,tb+0.5)),pp=s-press,dip=(pp>0&&pp<0.3)?1-0.07*Math.sin(pp/0.3*Math.PI):1;
  o+=`<g transform="translate(320 ${by+35}) scale(${Math.max(0.001,bp*dip)}) translate(-320 ${-(by+35)})">`+rc(56,by,528,70,'url(#hdg)',35,0)+tx(320,by+47,32,V.calcLabel||'Calculate','#fff','middle',800)+'</g>';
  const ry=by+92,rp=bk(seg(s,press+0.2,press+0.8));
  if(rp>0.01){o+=pg(320,ry+48,rp,rc(-264,-48,528,96,'#d9fbe6',24,0,'stroke="#22c55e" stroke-width="4"')+tx(-240,-12,22,trim(V.resLabel,34),'#14532d','start',700,'opacity=".75"')+tx(-240,34,44,cntText(V.resText,eo(seg(s,press+0.3,press+1.5))),'#14532d','start',800)+ci(222,0,28,'#22c55e',0)+'<path d="M208 0L219 11L237 -10" fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>')}
  const sy=ry+108,sp=eo(seg(s,press+1.5,press+2.0));
  if(n<=3&&sp>0.01)o+=`<g opacity="${sp}" transform="translate(0 ${(1-sp)*24})">`+rc(56,sy,528,88,'#fff',20,0,'stroke="#cfd5ea" stroke-width="3"')+tx(78,sy+30,20,'STEPS','#7c3aed','start',800)+tx(78,sy+64,22,trim((V.formula||'').replace(/\|/g,'  →  '),46),'#151a3a','start',700)+'</g>';
  const cp=eo(seg(s,tb+0.2,press)),vis=(s>tb+0.2&&s<press+0.9)?1:0,cdip=(pp>0&&pp<0.25)?0.82:1;
  o+=`<g opacity="${vis}" transform="translate(${400+(1-cp)*170} ${by+120+(1-cp)*210}) scale(${cdip})"><text font-size="86" x="-38" y="10">👆</text></g>`;
  const rpp=pp/0.5;if(rpp>0&&rpp<1)o+=`<circle cx="402" cy="${by+50}" r="${20+110*rpp}" fill="none" stroke="${C.acc2}" stroke-width="8" opacity="${1-rpp}"/>`;
  o+=rc(240,1072,160,8,'#151a3a',4,0,'opacity=".45"')+'</g>';
  return `<svg xmlns="http://www.w3.org/2000/svg" direction="ltr" viewBox="0 0 640 1120" width="620" height="1085">${o}</svg>`}

const D = __DATA__;
const C=D.colors;
const clamp=(x,a=0,b=1)=>Math.min(b,Math.max(a,x));
const easeOut=x=>1-Math.pow(1-x,3);
const easeIO=x=>x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2;
const easeBack=x=>{const c1=1.70158,c3=c1+1;return 1+c3*Math.pow(x-1,3)+c1*Math.pow(x-1,2)};
function mulberry32(a){return function(){var t=a+=0x6D2B79F5;t=Math.imul(t^t>>>15,t|1);t^=t+Math.imul(t^t>>>7,t|61);return((t^t>>>14)>>>0)/4294967296}}
const root=document.documentElement;
root.style.setProperty('--acc',C.acc);root.style.setProperty('--acc2',C.acc2);
if(D.rtl)document.body.dir='rtl';
function h(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e}
function a(e,delay,kind){e.dataset.in=delay;e.dataset.kind=kind||'up';e.style.opacity=0;return e}
const $=id=>document.getElementById(id);
const DPR=D.dpr||1;const cvf=$('cvf');cvf.width=1080*DPR;cvf.height=1920*DPR;const cf=cvf.getContext('2d');cf.setTransform(DPR,0,0,DPR,0,0);
const stage=$('stage'),prog=$('prog'),wipe=$('wipe'),grain=$('grain');

(function(){const c=document.createElement('canvas');c.width=c.height=128;const x=c.getContext('2d'),im=x.createImageData(128,128),g=mulberry32(7);
 for(let i=0;i<im.data.length;i+=4){const v=g()*255;im.data[i]=im.data[i+1]=im.data[i+2]=v;im.data[i+3]=255}
 x.putImageData(im,0,0);grain.style.backgroundImage='url('+c.toDataURL()+')'})();

// floating math symbols from the website hero: pi Sigma sqrt divide times infinity
const SY=['π','Σ','√','÷','×','∞'];
function mkSyms(parent){return SY.concat(SY).map((ch,i)=>{const e=h('div','sym',ch);parent.appendChild(e);
  return {el:e,x:(i*191+60)%960,y0:(i*337)%2100,v:22+(i%5)*10,r:(i%2?1:-1)*(8+i*3)}})}
function updSyms(o,t){o.syms.forEach(q=>{const y=(((q.y0-t*q.v)%2200)+2200)%2200-150;q.el.style.transform=`translate(${q.x}px,${y}px) rotate(${t*q.r}deg)`})}

const scenes=[];
function mkScene(z){
  const el=h('div','scene');el.style.zIndex=z;
  const art=h('div','art'),syms=h('div','syms'),ui=h('div','ui'),c=h('div','center');
  ui.appendChild(c);el.append(art,syms,ui);stage.appendChild(el);
  const o={el,art,ui,c,syms:mkSyms(syms)};scenes.push(o);return o}
function subtitle(o,i){const sb=a(h('div','sub'),0.25,'up');sb.appendChild(h('div','sn',D.narr[i]));
  if(D.narr_en)sb.appendChild(h('div','en',D.narr_en[i]));o.ui.appendChild(sb)}
function mkBtn(text,cls,delay,press,withCursor){
  const wrap=a(h('div','btnwrap'),delay,'pop');wrap.dataset.press=press;
  const b=h('div','btn '+(cls||''));b.append(h('span','bt',text),h('div','shine'));wrap.appendChild(b);
  if(withCursor){const cu=h('div','cursor','👆');cu.dataset.t0=delay+0.2;cu.dataset.press=press;
    const rp=h('div','ripple');rp.dataset.press=press;wrap.append(cu,rp)}
  return wrap}
function charRefs(o,pre){Object.assign(o,{zg:$(pre+'zg'),head:$(pre+'hg'),sw:$(pre+'sw'),eyes:[$(pre+'eL'),$(pre+'eR')],fl:[0,1,2].map(i=>$(pre+'f'+i)),tb:$(pre+'tb'),dust:Array.from({length:14},(_,i)=>$(pre+'d'+i))})}

// ===== scene 1: the problem (character on the couch) =====
let o=mkScene(1);
o.art.innerHTML=room('stress','a',C,D.story);charRefs(o,'a');
o.c.className='topbox';
const hk=h('div','hook');
const words=D.hook_text.split(/\s+/).filter(Boolean);
words.forEach((w,i)=>{const sp=a(h('span','w',w),0.25+i*0.12,'word');if(i==words.length-1)sp.style.color=C.acc;hk.appendChild(sp)});
o.c.appendChild(hk);subtitle(o,0);

// ===== scene 2: PURPOSE - through the eye into a themed world, then an animated graphic of what the calculator is for =====
o=mkScene(2);
o.art.innerHTML=world(D.cat,'b',C);
o.props=SLOTS.map((_,i)=>$('bp'+i));o.clouds=[0,1,2].map(i=>$('bc'+i));o.mask=[1,1,1,0,0];
const V={C,name:D.calc_name,labels:D.inputs.map(i=>i.label),texts:D.inputs.map(i=>i.value),vals:D.inputs.map(i=>nn(i.value)),
  resLabel:D.result_label,resText:String(D.result_value),res:nn(D.result_value),formula:D.formula||''};
const ptitle=a(h('div','ptitle',D.purpose_text),0.45,'pop');
const panel=a(h('div','panel'),0.15,'pop');o.viz=h('div','viz');panel.appendChild(o.viz);
o.c.append(ptitle,panel);
if(D.formula&&!/^formula/.test(D.visual))o.c.appendChild(a(h('div','fchip',D.formula.replace(/\|/g,'  →  ')),1.2,'up'));
subtitle(o,1);

// ===== scene 3: demo - a real phone showing the website =====
o=mkScene(3);
o.art.innerHTML=world(D.cat,'c',C);
o.props=SLOTS.map((_,i)=>$('cp'+i));o.clouds=[0,1,2].map(i=>$('cc'+i));o.mask=[1,1,1,0,0];
V.cat=D.cat;V.emoji=D.emoji;V.calcLabel=D.calc_label;
const PL=phoneLayout(D.inputs.length),tb=PL.tb;
const phoneEl=h('div','phone');o.phone=phoneEl;
o.c.appendChild(a(phoneEl,0.0,'pop'));subtitle(o,2);

// ===== scene 4: the result (count-up, glow, burst) =====
o=mkScene(4);
o.art.innerHTML=world(D.cat,'r',C);
o.props=SLOTS.map((_,i)=>$('rp'+i));o.clouds=[0,1,2].map(i=>$('rc'+i));
o.rays=h('div','rays');o.art.appendChild(o.rays);
const m=String(D.result_value).match(/^([^\d\-]*)(-?[\d,]*\.?\d+)(.*)$/);
const num=h('div','num');
if(m&&!/^\//.test(m[3])){num.classList.add('count');num.dataset.pre=m[1];num.dataset.suf=m[3];
  num.dataset.to=parseFloat(m[2].replace(/,/g,''));num.dataset.dec=(m[2].split('.')[1]||'').length;
  num.dataset.start=0.7;num.dataset.dur=1.6;num.textContent=m[1]+'0'+m[3]}else{num.textContent=D.result_value}
const rc2=a(h('div','rcard'),0.35,'pop');rc2.append(h('div','rl',D.result_label),num,h('div','rn',D.calc_name),a(h('div','react',D.reaction||'🎉'),1.0,'pop'));
o.c.append(a(h('div','okc','✓'),0.1,'pop'),rc2);subtitle(o,3);

// ===== scene 5: pull out of the eye -> happy ending -> type the website into the browser =====
o=mkScene(2);
o.art.innerHTML=room('happy','d',C,D.story);charRefs(o,'d');
o.c.className='topbox';
const abar=a(h('div','abar typed'),1.0,'up');abar.dataset.text=D.site_url;abar.dataset.start=1.3;abar.dataset.speed=14;
const ctaWrap=mkBtn(D.cta,'big2',2.9,3.7,false);ctaWrap.dataset.pulse=4.0;
const chips3=h('div','chips3');
D.tagline.split('•').map(x=>x.trim()).filter(Boolean).slice(0,3).forEach((tt,i)=>chips3.appendChild(a(h('div','chip3',tt),3.2+i*0.2,'pop')));
o.c.append(a(h('div','brand',D.site_name),0.7,'up'),abar,ctaWrap,chips3);
subtitle(o,4);

// ===== timeline =====
const SC=D.scenes;
const ZPRE=0.9,ZLEN=1.25,E=[592,811],PR=9,KMAX=150;
const T1=SC[1].start-ZPRE,T3=SC[4].start-0.05;
const kIn=t=>Math.exp(Math.log(KMAX)*Math.pow(clamp((t-T1)/ZLEN),1.8));
const kOut=t=>Math.exp(Math.log(KMAX)*(1-easeOut(clamp((t-T3)/1.0))));
function setZoom(o,k){o.zg.setAttribute('transform',`translate(${E[0]} ${E[1]}) scale(${k}) translate(${-E[0]} ${-E[1]})`)}
function charLife(o,t,k,tp){
  const calm=1-clamp((k-1)/0.5);
  o.head.setAttribute('transform',`translate(0 ${Math.sin(t*2.2)*4*calm})`);
  const ph=t%2.6,op=ph>2.45?1-Math.sin((ph-2.45)/0.15*Math.PI)*0.9:1,v=1-(1-op)*calm;
  o.eyes.forEach((e,i)=>{const cx=i?592:488;e.setAttribute('transform',`translate(${cx} 805) scale(1 ${v}) translate(${-cx} -805)`)});
  if(o.sw)o.sw.setAttribute('transform',`translate(0 ${Math.sin(t*3)*7})`);
  const P=[[400,640],[540,540],[310,720]];
  o.fl.forEach((f,i)=>{f.setAttribute('transform',`translate(${P[i][0]} ${P[i][1]+Math.sin(t*2+i*2)*14}) rotate(${Math.sin(t*1.5+i)*12})`)});
  o.tb.setAttribute('transform',`translate(800 ${600+Math.sin(t*1.6)*8}) scale(${Math.max(0,tp)}) rotate(${Math.sin(t*1.3)*3})`);
  o.dust.forEach((c,i)=>{if(c)c.setAttribute('transform',`translate(${Math.sin(t*0.6+i*1.7)*18} ${Math.cos(t*0.5+i*1.3)*14-((t*7+i*43)%70)})`)});
}
function updProps(o,t,local){
  (o.props||[]).forEach((g,i)=>{if(!g)return;
    if(o.mask&&o.mask[i]){g.setAttribute('transform','translate(0 0) scale(0)');return}
    const p=clamp((local+0.8-i*0.12)/0.55),s=Math.max(0,easeBack(p)*SLOTS[i][2]);
    g.setAttribute('transform',`translate(${SLOTS[i][0]} ${SLOTS[i][1]+Math.sin(t*1.6+i*1.3)*14}) rotate(${Math.sin(t*1.1+i)*7}) scale(${s})`)});
  (o.clouds||[]).forEach((g,i)=>{if(g)g.setAttribute('transform',`translate(${((t*(18+i*9)+i*420)%1500)-210} ${420+i*330})`)});
}
function visible(i,t){
  const s0=SC[i].start,s1=i+1<SC.length?SC[i+1].start:1e9;
  if(i==0)return {on:t<SC[1].start+0.45,op:1,clip:'none'};
  if(i==1){const r=PR*kIn(t);return {on:t>=T1&&t<s1+0.12,op:clamp((s1+0.12-t)/0.24),clip:r<1300?`circle(${r}px at ${E[0]}px ${E[1]}px)`:'none'}}
  if(i==2)return {on:t>=s0-0.12&&t<s1+0.12,op:Math.min(clamp((t-(s0-0.12))/0.24),clamp((s1+0.12-t)/0.24)),clip:'none'};
  if(i==3){const p=clamp((t-(s1-0.55))/0.6),r=1700*(1-easeIO(p));
    return {on:t>=s0-0.12&&t<s1+0.06,op:clamp((t-(s0-0.12))/0.24),clip:p>0?`circle(${r}px at ${E[0]}px ${E[1]}px)`:'none'}}
  return {on:t>=s0-0.55,op:1,clip:'none'}}

// ===== bursts: confetti + shockwave + camera shake =====
const COLS=[C.acc,C.acc2,'#ffd166','#ff5d8f','#ffffff'];
const bursts=[
 {t0:SC[2].start+tb+0.9,el:phoneEl,rel:[402/640,(PL.by+50)/1120],n:26,life:0.9,sp:700,shake:6,ring:false},
 {t0:SC[3].start+2.3,pos:[540,790],n:80,life:1.8,sp:1100,shake:16,ring:true},
 {t0:SC[4].start+3.8,el:ctaWrap,n:60,life:1.6,sp:1000,shake:8,ring:true}];

function drawBurst(ctx,b,t){
  const e=t-b.t0;if(e<0||e>b.life)return;
  if(!b.pos){const r=b.el.getBoundingClientRect();b.pos=b.rel?[r.left+r.width*b.rel[0],r.top+r.height*b.rel[1]]:[r.left+r.width/2,r.top+r.height/2]}
  const x=b.pos[0],y=b.pos[1];
  for(let i=0;i<b.n;i++){const g=mulberry32(1000+i*131+b.n*7);
    const ang=g()*6.2832,sp=b.sp*(0.35+0.65*g()),w=8+g()*14,hh=5+g()*8,spin=(g()-.5)*16,rot=g()*6.28,col=COLS[Math.floor(g()*COLS.length)];
    const px=x+Math.cos(ang)*sp*e*0.8,py=y+Math.sin(ang)*sp*e*0.8-350*e+700*e*e;
    ctx.save();ctx.globalAlpha=Math.pow(clamp(1-e/b.life),0.6);ctx.translate(px,py);ctx.rotate(rot+spin*e);
    ctx.fillStyle=col;ctx.fillRect(-w/2,-hh/2,w,hh);ctx.restore()}
  if(b.ring){const p=e/0.9;
    if(p<1){ctx.save();ctx.globalAlpha=(1-p)*0.7;ctx.strokeStyle='#ffffff';ctx.lineWidth=14*(1-p)+2;
      ctx.beginPath();ctx.arc(x,y,easeOut(p)*900,0,6.2832);ctx.stroke();ctx.restore()}
    if(e<0.15){ctx.save();ctx.globalAlpha=0.3*(1-e/0.15);ctx.fillStyle='#ffffff';ctx.fillRect(0,0,1080,1920);ctx.restore()}}
}
function drawLines(t){  // speed lines while flying into / out of the eye
  const p1=clamp((t-T1)/ZLEN),p3=clamp((t-T3)/1.0);
  let al=0;
  if(t>=T1&&t<SC[1].start+0.35)al=Math.min(1,p1*1.6)*0.75;else if(t>=T3&&p3<1)al=(1-p3)*0.7;
  if(al<0.02)return;
  const N=44;cf.save();cf.strokeStyle='#ffffff';cf.globalAlpha=al;
  for(let i=0;i<N;i++){const g=mulberry32(i*977+Math.floor(t*30)*13),ang=i/N*6.2832+g()*0.1,r0=260+g()*300,r1=1900;
    cf.lineWidth=4+g()*10;cf.beginPath();cf.moveTo(E[0]+Math.cos(ang)*r0,E[1]+Math.sin(ang)*r0);cf.lineTo(E[0]+Math.cos(ang)*r1,E[1]+Math.sin(ang)*r1);cf.stroke()}
  cf.restore();
}

window.render=function(t){
  prog.style.width=(t/D.total*100)+'%';
  const fr=Math.floor(t*30);
  grain.style.backgroundPosition=((fr*53)%128)+'px '+((fr*97)%128)+'px';
  let sx=0,sy=0;
  bursts.forEach(b=>{const e=t-b.t0;if(e>0&&e<0.6){const k=Math.exp(-e*7)*b.shake;sx+=Math.sin(e*85)*k;sy+=Math.cos(e*70)*k}});
  stage.style.transform=`translate(${sx}px,${sy}px)`;
  const bnd=[SC[2].start,SC[3].start];   // light-sweep wipe + glitch: purpose -> demo -> result
  stage.style.textShadow=bnd.some(b=>Math.abs(t-b)<0.14)?'9px 0 rgba(255,0,90,.85),-9px 0 rgba(0,220,255,.85)':'none';
  let wx=-4000,wo=0;
  bnd.forEach(b=>{const wp=(t-(b-0.3))/0.6;if(wp>0&&wp<1){wx=-2600+5200*wp;wo=1}});
  wipe.style.transform=`translateX(${wx}px) skewX(-8deg)`;wipe.style.opacity=wo;

  scenes.forEach((o,i)=>{
    const S=SC[i],local=t-S.start,v=visible(i,t),el=o.el;
    el.style.opacity=v.on?v.op:0;
    if(!v.on)return;
    el.style.clipPath=v.clip;
    updSyms(o,t);
    if(i==0){const k=kIn(t);setZoom(o,k);charLife(o,t,k,bk(seg(t,0.5,1.1)));o.ui.style.opacity=1-clamp((t-T1)/0.3)}
    if(i==4){const k=kOut(t);setZoom(o,k);charLife(o,t,k,bk(seg(local,0.9,1.5)))}
    if(i!=1)o.art.style.transform=`translate(${Math.sin(t*0.4)*8}px,${Math.cos(t*0.33)*6}px)`;   // parallax drift
    if(i==2)o.phone.innerHTML=vPhone(local,V);
    if(i>=1&&i<=3){updProps(o,t,local);o.c.style.transform=`scale(${1+0.04*clamp(local/S.dur)}) rotate(${Math.sin(t*0.5)*0.4}deg)`}
    if(i==3)o.rays.style.transform=`rotate(${t*14}deg)`;
    if(i==1){const p=clamp((local+ZPRE)/ZLEN);o.art.style.transform=`translate(${Math.sin(t*0.4)*8}px,${Math.cos(t*0.33)*6}px) scale(${1+0.35*(1-easeOut(p))})`;
      o.viz.innerHTML=viz(D.visual,Math.max(0,local-0.3),V)}

    el.querySelectorAll('[data-kind]').forEach(e=>{
      const p=clamp((local-parseFloat(e.dataset.in))/0.6),q=easeOut(p),k=e.dataset.kind;
      let scl=1,ty=0,rot=0;
      if(k=='up')ty=(1-q)*70;
      if(k=='pop')scl=0.5+0.5*easeBack(p);
      if(k=='word'){scl=0.55+0.45*easeBack(p);ty=(1-q)*90;rot=-(1-q)*9}
      if(e.dataset.float)ty+=Math.sin(local*1.6)*8*q;
      if(e.dataset.press){const pp=local-parseFloat(e.dataset.press);if(pp>0&&pp<0.4)scl*=1-0.08*Math.sin(pp/0.4*Math.PI)}
      if(e.dataset.pulse&&local>parseFloat(e.dataset.pulse))scl*=1+0.035*Math.sin((local-parseFloat(e.dataset.pulse))*7);
      e.style.opacity=q;e.style.transform=`translateY(${ty}px) rotate(${rot}deg) scale(${scl})`;
    });
    el.querySelectorAll('.shine').forEach(e=>{e.style.transform=`translateX(${((local*520)%1500)-250}px) skewX(-20deg)`});
    el.querySelectorAll('.cursor').forEach(e=>{
      const t0=parseFloat(e.dataset.t0),pr=parseFloat(e.dataset.press),p=easeIO(clamp((local-t0)/0.75));
      const dip=(local>pr&&local<pr+0.25)?0.82:1;
      e.style.opacity=(local>t0&&local<pr+0.9)?1:0;
      e.style.transform=`translate(${(1-p)*260}px,${(1-p)*320}px) translate(-45%,-10%) scale(${dip})`});
    el.querySelectorAll('.ripple').forEach(e=>{
      const pp=(local-parseFloat(e.dataset.press))/0.5;
      e.style.opacity=(pp>0&&pp<1)?(1-pp)*0.8:0;e.style.transform=`translate(-50%,-50%) scale(${0.3+1.6*clamp(pp)})`});
    el.querySelectorAll('.typed').forEach(e=>{
      const txt=[...e.dataset.text],st=parseFloat(e.dataset.start),sp=parseFloat(e.dataset.speed);
      const k=Math.min(txt.length,Math.floor(Math.max(0,local-st)*sp));
      e.textContent=txt.slice(0,k).join('')+((local>=st&&k<txt.length)?'|':'');
      const act=local>=st-0.1&&local<st+txt.length/sp+0.35;
      e.style.borderColor=act?C.acc2:'#151a3a';
      e.style.boxShadow=act?`0 0 0 6px ${C.acc}`:'none';
    });
    el.querySelectorAll('.count').forEach(e=>{
      const st=parseFloat(e.dataset.start),p=easeOut(clamp((local-st)/parseFloat(e.dataset.dur)));
      const d=+e.dataset.dec;
      e.textContent=e.dataset.pre+(parseFloat(e.dataset.to)*p).toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d})+e.dataset.suf;
    });
  });

  cf.clearRect(0,0,1080,1920);
  drawLines(t);
  bursts.forEach(b=>drawBurst(cf,b,t));
};
window.render(0);
</script></body></html>"""


class SlowRender(Exception):
    pass


def _render_chunk(args):
    """Worker: its own Chromium draws frames start..stop-1 and saves them as JPEG files."""
    html, scale, fps, outdir, start, stop = args
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--font-render-hinting=none"])
        page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=scale)
        page.set_content(html, wait_until="load")
        page.evaluate("document.fonts.ready.then(() => true)")
        t0 = time.time()
        for f in range(start, stop):
            page.evaluate("t => window.render(t)", f / fps)
            page.screenshot(path=f"{outdir}/{f:05d}.jpg", type="jpeg", quality=95)
        secs = time.time() - t0
        browser.close()
    return stop - start, secs


def _missing_ranges(fdir, frames):
    out, start = [], None
    for f in range(frames + 1):
        miss = f < frames and not (Path(fdir) / f"{f:05d}.jpg").exists()
        if miss and start is None:
            start = f
        if not miss and start is not None:
            out.append((start, f))
            start = None
    return out


def render_video(data, audio, out, scale):
    """Every frame is drawn in Chromium. Frames are split between several browsers that run at the
    same time (one per CPU core), then FFmpeg joins them with the audio."""
    fps = int(CFG.get("fps", 30))
    frames = int(data["total"] * fps)
    budget = float(CFG.get("max_render_minutes", 40))
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 2)
    workers = max(1, min(int(CFG.get("render_workers") or cpus), cpus, 4))
    html = HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    fdir = WORK / "frames"
    shutil.rmtree(fdir, ignore_errors=True)
    fdir.mkdir(parents=True)
    t_start = time.time()

    # 1) a few frames in this process: warms up and measures the speed
    cal = min(8, frames)
    n, secs = _render_chunk((html, scale, fps, str(fdir), 0, cal))
    per = secs / max(1, n)
    proj = per * (frames - cal) / (workers * 0.8) / 60
    print(f"{workers} parallel browsers | {per:.2f}s per frame each -> about {proj:.1f} min for {frames} frames", flush=True)
    if scale > 1 and proj > budget:
        raise SlowRender(f"projected {proj:.0f} min > {budget:.0f} min budget")

    # 2) the rest, in parallel
    rest = frames - cal
    if rest > 0:
        size = -(-rest // (workers * 2 if workers > 1 else 1))
        jobs = [(html, scale, fps, str(fdir), a, min(frames, a + size)) for a in range(cal, frames, size)]
        try:
            if workers > 1:
                with ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn")) as ex:
                    for done, (cnt, _) in enumerate(ex.map(_render_chunk, jobs), 1):
                        print(f"chunk {done}/{len(jobs)} done ({(time.time() - t_start) / 60:.1f} min)", flush=True)
            else:
                for j in jobs:
                    _render_chunk(j)
        except Exception as e:
            print("parallel render problem, finishing the missing frames one by one:", repr(e))
        for a, b in _missing_ranges(fdir, frames):      # safety net: draw anything that is still missing
            _render_chunk((html, scale, fps, str(fdir), a, b))
    if _missing_ranges(fdir, frames):
        raise RuntimeError("some frames could not be rendered")
    print(f"frames ready in {(time.time() - t_start) / 60:.1f} min", flush=True)

    # 3) join frames + audio (BT.709, H.264)
    vf = "scale=in_color_matrix=bt601:in_range=pc:out_color_matrix=bt709:out_range=tv,format=yuv420p"
    run(["ffmpeg", "-y", "-framerate", str(fps), "-i", str(fdir / "%05d.jpg"), "-i", str(audio), "-vf", vf,
         "-c:v", "libx264", "-preset", CFG.get("encode_preset", "faster"), "-crf", "17" if scale > 1 else "18",
         "-profile:v", "high", "-level", "5.1" if scale > 1 else "4.2", "-pix_fmt", "yuv420p",
         "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
         "-r", str(fps), "-g", str(fps * 2), "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
         "-shortest", "-movflags", "+faststart", str(out)])
    shutil.rmtree(fdir, ignore_errors=True)
    print(f"render + encode finished in {(time.time() - t_start) / 60:.1f} min")


# ================================================================ 5. SOUND DESIGN + MASTERING
SND = {  # synthesized with FFmpeg only: no downloads, no copyright issues
    "tick": ("sine=f=2400:d=0.03:r=44100", "afade=t=out:st=0.01:d=0.02,volume=3"),
    "click": ("sine=f=900:d=0.06:r=44100", "afade=t=out:st=0.02:d=0.04,volume=4"),
    "pop": ("sine=f=520:d=0.12:r=44100", "afade=t=out:st=0.02:d=0.1,volume=4"),
    "ding": ("sine=f=1318:d=0.9:r=44100", "afade=t=out:st=0.05:d=0.85,volume=3.5"),
    "whoosh": ("anoisesrc=d=0.6:c=pink:a=0.5:r=44100",
               "highpass=f=400,lowpass=f=5000,afade=t=in:d=0.25,afade=t=out:st=0.25:d=0.35,volume=0.7"),
    "riser": ("anoisesrc=d=1.6:c=white:a=0.4:r=44100",
              "highpass=f=800,afade=t=in:d=1.4,afade=t=out:st=1.4:d=0.2,volume=0.5"),
}


def make_sfx(events, total, out):
    cmd, chains = ["ffmpeg", "-y"], []
    for i, (t, kind, vol) in enumerate(events):
        src, flt = SND[kind]
        cmd += ["-f", "lavfi", "-i", src]
        chains.append(f"[{i}:a]{flt},volume={vol},aresample=44100,adelay={max(0, int(t * 1000))}:all=1[a{i}]")
    labels = "".join(f"[a{i}]" for i in range(len(events)))
    chains.append(f"{labels}amix=inputs={len(events)}:normalize=0:duration=longest,"
                  f"apad=whole_dur={total:.3f},atrim=0:{total:.3f}[o]")
    run(cmd + ["-filter_complex", ";".join(chains), "-map", "[o]", "-ar", "44100", "-ac", "2", str(out)])


def make_music(total, out):
    """Soft ambient pad + gentle pulse, generated from sine waves."""
    notes = [(110, 2.0, 0), (164.81, 1.4, 0.4), (220, 1.2, 0.5), (277.18, 1.0, 0.4), (329.63, 0.8, 0.5)]
    cmd, ch = ["ffmpeg", "-y"], []
    for i, (f, v, tr) in enumerate(notes):
        cmd += ["-f", "lavfi", "-i", f"sine=f={f}:d={total:.2f}:r=44100"]
        trem = f"tremolo=f={0.2 + i * 0.07:.2f}:d={tr}," if tr else ""
        ch.append(f"[{i}:a]{trem}volume={v}[m{i}]")
    cmd += ["-f", "lavfi", "-i", f"sine=f=55:d={total:.2f}:r=44100"]
    ch.append(f"[{len(notes)}:a]tremolo=f=2:d=0.9,volume=3[m{len(notes)}]")
    n = len(notes) + 1
    ch.append("".join(f"[m{i}]" for i in range(n)) +
              f"amix=inputs={n}:normalize=0,lowpass=f=1500,afade=t=in:d=1.2,"
              f"afade=t=out:st={max(0, total - 1.5):.2f}:d=1.5[o]")
    run(cmd + ["-filter_complex", ";".join(ch), "-map", "[o]", "-ar", "44100", "-ac", "2", str(out)])


def build_audio(voice, timing, inputs, total):
    S = timing
    ev = [(S[1]["start"] - 1.0, "riser", 0.7), (S[1]["start"] - 0.5, "whoosh", 0.7),
          (S[2]["start"] - 0.35, "whoosh", 0.6), (S[3]["start"] - 0.35, "whoosh", 0.6),
          (S[4]["start"] - 0.6, "whoosh", 0.7)]
    ev += [(S[0]["start"] + 0.1, "pop", 0.5), (S[0]["start"] + 0.5, "pop", 0.4)]
    ps = S[1]["start"]                                   # purpose graphic beats
    ev += [(ps + 0.45, "pop", 0.5), (ps + 1.0, "pop", 0.4), (ps + 2.3, "pop", 0.4), (ps + 3.3, "ding", 0.4)]
    ds = S[2]["start"]
    for i, inp in enumerate(inputs):
        t0 = 0.7 + i * 1.3
        ev.append((ds + t0, "pop", 0.4))
        ev += [(ds + t0 + 0.4 + k / 10, "tick", 0.35) for k in range(min(len(str(inp["value"])), 14))]
    tb = 0.7 + len(inputs) * 1.3
    ev += [(ds + tb, "pop", 0.5), (ds + tb + 0.9, "click", 0.8)]
    rs = S[3]["start"]
    ev += [(rs + 0.1, "pop", 0.5), (rs + 0.7, "riser", 0.5), (rs + 2.3, "ding", 0.7)]
    cs = S[4]["start"]
    ev += [(cs + 0.8, "ding", 0.4), (cs + 1.0, "pop", 0.4)]
    ev += [(cs + 1.3 + k / 14, "tick", 0.3) for k in range(min(len(CFG["site_url"]), 24))]   # typing the website
    ev += [(cs + 2.9, "pop", 0.5), (cs + 3.7, "click", 0.8), (cs + 3.75, "ding", 0.5)]

    extra, parts = [], ["[0:a]volume=1.0[v]"]
    cmd = ["ffmpeg", "-y", "-i", str(voice)]
    if CFG.get("sfx", True):
        make_sfx(ev, total, WORK / "sfx.wav")
        cmd += ["-i", str(WORK / "sfx.wav")]
        parts.append(f"[{len(extra) + 1}:a]volume=0.8[s]")
        extra.append("[s]")
    if CFG.get("music", True):
        make_music(total, WORK / "music.wav")
        cmd += ["-i", str(WORK / "music.wav")]
        parts.append(f"[{len(extra) + 1}:a]volume=0.12[m]")
        extra.append("[m]")
    mix = WORK / "mix.wav"
    master = "alimiter=limit=0.95,loudnorm=I=-14:TP=-1.5:LRA=11"
    if extra:
        parts.append(f"[v]{''.join(extra)}amix=inputs={len(extra) + 1}:normalize=0:duration=first,{master}[o]")
    else:
        parts = [f"[0:a]{master}[o]"]
    run(cmd + ["-filter_complex", ";".join(parts), "-map", "[o]", "-ar", "44100", "-ac", "2", str(mix)])
    return mix


# ================================================================ 6. CHECK
def qa_video(path, width, height):
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]))
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = [s for s in info["streams"] if s["codec_type"] == "audio"]
    issues, dur = [], float(info["format"]["duration"])
    if (v["width"], v["height"]) != (width, height):
        issues.append(f"resolution is {v['width']}x{v['height']}, expected {width}x{height}")
    if not 12 <= dur <= 40:
        issues.append(f"duration {dur:.1f}s is outside 12-40s")
    mean = None
    if not audio:
        issues.append("no audio track")
    else:
        err = subprocess.run(["ffmpeg", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"],
                             capture_output=True, text=True).stderr
        m = re.search(r"mean_volume: (-?[\d.]+) dB", err)
        mean = float(m.group(1)) if m else None
        if mean is not None and mean < -35:
            issues.append(f"audio is too quiet (mean {mean} dB)")
    return {"resolution": f"{v['width']}x{v['height']}", "seconds": round(dur, 1),
            "size_mb": round(Path(path).stat().st_size / 1e6, 1), "mean_volume_db": mean, "issues": issues}


# ================================================================ 7. DELIVER
def deliver(brief, video, caption, report, preview):
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not tok or not chat:
        print("Telegram not configured; download the ad from the Actions artifact.")
        return
    base = f"https://api.telegram.org/bot{tok}"
    send = video if Path(video).stat().st_size <= 49e6 else preview     # Telegram bots accept up to 50 MB
    title = f"{brief['row']['name']} ({brief['lang']}, {brief['angle'][0]})"
    if send == preview and video != preview:
        title += " - 1080p preview, the 4K file is in the GitHub artifact"
    with open(send, "rb") as f:
        requests.post(f"{base}/sendVideo", data={"chat_id": chat, "caption": title[:900]},
                      files={"video": f}, timeout=600).raise_for_status()
    problems = report["script_issues"] + report["video_qa"]["issues"] + report["notes"]
    qa = "QA passed" if not problems else "REVIEW BEFORE POSTING:\n- " + "\n- ".join(problems)
    stats = (f"{report['video_qa']['resolution']} | {report['video_qa']['seconds']}s | "
             f"voice: {report['voice']} | made in {sum(report['seconds_per_step'].values()) / 60:.1f} min")
    tm = report.get("creative_team") or {}
    team_line = (f"\nTeam picked '{tm['winner']}' (judge: {tm.get('judge', 'n/a')}, scores: {tm.get('scores', '-')})"
                 if tm.get("winner") else "")
    requests.post(f"{base}/sendMessage", data={"chat_id": chat, "text": f"{caption}\n\n---\n{qa}\n{stats}{team_line}"[:4000]},
                  timeout=60)


# ================================================================ MAIN
def main():
    brief = plan_brief()
    n, row, lang = brief["n"], brief["row"], brief["lang"]
    print(f"AD BRIEF #{n}: {row['name']} | {lang} | angle: {brief['angle'][0]} | quality: {QUALITY}")
    OUT.mkdir(exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    notes = []

    # ---- creative team first; the single-writer retry loop is the safety net
    d, issues, feedback, team = None, [], [], {}
    if CFG.get("creative_team", True):
        try:
            d, team = creative_team(brief)
        except Exception as e:
            print("creative team did not produce a script, using the single-writer loop:", str(e)[:150])
            notes.append("creative team skipped; single writer used")
            d = None
    if d is None:
        for attempt in range(1, 4):
            try:
                cand = write_script(brief, feedback)
                problems = qa_script(cand, brief)
            except Exception as e:
                cand, problems = None, [f"script error: {e}"]
            print(f"script attempt {attempt}: {'approved' if not problems else problems}")
            if cand is not None:
                d, issues = cand, problems
            if not problems:
                break
            feedback = problems
    if d is None or any(i.startswith("missing") or i.startswith("inputs must") for i in issues):
        raise RuntimeError(f"could not get a usable script: {issues}")
    if any("(numbers)" in i for i in issues) and apply_example(d, row):
        notes.append("AI numbers did not match your example, so the verified example numbers were used")
        issues = [i for i in issues if "(numbers)" not in i]
    if not example_parts(row):
        notes.append("no example in calculators.csv: check the on-screen numbers before posting")

    # ---- voice-over, scene by scene
    inputs = d["inputs"][:4]
    plan = [(d["hook_narration"], 3.4),
            (d["purpose_narration"], 5.6),
            (d["demo_narration"], 1.4 + 1.3 * len(inputs) + 0.9),
            (d["result_narration"], 4.4),
            (d["cta_narration"], 5.4)]
    lap("script")
    with ThreadPoolExecutor(max_workers=len(plan)) as ex:      # five voice clips at the same time
        cv, nv = pick_voices(lang, row.get("persona"))
        voices = list(ex.map(lambda it: synth_voice(it[1][0], lang, WORK / f"a{it[0]}.mp3",
                                                    [cv, nv] if it[0] == 0 else [nv, cv]), enumerate(plan)))
    voice_used = f"{voices[0]} (character) / {voices[-1]} (narrator)"
    timing, wavs, t0 = [], [], 0.0
    for i, (text, min_dur) in enumerate(plan):
        raw, vwav, wav = WORK / f"a{i}.mp3", WORK / f"v{i}.wav", WORK / f"a{i}.wav"
        run(["ffmpeg", "-y", "-i", str(raw), "-af", VOICE_FX, "-ar", "44100", "-ac", "2", str(vwav)])
        dur = max(duration(vwav) + 0.7, min_dur)
        run(["ffmpeg", "-y", "-i", str(vwav), "-af", f"apad=whole_dur={dur:.3f}", "-ar", "44100", "-ac", "2", str(wav)])
        timing.append({"start": round(t0, 3), "dur": round(dur, 3)})
        wavs.append(wav)
        t0 += dur
    (WORK / "list.txt").write_text("".join(f"file '{w.name}'\n" for w in wavs))
    voice_track = WORK / "audio.wav"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(WORK / "list.txt"), "-c", "copy", str(voice_track)])

    lap("voice")
    # ---- sound design + loudness mastering
    audio = voice_track
    try:
        audio = build_audio(voice_track, timing, inputs, t0)
    except Exception as e:
        notes.append(f"sound design failed, voice only: {e}")
        print(notes[-1])
    lap("sound")

    en = d.get("english_subtitles")
    data = {
        "story": story_look(row), "reaction": (row.get("reaction") or "🎉").strip(),
        "dpr": SCALE, "cat": (row.get("category") or "math").strip().lower(),
        "narr_en": [str(x) for x in en[:5]] if isinstance(en, list) and len(en) >= 5 and lang != "english" else None,
        "site_tag": CFG.get("site_tagline", ""),
        "purpose_text": d["purpose_text"], "formula": (row.get("formula") or "").strip(),
        "visual": (row.get("visual") or "formula").strip(),
        "rtl": lang == "urdu", "colors": CFG["colors"], "emoji": row.get("emoji") or "🧮",
        "calc_name": row["name"], "hook_text": d["hook_text"], "inputs": inputs,
        "result_label": d["result_label"], "result_value": str(d["result_value"]),
        "narr": [t for t, _ in plan], "calc_label": CFG["calculate_label"][lang],
        "cta": CFG["cta"][lang], "tagline": CFG["tagline"][lang],
        "link_bio": CFG.get("link_in_bio", {}).get(lang, "Link in bio"),
        "site_name": CFG["site_name"], "site_url": CFG["site_url"],
        "scenes": timing, "total": round(t0, 3),
    }

    # ---- render (4K, automatic 1080p fallback if the machine is too slow)
    final = OUT / ("ad_4k.mp4" if SCALE > 1 else "ad_1080p.mp4")
    scale = SCALE
    try:
        render_video(data, audio, final, scale)
    except SlowRender as e:
        notes.append(f"4K was too slow on this machine ({e}); rendered in 1080p instead")
        print(notes[-1])
        scale, data["dpr"] = 1, 1
        final = OUT / "ad_1080p.mp4"
        render_video(data, audio, final, 1)
    W, H = 1080 * scale, 1920 * scale
    lap("render+encode")

    preview = final
    if scale > 1:
        preview = OUT / "ad_1080p.mp4"
        run(["ffmpeg", "-y", "-i", str(final), "-vf", "scale=1080:1920:flags=lanczos", "-c:v", "libx264",
             "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "copy",
             "-movflags", "+faststart", str(preview)])

    # ---- final check, caption, report
    vqa = qa_video(final, W, H)
    caption = f"{d['caption']}\n\n🔗 {row.get('url') or CFG['site_url']}\n\n{' '.join(d['hashtags'])}"
    (OUT / "caption.txt").write_text(caption, encoding="utf-8")
    report = {"calculator": row["name"], "language": lang, "angle": brief["angle"][0], "voice": voice_used,
              "quality": f"{W}x{H}", "script_issues": issues, "notes": notes, "video_qa": vqa,
              "story": {"seed": row.get("story", ""), "format": row.get("format", ""), "look": story_look(row)},
              "seconds_per_step": TIMES,
              "creative_team": team, "learning": {k: v for k, v in brief["learn"].items() if k != "hooks"}}
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))

    if not brief["test"]:
        with open(LOG, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([datetime.date.today(), n, lang, row["name"], brief["angle"][0], d["hook_text"]])
    if not os.getenv("DRY_RUN"):
        deliver(brief, final, caption, report, preview)
    print("Done:", final)


if __name__ == "__main__":
    main()
