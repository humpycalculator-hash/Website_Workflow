"""Daily animated promo Reel for the calculators on your website.

Run:  python main.py
Needs: config.json and calculators.csv next to this file.
Flow:  next calculator -> Gemini writes promo script -> voiceover (4 scenes)
       -> Chromium renders the animation frame by frame -> FFmpeg makes MP4
       -> sent to your Telegram (and saved as a GitHub artifact).
"""
import asyncio
import csv
import datetime
import json
import os
import subprocess
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
WORK = OUT / "work"
LOG = ROOT / "posts_log.csv"
CFG = json.load(open(ROOT / "config.json", encoding="utf-8"))

LANGS = {
    "hindi": {"label": "Hindi, written in Devanagari script", "voice": "hi-IN-SwaraNeural", "gtts": "hi"},
    "urdu": {"label": "Urdu, written in Urdu (Perso-Arabic) script", "voice": "ur-PK-UzmaNeural", "gtts": "ur"},
    "english": {"label": "English", "voice": "en-US-AriaNeural", "gtts": "en"},
}


def run(cmd):
    try:
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    except subprocess.CalledProcessError as e:
        print(e.stderr[-2000:])
        raise


# ---------------------------------------------------------------- 1. pick
def pick():
    rows = [r for r in csv.DictReader(open(ROOT / "calculators.csv", encoding="utf-8-sig")) if r.get("name")]
    if not LOG.exists():
        LOG.write_text("date,index,language,calculator,title\n", encoding="utf-8")
    done = sum(1 for _ in open(LOG, encoding="utf-8")) - 1
    n = int(os.getenv("FORCE_INDEX") or done)
    langs = CFG["languages"]
    lang = os.getenv("FORCE_LANG") or langs[(n + n // len(rows)) % len(langs)]
    return n, rows[n % len(rows)], lang


# ---------------------------------------------------------------- 2. script
def write_script(row, lang):
    given_in = (row.get("example_inputs") or "").strip()
    given_out = (row.get("example_result") or "").strip()
    if given_in and given_out:
        example = (f"Use EXACTLY this example (translate the labels only, keep the numbers):\n"
                   f"inputs: {given_in}\nresult: {given_out}")
    else:
        example = ("Invent a simple, realistic example with 2-3 inputs and easy round numbers. "
                   "Calculate the result very carefully and double-check the arithmetic.")
    en_field = ('\n "english_subtitles": ["4 short English lines, one per scene, translating the four narrations"],'
                if lang != "english" and CFG.get("bilingual", True) else "")
    prompt = f"""You write short promo scripts for an animated vertical video (Instagram Reel, about 25 seconds) that promotes one free online calculator.
Website: {CFG['site_name']}
Calculator: {row['name']}  (category: {row.get('category', '')})
What it does: {row.get('description', '')}
Language for ALL text and narration: {LANGS[lang]['label']}. Natural, friendly spoken style. Digits stay as 0-9.
{example}
Rules: no fake claims, no "number one", no guarantees, no testimonials. Mention the website name once, in the last scene.
The site shows the formula and a step-by-step solution for every answer, and nothing you type leaves the browser: you may mention one of these, never invent other features.
For health and finance calculators call results an estimate and never give medical or financial advice.
Return ONLY JSON in this shape:
{{"hook_text": "max 9 words, a relatable problem or question shown on screen",
 "hook_narration": "8-14 words, spoken",
 "demo_narration": "15-25 words, says what the user types in",
 "inputs": [{{"label": "short label", "value": "value with unit"}}],
 "result_label": "short label",
 "result_value": "the result, e.g. 10,138 or 22.9",
 "result_narration": "15-25 words, says the instant result",
 "cta_narration": "10-18 words, invites viewers to try it free on the website, link in bio",
 "caption": "engaging Instagram caption, ends with a question",{en_field}
 "hashtags": ["#..."]}}
Use at most 3 inputs. 10-14 hashtags."""
    # Tries current free-tier models in order; if one is retired (404) it moves to the next.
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
        print("script written by", model)
        return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    last.raise_for_status()


# ---------------------------------------------------------------- 3. voice
def tts(text, lang, path):
    try:
        import edge_tts
        asyncio.run(edge_tts.Communicate(text, LANGS[lang]["voice"]).save(str(path)))
    except Exception as e:  # cloud IPs are sometimes blocked -> fallback
        print("edge-tts failed, using gTTS:", e)
        from gtts import gTTS
        gTTS(text, lang=LANGS[lang]["gtts"]).save(str(path))


def duration(path):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                      "-of", "csv=p=0", str(path)]).strip())


