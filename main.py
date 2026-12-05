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
 "caption": "engaging Instagram caption, ends with a question",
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
#bg{position:absolute;inset:0;background:linear-gradient(160deg,var(--bg1),var(--bg2))}
#fx,#stage{position:absolute;inset:0;overflow:hidden}
.blob{position:absolute;border-radius:50%}
.sym{position:absolute;left:0;top:0;font-weight:800;font-size:96px;color:rgba(255,255,255,.09)}
.scene{position:absolute;inset:0;opacity:0}
.center{position:absolute;left:64px;right:64px;top:230px;bottom:580px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:44px;text-align:center}
.big{font-size:230px;line-height:1}
.hook{font-size:92px;font-weight:800;line-height:1.25}
.bar{width:280px;height:16px;border-radius:8px;background:linear-gradient(90deg,var(--acc),var(--acc2))}
.card{width:100%;padding:48px;border-radius:56px;background:rgba(255,255,255,.09);border:2px solid rgba(255,255,255,.2);display:flex;flex-direction:column;gap:30px}
.chead{display:flex;align-items:center;gap:24px;justify-content:center}
.ce{font-size:84px}.cn{font-size:56px;font-weight:800}
.field{text-align:start}
.lab{font-size:38px;opacity:.78;margin-bottom:10px}
.val{min-height:110px;padding:22px 36px;border-radius:26px;background:rgba(0,0,0,.38);border:2px solid rgba(255,255,255,.18);font-size:60px;font-weight:700;color:var(--acc)}
.btn{align-self:center;padding:30px 90px;border-radius:999px;font-size:56px;font-weight:800;color:#06121f;background:linear-gradient(90deg,var(--acc),var(--acc2))}
.okc{width:150px;height:150px;border-radius:50%;background:linear-gradient(135deg,var(--acc),var(--acc2));color:#06121f;font-size:100px;font-weight:800;display:flex;align-items:center;justify-content:center}
.rl{font-size:56px;opacity:.9;font-weight:700}
.num{font-size:210px;font-weight:800;color:var(--acc);direction:ltr;unicode-bidi:isolate;line-height:1.05}
.rn{font-size:48px;opacity:.75}
.brand{font-size:78px;font-weight:800;line-height:1.2}
.big2{font-size:70px;padding:36px 110px}
.url{font-size:56px;font-weight:700;padding:20px 54px;border-radius:999px;border:3px solid var(--acc);direction:ltr}
.tag{font-size:42px;opacity:.8}
.sub{position:absolute;left:56px;right:56px;top:1400px;text-align:center;font-size:48px;font-weight:700;line-height:1.4;padding:26px 34px;border-radius:30px;background:rgba(0,0,0,.5)}
#prog{position:absolute;left:0;top:0;height:10px;width:0;background:linear-gradient(90deg,var(--acc),var(--acc2))}
</style></head><body><div id="bg"></div><div id="fx"></div><div id="stage"></div><div id="prog"></div>
<script>
const D = __DATA__;
const clamp=(x,a=0,b=1)=>Math.min(b,Math.max(a,x));
const easeOut=x=>1-Math.pow(1-x,3);
const easeBack=x=>{const c1=1.70158,c3=c1+1;return 1+c3*Math.pow(x-1,3)+c1*Math.pow(x-1,2)};
const root=document.documentElement;
root.style.setProperty('--bg1',D.colors.bg1);root.style.setProperty('--bg2',D.colors.bg2);
root.style.setProperty('--acc',D.colors.acc);root.style.setProperty('--acc2',D.colors.acc2);
if(D.rtl)document.body.dir='rtl';
function h(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e}
function a(e,delay,kind){e.dataset.in=delay;e.dataset.kind=kind||'up';e.style.opacity=0;return e}
const fx=document.getElementById('fx'),stage=document.getElementById('stage'),prog=document.getElementById('prog');

const blobs=[[-300,-200,D.colors.acc],[500,700,D.colors.acc2],[-200,1300,D.colors.acc]].map(([x,y,c])=>{
  const b=h('div','blob');b.style.cssText=`left:${x}px;top:${y}px;width:1000px;height:1000px;background:radial-gradient(circle,${c}55 0%,transparent 65%)`;fx.appendChild(b);return b});
const SY=['+','−','×','÷','=','%','√','π','Σ','∞','$','#'];
const syms=SY.concat(SY.slice(0,4)).map((ch,i)=>{const e=h('div','sym',ch);fx.appendChild(e);
  return {el:e,x:(i*173)%1000,y0:(i*331)%2100,v:25+(i%5)*12,r:(i%2?1:-1)*(10+i*3)}});

const scenes=[];
function scene(){const e=h('div','scene');stage.appendChild(e);scenes.push(e);const c=h('div','center');e.appendChild(c);return [e,c]}
function subtitle(s,text){s.appendChild(a(h('div','sub',text),0.25,'up'))}

// scene 1: hook
let [s,c]=scene();
c.append(a(h('div','big',D.emoji),0.1,'pop'),a(h('div','hook',D.hook_text),0.5,'up'),a(h('div','bar'),1.0,'fade'));
subtitle(s,D.narr[0]);

// scene 2: demo (typing inputs, pressing the button)
[s,c]=scene();
const card=h('div','card');
const head=a(h('div','chead'),0.1,'up');head.append(h('span','ce',D.emoji),h('span','cn',D.calc_name));card.appendChild(head);
D.inputs.forEach((inp,i)=>{const t0=0.7+i*1.3;const f=a(h('div','field'),t0,'up');
  const v=h('div','val typed');v.dataset.text=inp.value;v.dataset.start=t0+0.4;v.dataset.speed=10;
  f.append(h('div','lab',inp.label),v);card.appendChild(f)});
const tb=0.7+D.inputs.length*1.3;
const btn=a(h('div','btn',D.calc_label),tb,'pop');btn.dataset.press=tb+0.9;card.appendChild(btn);
c.appendChild(card);subtitle(s,D.narr[1]);

// scene 3: result count-up
[s,c]=scene();
const m=String(D.result_value).match(/^([^\d\-]*)(-?[\d,]*\.?\d+)(.*)$/);
const num=h('div','num');
if(m&&!/^\//.test(m[3])){num.classList.add('count');num.dataset.pre=m[1];num.dataset.suf=m[3];
  num.dataset.to=parseFloat(m[2].replace(/,/g,''));num.dataset.dec=(m[2].split('.')[1]||'').length;
  num.dataset.start=0.7;num.dataset.dur=1.6;num.textContent=m[1]+'0'+m[3]}else{num.textContent=D.result_value}
c.append(a(h('div','okc','✓'),0.1,'pop'),a(h('div','rl',D.result_label),0.4,'up'),a(num,0.5,'pop'),a(h('div','rn',D.calc_name),1.1,'fade'));
subtitle(s,D.narr[2]);

// scene 4: call to action
[s,c]=scene();
const cta=a(h('div','btn big2',D.cta),0.9,'pop');cta.dataset.press=2.0;
c.append(a(h('div','big',D.emoji),0.1,'pop'),a(h('div','brand',D.site_name),0.4,'up'),cta,
  a(h('div','url',D.site_url),1.3,'up'),a(h('div','tag',D.tagline),1.7,'fade'));
subtitle(s,D.narr[3]);

window.render=function(t){
  blobs.forEach((b,i)=>{b.style.transform=`translate(${Math.sin(t*0.4+i*2)*120}px,${Math.cos(t*0.3+i*1.7)*140}px)`});
  syms.forEach(o=>{const y=(((o.y0-t*o.v)%2200)+2200)%2200-150;o.el.style.transform=`translate(${o.x}px,${y}px) rotate(${t*o.r}deg)`});
  prog.style.width=(t/D.total*100)+'%';
  scenes.forEach((el,i)=>{
    const S=D.scenes[i],local=t-S.start;
    const fin=i==0?1:clamp(local/0.3),fout=i==scenes.length-1?1:clamp((S.start+S.dur-t)/0.3);
    const on=local>=0&&local<S.dur;
    el.style.opacity=on?Math.min(fin,fout):0;
    if(!on)return;
    el.querySelectorAll('[data-kind]').forEach(e=>{
      const p=clamp((local-parseFloat(e.dataset.in))/0.6),q=easeOut(p),k=e.dataset.kind;
      let sc=1,ty=0;
      if(k=='up')ty=(1-q)*70;
      if(k=='pop')sc=0.5+0.5*easeBack(p);
      if(e.dataset.press){const pp=local-parseFloat(e.dataset.press);if(pp>0&&pp<0.4)sc*=1-0.08*Math.sin(pp/0.4*Math.PI)}
      e.style.opacity=q;e.style.transform=`translateY(${ty}px) scale(${sc})`;
    });
    el.querySelectorAll('.typed').forEach(e=>{
      const txt=[...e.dataset.text],st=parseFloat(e.dataset.start);
      const k=Math.min(txt.length,Math.floor(Math.max(0,local-st)*parseFloat(e.dataset.speed)));
      e.textContent=txt.slice(0,k).join('')+((local>=st&&k<txt.length)?'|':'');
    });
    el.querySelectorAll('.count').forEach(e=>{
      const p=easeOut(clamp((local-parseFloat(e.dataset.start))/parseFloat(e.dataset.dur)));
      const d=+e.dataset.dec;
      e.textContent=e.dataset.pre+(parseFloat(e.dataset.to)*p).toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d})+e.dataset.suf;
    });
  });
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


# ---------------------------------------------------------------- main
def main():
    n, row, lang = pick()
    print(f"#{n}: {row['name']} [{lang}]")
    OUT.mkdir(exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)

    d = write_script(row, lang)
    inputs = d["inputs"][:3]
    plan = [(d["hook_narration"], 3.0),
            (d["demo_narration"], 1.4 + 1.3 * len(inputs) + 0.9),
            (d["result_narration"], 4.0),
            (d["cta_narration"], 3.8)]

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

    data = {
        "rtl": lang == "urdu", "colors": CFG["colors"], "emoji": row.get("emoji") or "🧮",
        "calc_name": row["name"], "hook_text": d["hook_text"], "inputs": inputs,
        "result_label": d["result_label"], "result_value": str(d["result_value"]),
        "narr": [t for t, _ in plan], "calc_label": CFG["calculate_label"][lang],
        "cta": CFG["cta"][lang], "tagline": CFG["tagline"][lang],
        "site_name": CFG["site_name"], "site_url": CFG["site_url"],
        "scenes": timing, "total": round(t0, 3),
    }
    final = OUT / "final.mp4"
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
