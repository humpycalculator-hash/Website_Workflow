#!/usr/bin/env python3
"""Original 32-second HumpyCalculator motion-graphics ad. No screenshots needed."""
from pathlib import Path
import math, random, shutil, subprocess, wave, struct
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"output"; FRAMES=OUT/"frames"
W,H,FPS,SECONDS=720,1280,24,32
BLUE=(10,78,202); DEEP=(3,13,38); WHITE=(250,252,255); CYAN=(86,205,255); INK=(12,29,61)
VOICE=("Still searching for the right calculator? Stop switching between tabs. "
"Meet Humpy Calculator. Solve mathematics. Explore physics and chemistry. "
"Work out finance, health, and unit conversions. The tools you need, in one place. "
"Less searching. More solving. Compute anything. Understand everything. Visit HumpyCalculator dot com today.")

def cmd(args): subprocess.run(args,check=True)
def font(n,b=False):
    p=("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if b else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not Path(p).exists(): p="/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"
    return ImageFont.truetype(p,n)
T=font(55,True); BIG=font(88,True); M=font(32,True); B=font(25); S=font(19,True)
def center(d,s,y,f,fill):
    box=d.textbbox((0,0),s,font=f); d.text(((W-(box[2]-box[0]))/2,y),s,font=f,fill=fill)
def card(d,xy,fill=(245,249,255)):
    d.rounded_rectangle(xy,radius=25,fill=fill,outline=(110,190,255),width=3)
def bg(t,scene):
    im=Image.new("RGB",(W,H),DEEP); d=ImageDraw.Draw(im)
    for y in range(0,H,8):
        q=y/H; c=(3+int(6*q),13+int(42*q),38+int(95*q))
        d.rectangle((0,y,W,y+8),fill=c)
    # moving light streaks
    for i in range(7):
        x=int((i*137+t*75)%(W+250))-125
        d.line((x,0,x-170,H),fill=(10,45,100),width=3)
    return im
def calc(d,cx,cy,scale,p):
    w,h=int(390*scale),int(470*scale); x=cx-w//2; y=cy-h//2
    card(d,(x,y,x+w,y+h))
    d.rounded_rectangle((x+22,y+22,x+w-22,y+140),radius=16,fill=(9,35,83))
    d.text((x+40,y+40),"SMART CALCULATOR",font=font(13,True),fill=CYAN)
    d.text((x+40,y+75),"248 × 16",font=font(35,True),fill=WHITE)
    d.text((x+w-145,y+112),"3,968",font=font(22,True),fill=CYAN)
    labs=["7","8","9","÷","4","5","6","×","1","2","3","−","0",".","=","+"]
    gx=x+22; gy=y+160; gap=8; bw=(w-44-3*gap)//4; bh=58
    for i,l in enumerate(labs):
        r,c=divmod(i,4); xx=gx+c*(bw+gap); yy=gy+r*(bh+gap)
        active=i==int(p*15)%16; col=BLUE if active or c==3 else (226,238,255)
        d.rounded_rectangle((xx,yy,xx+bw,yy+bh),radius=10,fill=col)
        f=font(22,True); bb=d.textbbox((0,0),l,font=f)
        d.text((xx+(bw-(bb[2]-bb[0]))/2,yy+12),l,font=f,fill=WHITE if col==BLUE else INK)
def scene(t):
    cuts=[0,4,8,13,18,23,27,32]
    i=next((j for j in range(7) if cuts[j]<=t<cuts[j+1]),6)
    p=(t-cuts[i])/(cuts[i+1]-cuts[i])
    im=bg(t,i); d=ImageDraw.Draw(im)
    rng=random.Random(i+4)
    for k in range(32):
        x=(rng.randrange(W)+int(t*20))%W; y=(rng.randrange(H)-int(t*32))%H
        d.ellipse((x,y,x+3,y+3),fill=(80,160,255))
    if i==0:
        center(d,"TOO MANY TABS?",185,T,WHITE)
        for k,s in enumerate(["15%","√144","x² + 5x","BMI","EMI","km → miles","F = ma"]):
            x=25+(k*97)%620; y=390+(k%3)*130+int(10*math.sin(t*5+k))
            card(d,(x,y,x+125,y+65),(12,43,91)); d.text((x+12,y+14),s,font=M,fill=CYAN)
        center(d,"STOP SEARCHING.",980,T,WHITE)
        center(d,"ONE SIMPLE ANSWER.",910,M,CYAN)
    elif i==1:
        center(d,"MEET YOUR NEW",170,M,CYAN); center(d,"CALCULATION HUB",220,T,WHITE)
        calc(d,W//2,690,0.9+0.04*math.sin(p*math.pi),p)
        center(d,"HumpyCalculator",1010,M,WHITE)
    elif i==2:
        center(d,"MATHEMATICS",160,T,WHITE); center(d,"From percentages to equations.",235,B,CYAN)
        card(d,(60,390,660,850))
        d.text((105,455),"25% of 480",font=font(42,True),fill=INK)
        d.text((105,555),"= 0.25 × 480",font=M,fill=BLUE)
        d.line((105,625,610,625),fill=(160,190,225),width=3)
        d.text((105,680),"= 120",font=font(72,True),fill=BLUE)
        center(d,"CLEAR STEPS. QUICK RESULTS.",950,M,WHITE)
    elif i==3:
        center(d,"SCIENCE, SIMPLIFIED.",165,T,WHITE)
        cx,cy=360,610
        for r in (95,155,215): d.ellipse((cx-r,cy-r,cx+r,cy+r),outline=(65,160,255),width=3)
        for k in range(6):
            a=t*1.5+k*math.pi/3; x=cx+int(155*math.cos(a)); y=cy+int(155*math.sin(a))
            d.ellipse((x-22,y-22,x+22,y+22),fill=CYAN,outline=WHITE,width=3)
        d.ellipse((cx-48,cy-48,cx+48,cy+48),fill=BLUE,outline=WHITE,width=3)
        center(d,"PHYSICS  •  CHEMISTRY",930,M,WHITE); center(d,"Explore formulas and values.",990,B,CYAN)
    elif i==4:
        center(d,"EVERYDAY NUMBERS.",160,T,WHITE)
        for k,(a,b,ico) in enumerate([("FINANCE","EMI • INTEREST","$"),("HEALTH","BMI • CALORIES","♥"),("CONVERTERS","LENGTH • WEIGHT","↔")]):
            y=350+k*190+int(8*math.sin(t*3+k)); card(d,(65,y,655,y+135))
            d.text((95,y+22),a,font=M,fill=BLUE); d.text((95,y+78),b,font=B,fill=INK)
            d.ellipse((550,y+38,600,y+88),fill=BLUE); d.text((562,y+40),ico,font=M,fill=WHITE)
    elif i==5:
        center(d,"ONE WEBSITE.",250,T,WHITE); center(d,"SO MANY WAYS TO SOLVE.",335,M,CYAN)
        for k,s in enumerate(["MATH","PHYSICS","CHEMISTRY","FINANCE","HEALTH","CONVERT"]):
            x=int((k*150+(t*220)%900)-110); y=550+(k%2)*125
            card(d,(x,y,x+190,y+78)); d.text((x+20,y+23),s,font=S,fill=BLUE)
        center(d,"LESS SEARCHING. MORE SOLVING.",950,M,WHITE)
    else:
        d.rounded_rectangle((230,205,490,465),radius=65,fill=BLUE,outline=(160,220,255),width=5)
        center(d,"H",260,BIG,WHITE); center(d,"HumpyCalculator",550,T,WHITE)
        center(d,"COMPUTE ANYTHING.",690,M,CYAN); center(d,"UNDERSTAND EVERYTHING.",745,M,WHITE)
        d.rounded_rectangle((95,900,625,995),radius=28,fill=WHITE)
        center(d,"VISIT HUMPYCALCULATOR.COM",930,S,BLUE)
        center(d,"Your next answer is one click away.",1050,B,CYAN)
    # quick flash at each scene entrance
    if p<0.06 and i:
        overlay=Image.new("RGB",(W,H),(190,225,255)); im=Image.blend(im,overlay,0.20*(1-p/0.06))
    return im
def audio():
    exe=shutil.which("espeak-ng") or shutil.which("espeak")
    if not exe: raise RuntimeError("espeak-ng missing; install it in the workflow.")
    voice=OUT/"voice.wav"
    cmd([exe,"-v","en-us+f3","-s","168","-p","48","-a","180","-w",str(voice),VOICE])
    music=OUT/"music.wav"; rate=44100; rng=random.Random(9); data=[]
    beat=60/118
    for n in range(rate*SECONDS):
        t=n/rate; ph=t%beat
        kick=math.sin(2*math.pi*(55-20*min(ph/.15,1))*t)*math.exp(-ph*22)
        bass=.12*math.sin(2*math.pi*55*t); synth=.035*(math.sin(2*math.pi*220*t)+.5*math.sin(2*math.pi*330*t))
        snare=(rng.random()*2-1)*.08*math.exp(-((ph-.22)/.035)**2)
        v=max(-.8,min(.8,.18*kick+bass+synth+snare))
        data.append(struct.pack("<h",int(v*32767)))
    with wave.open(str(music),"wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(rate); f.writeframes(b"".join(data))
    return voice,music
def main():
    if not shutil.which("ffmpeg"): raise RuntimeError("FFmpeg is not installed.")
    OUT.mkdir(parents=True,exist_ok=True)
    if FRAMES.exists(): shutil.rmtree(FRAMES)
    FRAMES.mkdir(parents=True)
    print("Rendering 32 seconds of original animated graphics...")
    for n in range(FPS*SECONDS):
        scene(n/FPS).save(FRAMES/f"frame_{n:05d}.jpg",quality=88)
        if n%120==0: print(f"Rendered {n}/{FPS*SECONDS}")
    voice,music=audio(); silent=OUT/"silent.mp4"; final=OUT/"humpycalculator_intro_1080x1920.mp4"
    cmd(["ffmpeg","-y","-framerate",str(FPS),"-i",str(FRAMES/"frame_%05d.jpg"),"-vf","scale=1080:1920:flags=lanczos","-c:v","libx264","-preset","veryfast","-crf","20","-pix_fmt","yuv420p","-an",str(silent)])
    cmd(["ffmpeg","-y","-i",str(silent),"-i",str(voice),"-i",str(music),"-filter_complex",
         "[1:a]volume=1.3,apad=pad_dur=32[v];[2:a]volume=0.22,afade=t=out:st=29:d=3[m];[v][m]amix=inputs=2:duration=first[a]",
         "-map","0:v:0","-map","[a]","-c:v","copy","-c:a","aac","-b:a","192k","-t","32","-movflags","+faststart",str(final)])
    print("SUCCESS:",final)
if __name__=="__main__": main()