# ---------------------------------------------------------------- 4. render
HTML = r"""<!doctype html><html><head><meta charset="utf-8"><style>
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:1080px;height:1920px;overflow:hidden;background:#000}
body{font-family:'Noto Sans','Noto Sans Devanagari','Noto Naskh Arabic','Noto Color Emoji',sans-serif;color:#fff;position:relative}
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
.rcard{padding:36px 56px;border-radius:56px;background:#fff;color:#151a3a;border:8px solid #151a3a;box-shadow:14px 14px 0 #151a3a;display:flex;flex-direction:column;align-items:center;gap:8px;max-width:940px}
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

function room(mood,pre,C){
  const st=mood=='stress',skin='#f6c8a0',hair='#2d1b14',pants='#2b3a67',couch=C.acc2,shirt=C.acc;
  const dk=mix(couch,0.28,'k'),lt=mix(couch,0.2,'w');
  let s=`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 1920" width="1080" height="1920"><defs>
<linearGradient id="${pre}wl" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${C.bg2}"/><stop offset="1" stop-color="${C.bg1}"/></linearGradient>
<radialGradient id="${pre}lg"><stop offset="0" stop-color="#fff3b0" stop-opacity=".5"/><stop offset="1" stop-color="#fff3b0" stop-opacity="0"/></radialGradient></defs>
<g id="${pre}zg"><rect width="1080" height="1920" fill="url(#${pre}wl)"/>
<rect y="1290" width="1080" height="630" fill="#000" opacity=".28"/>
<circle cx="960" cy="800" r="330" fill="url(#${pre}lg)"/>
<g transform="translate(80 470)"><rect width="250" height="300" rx="26" fill="#9be7ff" ${SW}/><path d="M125 0V300M0 150H250" stroke="${INK}" stroke-width="8"/><circle cx="190" cy="72" r="28" fill="#fff6a8"/></g>
<g transform="translate(750 470)"><rect width="190" height="240" rx="18" fill="#fff" ${SW}/><text x="95" y="165" font-size="140" font-weight="800" text-anchor="middle" fill="${C.acc2}">π</text></g>
<rect x="985" y="800" width="12" height="500" fill="${INK}"/><path d="M935 705H1045L1022 802H958Z" fill="#ffd166" ${SW}/>
<ellipse cx="540" cy="1405" rx="430" ry="46" fill="#000" opacity=".25"/>
<rect x="200" y="880" width="680" height="330" rx="90" fill="${couch}" ${SW}/>
<rect x="130" y="1010" width="170" height="300" rx="60" fill="${dk}" ${SW}/><rect x="780" y="1010" width="170" height="300" rx="60" fill="${dk}" ${SW}/>
<rect x="230" y="1190" width="620" height="125" rx="42" fill="${lt}" ${SW}/>
<rect x="165" y="1306" width="28" height="42" fill="${INK}"/><rect x="887" y="1306" width="28" height="42" fill="${INK}"/>
<rect x="498" y="900" width="84" height="60" fill="${skin}" ${SW5}/>
<rect x="400" y="1165" width="280" height="72" rx="36" fill="${pants}" ${SW}/>
<rect x="408" y="1215" width="70" height="158" rx="32" fill="${pants}" ${SW}/><rect x="602" y="1215" width="70" height="158" rx="32" fill="${pants}" ${SW}/>
<ellipse cx="443" cy="1388" rx="62" ry="26" fill="#fff" ${SW}/><ellipse cx="637" cy="1388" rx="62" ry="26" fill="#fff" ${SW}/>
<rect x="385" y="915" width="310" height="285" rx="70" fill="${shirt}" ${SW}/>
<path d="M415 975Q335 1085 470 1118" fill="none" stroke="${INK}" stroke-width="74" stroke-linecap="round"/><path d="M415 975Q335 1085 470 1118" fill="none" stroke="${shirt}" stroke-width="58" stroke-linecap="round"/>
<path d="M665 975Q745 1085 610 1118" fill="none" stroke="${INK}" stroke-width="74" stroke-linecap="round"/><path d="M665 975Q745 1085 610 1118" fill="none" stroke="${shirt}" stroke-width="58" stroke-linecap="round"/>
<rect x="480" y="1035" width="120" height="190" rx="24" fill="${INK}"/><rect x="490" y="1048" width="100" height="164" rx="14" fill="#e8ecff"/>`;
  s+= st? `<text x="540" y="1170" font-size="120" font-weight="800" text-anchor="middle" fill="#ff4d6d">?</text>`
        : `<path d="M508 1132L532 1160L576 1098" fill="none" stroke="#22c55e" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/>`;
  s+=`<circle cx="478" cy="1122" r="34" fill="${skin}" ${SW5}/><circle cx="602" cy="1122" r="34" fill="${skin}" ${SW5}/>
<g id="${pre}hg"><circle cx="410" cy="812" r="26" fill="${skin}" ${SW5}/><circle cx="670" cy="812" r="26" fill="${skin}" ${SW5}/>
<circle cx="540" cy="800" r="130" fill="${skin}" ${SW}/>
<path d="M408 800C398 690 470 660 540 662C610 660 682 690 672 800C650 735 600 712 540 712C480 712 430 735 408 800Z" fill="${hair}" ${SW}/>`;
  if(!st) s+=`<ellipse cx="450" cy="862" rx="24" ry="15" fill="#ff8fab" opacity=".65"/><ellipse cx="630" cy="862" rx="24" ry="15" fill="#ff8fab" opacity=".65"/>`;
  [488,592].forEach((cx,i)=>{const id=i?'eR':'eL';
    s+=`<g id="${pre}${id}"><ellipse cx="${cx}" cy="805" rx="32" ry="36" fill="#fff" ${SW5}/><circle cx="${cx}" cy="811" r="19" fill="#5b3a1e"/><circle cx="${cx}" cy="811" r="19" fill="none" stroke="#3b2412" stroke-width="2"/><circle cx="${cx}" cy="811" r="9" fill="#0a0a0a"/><circle cx="${cx-6}" cy="804" r="5" fill="#fff"/></g>`});
  s+= st? `<path d="M448 762L512 742M632 762L568 742" ${SW} fill="none"/><path d="M500 887Q540 852 580 887" fill="none" ${SW}/>`
        : `<path d="M448 752Q480 728 514 748M632 752Q600 728 566 748" ${SW} fill="none"/><path d="M495 862Q540 938 585 862Z" fill="#7a1f2b" ${SW}/><path d="M505 866Q540 884 575 866L572 878Q540 896 508 878Z" fill="#fff"/>`;
  s+=`<path d="M535 832Q540 846 549 834" fill="none" ${SW5}/>`;
  if(st) s+=`<g id="${pre}sw"><path d="M676 715Q706 757 676 779Q646 757 676 715Z" fill="#8fe3ff" ${SW5}/></g>`;
  s+=`</g>`;
  for(let i=0;i<3;i++){
    s+= st? `<text id="${pre}f${i}" font-size="96" font-weight="800" text-anchor="middle" fill="#fff" stroke="${INK}" stroke-width="6" paint-order="stroke">?</text>`
          : `<path id="${pre}f${i}" d="M0 -30L9 -9L32 -9L14 5L20 28L0 15L-20 28L-14 5L-32 -9L-9 -9Z" fill="#ffd166" ${SW5}/>`;
  }
  return s+'</g></svg>';
}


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
const stage=$('stage'),prog=$('prog'),wipe=$('wipe'),grain=$('grain'),cf=$('cvf').getContext('2d');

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
function charRefs(o,pre){Object.assign(o,{zg:$(pre+'zg'),head:$(pre+'hg'),sw:$(pre+'sw'),eyes:[$(pre+'eL'),$(pre+'eR')],fl:[0,1,2].map(i=>$(pre+'f'+i))})}

// ===== scene 1: the problem (character on the couch) =====
let o=mkScene(1);
o.art.innerHTML=room('stress','a',C);charRefs(o,'a');
o.c.className='topbox';
const hk=h('div','hook');
const words=D.hook_text.split(/\s+/).filter(Boolean);
words.forEach((w,i)=>{const sp=a(h('span','w',w),0.25+i*0.12,'word');if(i==words.length-1)sp.style.color=C.acc;hk.appendChild(sp)});
o.c.appendChild(hk);subtitle(o,0);

// ===== scene 2: inside the eye -> themed world + calculator demo =====
o=mkScene(2);
o.art.innerHTML=world(D.cat,'b',C);
o.props=SLOTS.map((_,i)=>$('bp'+i));o.clouds=[0,1,2].map(i=>$('bc'+i));
const card=a(h('div','card'),0.0,'fade');card.dataset.float=1;
const head=a(h('div','chead'),0.15,'up');head.append(h('span','ce',D.emoji),h('span','cn',D.calc_name));card.appendChild(head);
D.inputs.forEach((inp,i)=>{const t0=0.7+i*1.3;const f=a(h('div','field'),t0,'up');
  const v=h('div','val typed');v.dataset.text=inp.value;v.dataset.start=t0+0.4;v.dataset.speed=10;
  f.append(h('div','lab',inp.label),v);card.appendChild(f)});
const tb=0.7+D.inputs.length*1.3;
const btnWrap=mkBtn(D.calc_label,'',tb,tb+0.9,true);card.appendChild(btnWrap);
o.c.appendChild(card);subtitle(o,1);

// ===== scene 3: the result =====
o=mkScene(3);
o.art.innerHTML=world(D.cat,'r',C);
o.props=SLOTS.map((_,i)=>$('rp'+i));o.clouds=[0,1,2].map(i=>$('rc'+i));
o.rays=h('div','rays');o.art.appendChild(o.rays);
const m=String(D.result_value).match(/^([^\d\-]*)(-?[\d,]*\.?\d+)(.*)$/);
const num=h('div','num');
if(m&&!/^\//.test(m[3])){num.classList.add('count');num.dataset.pre=m[1];num.dataset.suf=m[3];
  num.dataset.to=parseFloat(m[2].replace(/,/g,''));num.dataset.dec=(m[2].split('.')[1]||'').length;
  num.dataset.start=0.7;num.dataset.dur=1.6;num.textContent=m[1]+'0'+m[3]}else{num.textContent=D.result_value}
const rc=a(h('div','rcard'),0.35,'pop');rc.append(h('div','rl',D.result_label),num,h('div','rn',D.calc_name));
o.c.append(a(h('div','okc','✓'),0.1,'pop'),rc);subtitle(o,2);

// ===== scene 4: pull out of the eye -> happy ending + call to action =====
o=mkScene(2);
o.art.innerHTML=room('happy','d',C);charRefs(o,'d');
o.c.className='topbox';
const ctaWrap=mkBtn(D.cta,'big2',1.1,2.2,false);ctaWrap.dataset.pulse=2.5;
o.c.append(a(h('div','brand',D.site_name),0.7,'up'),a(h('div','tag',D.site_tag),0.9,'fade'),ctaWrap,a(h('div','url',D.site_url),1.5,'up'));
subtitle(o,3);

// ===== timeline =====
const SC=D.scenes;
const ZPRE=0.9,ZLEN=1.25,E=[592,811],PR=9,KMAX=150;
const T1=SC[1].start-ZPRE,T3=SC[3].start-0.05;
const kIn=t=>Math.exp(Math.log(KMAX)*Math.pow(clamp((t-T1)/ZLEN),1.8));
const kOut=t=>Math.exp(Math.log(KMAX)*(1-easeOut(clamp((t-T3)/1.0))));
function setZoom(o,k){o.zg.setAttribute('transform',`translate(${E[0]} ${E[1]}) scale(${k}) translate(${-E[0]} ${-E[1]})`)}
function charLife(o,t,k){
  const calm=1-clamp((k-1)/0.5);
  o.head.setAttribute('transform',`translate(0 ${Math.sin(t*2.2)*4*calm})`);
  const ph=t%2.6,op=ph>2.45?1-Math.sin((ph-2.45)/0.15*Math.PI)*0.9:1,v=1-(1-op)*calm;
  o.eyes.forEach((e,i)=>{const cx=i?592:488;e.setAttribute('transform',`translate(${cx} 805) scale(1 ${v}) translate(${-cx} -805)`)});
  if(o.sw)o.sw.setAttribute('transform',`translate(0 ${Math.sin(t*3)*7})`);
  const P=[[420,650],[700,620],[560,560]];
  o.fl.forEach((f,i)=>{f.setAttribute('transform',`translate(${P[i][0]} ${P[i][1]+Math.sin(t*2+i*2)*14}) rotate(${Math.sin(t*1.5+i)*12})`)});
}
function updProps(o,t,local){
  (o.props||[]).forEach((g,i)=>{if(!g)return;const p=clamp((local+0.8-i*0.12)/0.55),s=Math.max(0,easeBack(p)*SLOTS[i][2]);
    g.setAttribute('transform',`translate(${SLOTS[i][0]} ${SLOTS[i][1]+Math.sin(t*1.6+i*1.3)*14}) rotate(${Math.sin(t*1.1+i)*7}) scale(${s})`)});
  (o.clouds||[]).forEach((g,i)=>{if(g)g.setAttribute('transform',`translate(${((t*(18+i*9)+i*420)%1500)-210} ${420+i*330})`)});
}
function visible(i,t){
  if(i==0)return {on:t<SC[1].start+0.45,op:1,clip:'none'};
  if(i==1){const r=PR*kIn(t);return {on:t>=T1&&t<SC[2].start+0.12,op:clamp((SC[2].start+0.12-t)/0.24),
    clip:r<1300?`circle(${r}px at ${E[0]}px ${E[1]}px)`:'none'}}
  if(i==2){const p=clamp((t-(SC[3].start-0.55))/0.6),r=1700*(1-easeIO(p));
    return {on:t>=SC[2].start-0.12&&t<SC[3].start+0.06,op:clamp((t-(SC[2].start-0.12))/0.24),clip:p>0?`circle(${r}px at ${E[0]}px ${E[1]}px)`:'none'}}
  return {on:t>=SC[3].start-0.55,op:1,clip:'none'}}

// ===== bursts: confetti + shockwave + camera shake =====
const COLS=[C.acc,C.acc2,'#ffd166','#ff5d8f','#ffffff'];
const bursts=[
 {t0:SC[1].start+tb+0.9,el:btnWrap,n:26,life:0.9,sp:700,shake:6,ring:false},
 {t0:SC[2].start+2.3,pos:[540,790],n:80,life:1.8,sp:1100,shake:16,ring:true},
 {t0:SC[3].start+1.2,el:ctaWrap,n:60,life:1.6,sp:1000,shake:8,ring:true}];
function drawBurst(ctx,b,t){
  const e=t-b.t0;if(e<0||e>b.life)return;
  if(!b.pos){const r=b.el.getBoundingClientRect();b.pos=[r.left+r.width/2,r.top+r.height/2]}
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
  const bT=SC[2].start;   // light-sweep wipe + glitch between demo and result
  stage.style.textShadow=Math.abs(t-bT)<0.14?'9px 0 rgba(255,0,90,.85),-9px 0 rgba(0,220,255,.85)':'none';
  const wp=(t-(bT-0.3))/0.6;
  wipe.style.transform=`translateX(${(wp>0&&wp<1)?-2600+5200*wp:-4000}px) skewX(-8deg)`;wipe.style.opacity=(wp>0&&wp<1)?1:0;

  scenes.forEach((o,i)=>{
    const S=SC[i],local=t-S.start,v=visible(i,t),el=o.el;
    el.style.opacity=v.on?v.op:0;
    if(!v.on)return;
    el.style.clipPath=v.clip;
    updSyms(o,t);
    if(i==0){const k=kIn(t);setZoom(o,k);charLife(o,t,k);o.ui.style.opacity=1-clamp((t-T1)/0.3)}
    if(i==3){const k=kOut(t);setZoom(o,k);charLife(o,t,k)}
    if(i==1||i==2){updProps(o,t,local);o.c.style.transform=`scale(${1+0.04*clamp(local/S.dur)}) rotate(${Math.sin(t*0.5)*0.4}deg)`}
    if(i==2)o.rays.style.transform=`rotate(${t*14}deg)`;
    if(i==1){const p=clamp((local+ZPRE)/ZLEN);o.art.style.transform=`scale(${1+0.35*(1-easeOut(p))})`}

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


def render_video(data, audio, out):
    from playwright.sync_api import sync_playwright
    fps = int(CFG.get("fps", 30))
    frames = int(data["total"] * fps)
    html = HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(fps), "-i", "-",
         "-i", str(audio), "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(out)],
        stdin=subprocess.PIPE, stderr=open(WORK / "ffmpeg.log", "wb"))
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1920})
        page.set_content(html, wait_until="load")
        page.evaluate("document.fonts.ready.then(() => true)")
        for f in range(frames):
            page.evaluate("t => window.render(t)", f / fps)
            ff.stdin.write(page.screenshot(type="jpeg", quality=92))
            if f % 150 == 0:
                print(f"frame {f}/{frames}", flush=True)
        browser.close()
    ff.stdin.close()
    if ff.wait() != 0:
        print((WORK / "ffmpeg.log").read_text()[-2000:])
        raise RuntimeError("ffmpeg failed")


# ---------------------------------------------------------------- sound design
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
          (S[2]["start"] - 0.35, "whoosh", 0.6), (S[3]["start"] - 0.6, "whoosh", 0.7)]
    ev += [(S[0]["start"] + 0.1, "pop", 0.5), (S[0]["start"] + 0.5, "pop", 0.4)]
    ds = S[1]["start"]
    for i, inp in enumerate(inputs):
        t0 = 0.7 + i * 1.3
        ev.append((ds + t0, "pop", 0.4))
        ev += [(ds + t0 + 0.4 + k / 10, "tick", 0.35) for k in range(min(len(str(inp["value"])), 14))]
    tb = 0.7 + len(inputs) * 1.3
    ev += [(ds + tb, "pop", 0.5), (ds + tb + 0.9, "click", 0.8)]
    rs = S[2]["start"]
    ev += [(rs + 0.1, "pop", 0.5), (rs + 0.7, "riser", 0.5), (rs + 2.3, "ding", 0.7)]
    cs = S[3]["start"]
    ev += [(cs + 0.8, "ding", 0.4), (cs + 1.1, "pop", 0.5), (cs + 1.15, "ding", 0.5)]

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
    if not extra:
        return voice
    mix = WORK / "mix.wav"
    parts.append(f"[v]{''.join(extra)}amix=inputs={len(extra) + 1}:normalize=0:duration=first,alimiter=limit=0.95[o]")
    run(cmd + ["-filter_complex", ";".join(parts), "-map", "[o]", "-ar", "44100", "-ac", "2", str(mix)])
    return mix


# ---------------------------------------------------------------- main
def main():
    n, row, lang = pick()
    print(f"#{n}: {row['name']} [{lang}]")
    OUT.mkdir(exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)

    d = write_script(row, lang)
    inputs = d["inputs"][:3]
    plan = [(d["hook_narration"], 3.4),
            (d["demo_narration"], 1.4 + 1.3 * len(inputs) + 0.9),
            (d["result_narration"], 4.4),
            (d["cta_narration"], 4.8)]

    timing, wavs, t0 = [], [], 0.0
    for i, (text, min_dur) in enumerate(plan):
        mp3, wav = WORK / f"a{i}.mp3", WORK / f"a{i}.wav"
        tts(text, lang, mp3)
        dur = max(duration(mp3) + 0.7, min_dur)
        run(["ffmpeg", "-y", "-i", str(mp3), "-af", f"apad=whole_dur={dur:.3f}",
             "-ar", "44100", "-ac", "2", str(wav)])
        timing.append({"start": round(t0, 3), "dur": round(dur, 3)})
        wavs.append(wav)
        t0 += dur
    (WORK / "list.txt").write_text("".join(f"file '{w.name}'\n" for w in wavs))
    audio = WORK / "audio.wav"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(WORK / "list.txt"), "-c", "copy", str(audio)])

    en = d.get("english_subtitles")
    narr_en = [str(x) for x in en[:4]] if isinstance(en, list) and len(en) >= 4 and lang != "english" else None
    data = {
        "cat": (row.get("category") or "math").strip().lower(),
        "narr_en": narr_en,
        "site_tag": CFG.get("site_tagline", ""),
        "rtl": lang == "urdu", "colors": CFG["colors"], "emoji": row.get("emoji") or "🧮",
        "calc_name": row["name"], "hook_text": d["hook_text"], "inputs": inputs,
        "result_label": d["result_label"], "result_value": str(d["result_value"]),
        "narr": [t for t, _ in plan], "calc_label": CFG["calculate_label"][lang],
        "cta": CFG["cta"][lang], "tagline": CFG["tagline"][lang],
        "link_bio": CFG.get("link_in_bio", {}).get(lang, "Link in bio"),
        "site_name": CFG["site_name"], "site_url": CFG["site_url"],
        "scenes": timing, "total": round(t0, 3),
    }
    final = OUT / "final.mp4"
    try:
        audio = build_audio(audio, timing, inputs, t0)
    except Exception as e:  # never fail the video because of sound effects
        print("sound design failed, using voice only:", e)
    render_video(data, audio, final)

    caption = f"{d['caption']}\n\n🔗 {row.get('url') or CFG['site_url']}\n\n{' '.join(d['hashtags'])}"
    (OUT / "caption.txt").write_text(caption, encoding="utf-8")
    with open(LOG, "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow([datetime.date.today(), n, lang, row["name"], d["hook_text"]])
    send_telegram(final, f"{row['name']} ({lang})", caption)
    print("Done:", final)


def send_telegram(video, title, caption):
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not tok or not chat:
        print("Telegram not configured; download the video from the Actions artifact.")
        return
    base = f"https://api.telegram.org/bot{tok}"
    with open(video, "rb") as f:
        requests.post(f"{base}/sendVideo", data={"chat_id": chat, "caption": title[:900]},
                      files={"video": f}, timeout=300).raise_for_status()
    requests.post(f"{base}/sendMessage", data={"chat_id": chat, "text": caption[:4000]}, timeout=60)


if __name__ == "__main__":
    main()
