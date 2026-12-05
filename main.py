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
#cvb,#cvf{position:absolute;left:0;top:0;width:1080px;height:1920px}
.blob{position:absolute;border-radius:50%}
.sym{position:absolute;left:0;top:0;font-weight:800;font-size:96px;color:rgba(255,255,255,.09)}
.scene{position:absolute;inset:0;opacity:0}
.center{position:absolute;left:64px;right:64px;top:230px;bottom:580px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:44px;text-align:center}
.big{font-size:230px;line-height:1}
.sm{font-size:170px}
.eW{position:relative;width:300px;height:300px;display:flex;align-items:center;justify-content:center}
.ring{position:absolute;left:50%;top:50%;width:260px;height:260px;border:6px solid var(--acc);border-radius:50%;opacity:0}
.hook{display:flex;flex-wrap:wrap;justify-content:center;gap:0 24px;font-size:92px;font-weight:800;line-height:1.25}
.w{display:inline-block}
.bar{width:280px;height:16px;border-radius:8px;background:linear-gradient(90deg,var(--acc),var(--acc2))}
.card{width:100%;padding:48px;border-radius:56px;background:rgba(255,255,255,.09);border:2px solid rgba(255,255,255,.2);display:flex;flex-direction:column;gap:30px;box-shadow:0 30px 80px rgba(0,0,0,.35)}
.chead{display:flex;align-items:center;gap:24px;justify-content:center}
.ce{font-size:84px}.cn{font-size:56px;font-weight:800}
.field{text-align:start}
.lab{font-size:38px;opacity:.78;margin-bottom:10px}
.val{min-height:110px;padding:22px 36px;border-radius:26px;background:rgba(0,0,0,.38);border:2px solid rgba(255,255,255,.18);font-size:60px;font-weight:700;color:var(--acc)}
.btnwrap{position:relative;align-self:center}
.btn{position:relative;overflow:hidden;display:flex;align-items:center;justify-content:center;padding:30px 90px;border-radius:999px;font-size:56px;font-weight:800;color:#06121f;background:linear-gradient(90deg,var(--acc),var(--acc2));box-shadow:0 0 50px rgba(255,255,255,.18)}
.shine{position:absolute;left:0;top:-10%;width:110px;height:120%;background:linear-gradient(90deg,transparent,rgba(255,255,255,.7),transparent)}
.cursor{position:absolute;left:55%;top:62%;font-size:100px;opacity:0;z-index:3;line-height:1}
.ripple{position:absolute;left:55%;top:62%;width:130px;height:130px;border:6px solid #fff;border-radius:50%;opacity:0;z-index:2}
.okc{width:150px;height:150px;border-radius:50%;background:linear-gradient(135deg,var(--acc),var(--acc2));color:#06121f;font-size:100px;font-weight:800;display:flex;align-items:center;justify-content:center;box-shadow:0 0 60px rgba(255,255,255,.25)}
.rl{font-size:56px;opacity:.9;font-weight:700}
.num{font-size:210px;font-weight:800;color:var(--acc);direction:ltr;unicode-bidi:isolate;line-height:1.05}
.rn{font-size:48px;opacity:.75}
.brand{font-size:78px;font-weight:800;line-height:1.2}
.big2{font-size:70px;padding:36px 110px}
.url{font-size:56px;font-weight:700;padding:20px 54px;border-radius:999px;border:3px solid var(--acc);direction:ltr}
.pill{font-size:44px;font-weight:700;padding:14px 40px;border-radius:999px;background:rgba(255,255,255,.14)}
.tag{font-size:40px;opacity:.8}
.sub{position:absolute;left:56px;right:56px;top:1400px;text-align:center;font-size:48px;font-weight:700;line-height:1.4;padding:26px 34px;border-radius:30px;background:rgba(0,0,0,.5)}
#wipe{position:absolute;left:50%;top:50%;width:2800px;height:2600px;margin:-1300px 0 0 -1400px;opacity:0;
 background:linear-gradient(90deg,transparent 0%,var(--acc) 20%,var(--acc) 40%,#fff 50%,var(--acc2) 60%,var(--acc2) 80%,transparent 100%)}
#vig{position:absolute;inset:0;background:radial-gradient(ellipse at center,transparent 55%,rgba(0,0,0,.5) 100%)}
#grain{position:absolute;inset:0;opacity:.07}
#prog{position:absolute;left:0;top:0;height:10px;width:0;background:linear-gradient(90deg,var(--acc),var(--acc2))}
</style></head><body>
<div id="bg"></div><div id="fx"></div><canvas id="cvb" width="1080" height="1920"></canvas>
<div id="stage"></div><canvas id="cvf" width="1080" height="1920"></canvas>
<div id="wipe"></div><div id="vig"></div><div id="grain"></div><div id="prog"></div>
<script>
const D = __DATA__;
const clamp=(x,a=0,b=1)=>Math.min(b,Math.max(a,x));
const easeOut=x=>1-Math.pow(1-x,3);
const easeIO=x=>x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2;
const easeBack=x=>{const c1=1.70158,c3=c1+1;return 1+c3*Math.pow(x-1,3)+c1*Math.pow(x-1,2)};
function mulberry32(a){return function(){var t=a+=0x6D2B79F5;t=Math.imul(t^t>>>15,t|1);t^=t+Math.imul(t^t>>>7,t|61);return((t^t>>>14)>>>0)/4294967296}}
const root=document.documentElement;
root.style.setProperty('--bg1',D.colors.bg1);root.style.setProperty('--bg2',D.colors.bg2);
root.style.setProperty('--acc',D.colors.acc);root.style.setProperty('--acc2',D.colors.acc2);
if(D.rtl)document.body.dir='rtl';
function h(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e}
function a(e,delay,kind){e.dataset.in=delay;e.dataset.kind=kind||'up';e.style.opacity=0;return e}
const $=id=>document.getElementById(id);
const fx=$('fx'),stage=$('stage'),prog=$('prog'),wipe=$('wipe'),grain=$('grain');
const cb=$('cvb').getContext('2d'),cf=$('cvf').getContext('2d');

// film grain tile
(function(){const c=document.createElement('canvas');c.width=c.height=128;const x=c.getContext('2d'),im=x.createImageData(128,128),g=mulberry32(7);
 for(let i=0;i<im.data.length;i+=4){const v=g()*255;im.data[i]=im.data[i+1]=im.data[i+2]=v;im.data[i+3]=255}
 x.putImageData(im,0,0);grain.style.backgroundImage='url('+c.toDataURL()+')'})();

const blobs=[[-300,-200,D.colors.acc],[500,700,D.colors.acc2],[-200,1300,D.colors.acc]].map(([x,y,c])=>{
  const b=h('div','blob');b.style.cssText=`left:${x}px;top:${y}px;width:1000px;height:1000px;background:radial-gradient(circle,${c}55 0%,transparent 65%)`;fx.appendChild(b);return b});
const SY=['+','−','×','÷','=','%','√','π','Σ','∞','$','#'];
const syms=SY.concat(SY.slice(0,4)).map((ch,i)=>{const e=h('div','sym',ch);fx.appendChild(e);
  return {el:e,x:(i*173)%1000,y0:(i*331)%2100,v:25+(i%5)*12,r:(i%2?1:-1)*(10+i*3)}});

const scenes=[];
function scene(){const e=h('div','scene');stage.appendChild(e);const c=h('div','center');e.appendChild(c);scenes.push({el:e,c:c});return [e,c]}
function subtitle(s,text){s.appendChild(a(h('div','sub',text),0.25,'up'))}
function mkBtn(text,cls,delay,press,withCursor){
  const wrap=a(h('div','btnwrap'),delay,'pop');wrap.dataset.press=press;
  const b=h('div','btn '+(cls||''));b.append(h('span','bt',text),h('div','shine'));wrap.appendChild(b);
  if(withCursor){const cu=h('div','cursor','👆');cu.dataset.t0=delay+0.2;cu.dataset.press=press;
    const rp=h('div','ripple');rp.dataset.press=press;wrap.append(cu,rp)}
  return wrap}

// ---- scene 1: hook (kinetic words + pulsing rings)
let [s,c]=scene();
const ew=a(h('div','eW'),0.1,'pop');ew.dataset.wob=1;
[0.2,0.7,1.2].forEach(d=>{const r=h('div','ring');r.dataset.d=d;ew.appendChild(r)});
ew.appendChild(h('div','big',D.emoji));
const hk=h('div','hook');
const words=D.hook_text.split(/\s+/).filter(Boolean);
words.forEach((w,i)=>{const sp=a(h('span','w',w),0.35+i*0.13,'word');if(i==words.length-1)sp.style.color=D.colors.acc;hk.appendChild(sp)});
c.append(ew,hk,a(h('div','bar'),0.35+words.length*0.13+0.2,'fade'));
subtitle(s,D.narr[0]);

// ---- scene 2: demo (typing, cursor, click)
[s,c]=scene();
const card=a(h('div','card'),0.0,'fade');card.dataset.float=1;
const head=a(h('div','chead'),0.1,'up');head.append(h('span','ce',D.emoji),h('span','cn',D.calc_name));card.appendChild(head);
D.inputs.forEach((inp,i)=>{const t0=0.7+i*1.3;const f=a(h('div','field'),t0,'up');
  const v=h('div','val typed');v.dataset.text=inp.value;v.dataset.start=t0+0.4;v.dataset.speed=10;
  f.append(h('div','lab',inp.label),v);card.appendChild(f)});
const tb=0.7+D.inputs.length*1.3;
const btnWrap=mkBtn(D.calc_label,'',tb,tb+0.9,true);card.appendChild(btnWrap);
c.appendChild(card);subtitle(s,D.narr[1]);

// ---- scene 3: result (count-up, glow, burst)
[s,c]=scene();
const m=String(D.result_value).match(/^([^\d\-]*)(-?[\d,]*\.?\d+)(.*)$/);
const num=h('div','num');
if(m&&!/^\//.test(m[3])){num.classList.add('count');num.dataset.pre=m[1];num.dataset.suf=m[3];
  num.dataset.to=parseFloat(m[2].replace(/,/g,''));num.dataset.dec=(m[2].split('.')[1]||'').length;
  num.dataset.start=0.7;num.dataset.dur=1.6;num.textContent=m[1]+'0'+m[3]}else{num.textContent=D.result_value}
c.append(a(h('div','okc','✓'),0.1,'pop'),a(h('div','rl',D.result_label),0.4,'up'),a(num,0.5,'pop'),a(h('div','rn',D.calc_name),1.1,'fade'));
subtitle(s,D.narr[2]);

// ---- scene 4: call to action
[s,c]=scene();
const ctaWrap=mkBtn(D.cta,'big2',0.9,2.0,false);ctaWrap.dataset.pulse=2.3;
const em=a(h('div','big sm',D.emoji),0.1,'pop');em.dataset.wob=1;
c.append(em,a(h('div','brand',D.site_name),0.4,'up'),ctaWrap,
  a(h('div','url',D.site_url),1.3,'up'),a(h('div','pill','🔗 '+D.link_bio),1.6,'pop'),a(h('div','tag',D.tagline),1.9,'fade'));
subtitle(s,D.narr[3]);

// ---- bursts (confetti + shockwave + camera shake)
const SC=D.scenes;
const COLS=[D.colors.acc,D.colors.acc2,'#ffd166','#ff5d8f','#ffffff'];
const bursts=[
 {t0:SC[1].start+tb+0.9,el:btnWrap,n:26,life:0.9,sp:700,shake:6,ring:false},
 {t0:SC[2].start+2.3,pos:[540,790],n:80,life:1.8,sp:1100,shake:16,ring:true},
 {t0:SC[3].start+0.9,el:ctaWrap,n:60,life:1.6,sp:1000,shake:10,ring:true}];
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
    if(p<1){ctx.save();ctx.globalAlpha=(1-p)*0.7;ctx.strokeStyle=D.colors.acc;ctx.lineWidth=14*(1-p)+2;
      ctx.beginPath();ctx.arc(x,y,easeOut(p)*900,0,6.2832);ctx.stroke();ctx.restore()}
    if(e<0.15){ctx.save();ctx.globalAlpha=0.35*(1-e/0.15);ctx.fillStyle='#ffffff';ctx.fillRect(0,0,1080,1920);ctx.restore()}}
}
function drawBack(t){
  cb.clearRect(0,0,1080,1920);cb.strokeStyle='#ffffff';cb.lineWidth=2;
  const f=(t*0.45)%1;
  for(let k=0;k<12;k++){const y=980+Math.pow((k+f)/12,2.2)*940;cb.globalAlpha=0.05+0.1*(k/12);cb.beginPath();cb.moveTo(0,y);cb.lineTo(1080,y);cb.stroke()}
  for(let i=-9;i<=9;i++){cb.globalAlpha=0.09;cb.beginPath();cb.moveTo(540+i*22,980);cb.lineTo(540+i*230,1920);cb.stroke()}
  cb.fillStyle='#ffffff';
  for(let i=0;i<56;i++){const x=(i*97)%1080+Math.sin(t*0.5+i)*30,y=(((i*211-t*(18+(i%7)*9))%2000)+2000)%2000-40;
    cb.globalAlpha=Math.max(0,0.2+0.25*Math.sin(t*2+i));cb.beginPath();cb.arc(x,y,2+(i%3),0,6.2832);cb.fill()}
  cb.globalAlpha=1;
}

window.render=function(t){
  blobs.forEach((b,i)=>{b.style.transform=`translate(${Math.sin(t*0.4+i*2)*120}px,${Math.cos(t*0.3+i*1.7)*140}px)`});
  syms.forEach(o=>{const y=(((o.y0-t*o.v)%2200)+2200)%2200-150;o.el.style.transform=`translate(${o.x}px,${y}px) rotate(${t*o.r}deg)`});
  drawBack(t);
  prog.style.width=(t/D.total*100)+'%';
  grain.style.backgroundPosition=((Math.floor(t*30)*53)%128)+'px '+((Math.floor(t*30)*97)%128)+'px';

  // camera shake + chromatic glitch + light-sweep wipe at scene changes
  let sx=0,sy=0;
  bursts.forEach(b=>{const e=t-b.t0;if(e>0&&e<0.6){const k=Math.exp(-e*7)*b.shake;sx+=Math.sin(e*85)*k;sy+=Math.cos(e*70)*k}});
  stage.style.transform=`translate(${sx}px,${sy}px)`;
  const bd=SC.slice(1).map(q=>q.start);
  stage.style.textShadow=bd.some(b=>Math.abs(t-b)<0.14)?'9px 0 rgba(255,0,90,.85),-9px 0 rgba(0,220,255,.85)':'none';
  let wx=-4000,wo=0;
  bd.forEach(b=>{const p=(t-(b-0.3))/0.6;if(p>0&&p<1){wx=-2600+5200*p;wo=1}});
  wipe.style.transform=`translateX(${wx}px) skewX(-8deg)`;wipe.style.opacity=wo;

  scenes.forEach((sc,i)=>{
    const el=sc.el,S=SC[i],local=t-S.start,last=i==scenes.length-1;
    const fin=i==0?1:clamp((t-(S.start-0.12))/0.24),fout=last?1:clamp(((S.start+S.dur+0.12)-t)/0.24);
    const on=local>=-0.12&&local<S.dur+0.12;
    el.style.opacity=on?Math.min(fin,fout):0;
    if(!on)return;
    const zin=i==0?1:1+0.10*(1-easeOut(clamp((local+0.12)/0.5)));
    const zout=last?1:1+0.12*easeIO(clamp((local-(S.dur-0.3))/0.42));
    el.style.transform=`scale(${zin*zout})`;
    sc.c.style.transform=`scale(${1+0.05*clamp(local/S.dur)}) rotate(${Math.sin(t*0.5)*0.5}deg)`;

    el.querySelectorAll('[data-kind]').forEach(e=>{
      const p=clamp((local-parseFloat(e.dataset.in))/0.6),q=easeOut(p),k=e.dataset.kind;
      let scl=1,ty=0,rot=0;
      if(k=='up')ty=(1-q)*70;
      if(k=='pop')scl=0.5+0.5*easeBack(p);
      if(k=='word'){scl=0.55+0.45*easeBack(p);ty=(1-q)*90;rot=-(1-q)*9}
      if(e.dataset.wob)rot+=Math.sin(local*3)*4*q;
      if(e.dataset.float)ty+=Math.sin(local*1.6)*8*q;
      if(e.dataset.press){const pp=local-parseFloat(e.dataset.press);if(pp>0&&pp<0.4)scl*=1-0.08*Math.sin(pp/0.4*Math.PI)}
      if(e.dataset.pulse&&local>parseFloat(e.dataset.pulse))scl*=1+0.035*Math.sin((local-parseFloat(e.dataset.pulse))*7);
      e.style.opacity=q;e.style.transform=`translateY(${ty}px) rotate(${rot}deg) scale(${scl})`;
    });
    el.querySelectorAll('.ring').forEach(e=>{
      const d=parseFloat(e.dataset.d),on2=local>d,pp=on2?((local-d)%1.6)/1.6:0;
      e.style.opacity=on2?(1-pp)*0.55:0;e.style.transform=`translate(-50%,-50%) scale(${0.5+1.7*pp})`});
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
      e.style.borderColor=act?D.colors.acc:'rgba(255,255,255,.18)';
      e.style.boxShadow=act?`0 0 30px ${D.colors.acc}88`:'none';
    });
    el.querySelectorAll('.count').forEach(e=>{
      const st=parseFloat(e.dataset.start),p=easeOut(clamp((local-st)/parseFloat(e.dataset.dur)));
      const d=+e.dataset.dec;
      e.textContent=e.dataset.pre+(parseFloat(e.dataset.to)*p).toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d})+e.dataset.suf;
      e.style.textShadow=`0 0 ${34+22*Math.sin(local*5)}px ${D.colors.acc}`;
    });
  });

  cf.clearRect(0,0,1080,1920);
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
    ev = [(S[i]["start"] - 0.35, "whoosh", 0.6) for i in (1, 2, 3)]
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
    ev += [(cs + 0.9, "pop", 0.5), (cs + 0.95, "ding", 0.5)]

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
