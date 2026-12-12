"""
Humpy Calculator intro ad - voice generation.

Run from the repository root:
    python intro-ad/voice-generation/generate_voice.py

Creates:
    output/voiceover.mp3   (exactly 55 seconds, both characters mixed in time)
    output/dialogue.json   (what each character says and when; the Blender
                            script reads this to move mouths and show bubbles)
"""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

TOTAL_SECONDS = 55.0

BOY_VOICE = "en-US-AnaNeural"       # young-sounding voice
ROBOT_VOICE = "en-US-GuyNeural"     # friendly adult voice

# id, speaker, spoken text, bubble text (None = no bubble), earliest start (s),
# latest end (s)
LINES = [
    ("b1", "boy", "Hmm... x plus eighteen equals forty-two? I just can't solve it!",
     "x + 18 = 42?\nI can't solve it!", 1.2, 7.6),
    ("b2", "boy", "Why is this so hard? I really need help!",
     "Why is this\nso hard?!", 8.2, 12.8),
    ("b3", "boy", "Ugh... I give up.",
     "Ugh... I give up.", 14.0, 18.0),
    ("r1", "robot", "Hello! Don't worry. Humpy Calculator can help you with that!",
     "Don't worry!\nHumpy Calculator\ncan help!", 21.2, 25.6),
    ("b4", "boy", "Really? Show me!",
     "Really? Show me!", 25.9, 28.0),
    ("r2", "robot", "Of course! Let me show you what it can do.",
     "Let me show you!", 28.3, 31.0),
    ("r3", "robot", "You get many useful online calculators,",
     None, 31.5, 35.7),
    ("r4", "robot", "Math, physics, chemistry, finance, health, and unit converters.",
     None, 36.0, 40.3),
    ("r5", "robot", "Quick results, plus step-by-step help!",
     None, 40.6, 44.0),
    ("b5", "boy", "Wow! So x equals twenty-four!",
     "x = 24!  Wow!", 44.3, 46.4),
    ("r6", "robot", "Humpy Calculator. Compute anything, understand everything. Visit humpy calculator dot com!",
     None, 46.9, 54.6),
]

OUT = Path("output")
WORK = OUT / "voice_parts"


def duration(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


async def edge_say(text, voice, rate, path):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate=rate).save(str(path))


def gtts_say(text, speaker, path):
    from gtts import gTTS
    tld = "com" if speaker == "boy" else "co.uk"
    gTTS(text=text, lang="en", tld=tld).save(str(path))


def say(text, speaker, rate_percent, path):
    """Try Microsoft Edge voices first, fall back to gTTS."""
    voice = BOY_VOICE if speaker == "boy" else ROBOT_VOICE
    rate = "%+d%%" % rate_percent
    try:
        asyncio.run(edge_say(text, voice, rate, path))
        if Path(path).exists() and Path(path).stat().st_size > 1000:
            return "edge"
    except Exception as e:
        print("  edge-tts failed (%s); using gTTS" % str(e)[:80])
    gtts_say(text, speaker, path)
    return "gtts"


def main():
    OUT.mkdir(exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)

    dialogue = []
    for lid, speaker, spoken, bubble, t_start, t_end in LINES:
        path = WORK / (lid + ".mp3")
        window = t_end - t_start
        engine = None
        dur = None
        for rate in (0, 8, 16, 25):
            engine = say(spoken, speaker, rate, path)
            dur = duration(path)
            if dur <= window:
                break
            print("  %s is %.1fs but window is %.1fs -> speeding up" % (lid, dur, window))
        if dur > window:
            print("  WARNING: %s still runs %.1fs over its window" % (lid, dur - window))
        print("%-3s %-5s start %5.1fs  length %4.1fs  (%s)" % (lid, speaker, t_start, dur, engine))
        dialogue.append({
            "id": lid, "speaker": speaker, "text": bubble, "spoken": spoken,
            "start": t_start, "end": round(t_start + dur, 3),
        })

    # Mix every clip at its start time into one track of exactly 55 seconds.
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for d in dialogue:
        cmd += ["-i", str(WORK / (d["id"] + ".mp3"))]
    parts, labels = [], []
    for i, d in enumerate(dialogue):
        ms = int(round(d["start"] * 1000))
        parts.append("[%d:a]aresample=44100,aformat=channel_layouts=mono,adelay=%d:all=1[a%d]" % (i, ms, i))
        labels.append("[a%d]" % i)
    parts.append("".join(labels) + "amix=inputs=%d:normalize=0:duration=longest,"
                 "apad=whole_dur=%.3f,atrim=0:%.3f,loudnorm=I=-16:TP=-1.5:LRA=11[out]"
                 % (len(dialogue), TOTAL_SECONDS, TOTAL_SECONDS))
    cmd += ["-filter_complex", ";".join(parts), "-map", "[out]",
            "-ar", "44100", "-b:a", "192k", str(OUT / "voiceover.mp3")]
    subprocess.run(cmd, check=True)

    (OUT / "dialogue.json").write_text(json.dumps(dialogue, indent=2), encoding="utf-8")
    total = duration(OUT / "voiceover.mp3")
    print("voiceover.mp3: %.2f seconds" % total)
    if abs(total - TOTAL_SECONDS) > 0.6:
        print("ERROR: voiceover is not %.0f seconds" % TOTAL_SECONDS)
        sys.exit(1)
    print("DONE: voiceover.mp3 and dialogue.json created")


if __name__ == "__main__":
    main()
