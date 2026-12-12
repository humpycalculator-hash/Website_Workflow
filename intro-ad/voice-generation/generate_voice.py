import asyncio
import subprocess
from pathlib import Path
import edge_tts

OUT = Path("output")
OUT.mkdir(exist_ok=True)

# Natural, friendly voices. Change these voices if you prefer another accent.
BOY_VOICE = "en-US-GuyNeural"
ROBOT_VOICE = "en-US-AriaNeural"

# Dialogue is intentionally short and conversational for a 50-55 second ad.
LINES = [
    (BOY_VOICE, "Oh no... this calculation is so confusing. I've tried it again and again, but I still can't get the answer."),
    (ROBOT_VOICE, "Hey! Don't worry. You can solve this calculation easily with Humpy Calculator!"),
    (BOY_VOICE, "Humpy Calculator? What can it do?"),
    (ROBOT_VOICE, "It's your simple online calculation partner. Explore a range of useful calculators for everyday problems."),
    (ROBOT_VOICE, "Get quick results, and where available, follow the steps and formulas to understand how the answer is calculated."),
    (BOY_VOICE, "Wow! That makes calculations much easier!"),
    (ROBOT_VOICE, "That's right. Visit Humpy Calculator today."),
]

async def create_line(index, voice, text):
    path = OUT / f"line_{index:02d}.mp3"
    communicate = edge_tts.Communicate(text, voice, rate="+0%", volume="+0%")
    await communicate.save(str(path))
    return path

async def main():
    parts = []
    for i, (voice, text) in enumerate(LINES, start=1):
        path = await create_line(i, voice, text)
        parts.append(path)

    # Add short pauses between lines for natural dialogue rhythm.
    concat_file = OUT / "voice_concat.txt"
    with concat_file.open("w", encoding="utf-8") as f:
        for i, path in enumerate(parts):
            f.write(f"file '{path.resolve()}'\n")
            if i != len(parts) - 1:
                f.write("file 'silence.mp3'\n")

    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi", "-i",
        "anullsrc=r=24000:cl=mono", "-t", "0.55",
        str(OUT / "silence.mp3")
    ], check=True)

    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", str(concat_file), "-c", "copy",
        str(OUT / "voiceover.mp3")
    ], check=True)

if __name__ == "__main__":
    asyncio.run(main())
