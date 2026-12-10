        # Blue gradient background
    for y in range(H):
        t = y / H
        c = (int(7+10*t), int(27+35*t), int(69+75*t))
        d.line((0, y, W, y), fill=c)
    # soft decorative circles
    d.ellipse((760, -180, 1320, 380), fill="#123d83")
    d.ellipse((-240, 1320, 360, 1920), fill="#0c3476")
    d.rounded_rectangle((64, 70, 330, 145), radius=32, fill="#ffffff")
    d.text((90, 88), "HumpyCalculator", font=font(34, True), fill="#123b83")
    d.text((70, 235), f"{index+1:02d}  /  07", font=font(27, True), fill="#91c7ff")
    # headline
    lines = textwrap.wrap(title, width=22)
    y = 340
    for line in lines:
        d.text((70, y), line, font=font(78, True), fill="white", stroke_width=1)
        y += 100
    # subtitle
    y += 30
    for line in textwrap.wrap(subtitle, width=36):
        d.text((74, y), line, font=font(35), fill="#d8eaff")
        y += 52
    # website preview framed as a card
    preview = fit_image(site_img, (900, 740))
    # rounded mask
    mask = Image.new("L", preview.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0,0,899,739), radius=30, fill=255)
    im.paste(preview, (90, 1000), mask)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((70, 980, 1010, 1760), radius=48, outline="#8cc8ff", width=5)
    d.text((72, 1810), "www.humpycalculator.com", font=font(34, True), fill="white")
    return im

async def make_voice(text, path):
    communicate = edge_tts.Communicate(text, VOICE, rate="+0%", volume="+0%")
    await communicate.save(str(path))

def main():
    OUT.mkdir(exist_ok=True)
    ASSETS.mkdir(exist_ok=True)
    run(["ffmpeg", "-version"])
    asyncio.run(capture_site())
    site_img = Image.open(ASSETS / "website.png")
    audio_parts = []
    image_paths = []
    for i, (title, narration) in enumerate(SCRIPT):
        img_path = ASSETS / f"scene_{i:02d}.png"
        make_scene(i, title, narration, site_img).save(img_path)
        image_paths.append(img_path)
        audio_path = ASSETS / f"voice_{i:02d}.mp3"
        asyncio.run(make_voice(narration, audio_path))
        audio_parts.append(audio_path)

    # Join narration in order
    concat_audio = ASSETS / "audio_list.txt"
    concat_audio.write_text("".join(f"file '{p.as_posix()}'\n" for p in audio_parts), encoding="utf-8")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_audio), "-c:a", "libmp3lame", "-q:a", "3", str(ASSETS / "voiceover.mp3")])

    # Build a gentle animated slideshow. Each still receives a subtle zoom.
    # Scene timing is allocated evenly; narration audio determines final duration.
    clips = []
    for i, img in enumerate(image_paths):
        clip = ASSETS / f"clip_{i:02d}.mp4"
        run([
            "ffmpeg", "-y", "-loop", "1", "-i", str(img),
            "-vf", "scale=1200:2134,zoompan=z='min(zoom+0.0005,1.035)':d=150:s=1080x1920:fps=30,format=yuv420p",
            "-t", "5", "-r", "30", "-an", "-c:v", "libx264", "-preset", "veryfast", str(clip)
        ])
        clips.append(clip)
    concat_video = ASSETS / "video_list.txt"
    concat_video.write_text("".join(f"file '{p.as_posix()}'\n" for p in clips), encoding="utf-8")
    silent = ASSETS / "silent.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_video), "-c", "copy", str(silent)])
    final = OUT / "humpycalculator_intro_1080x1920.mp4"
    run(["ffmpeg", "-y", "-i", str(silent), "-i", str(ASSETS / "voiceover.mp3"),
         "-vf", "scale=1080:1920", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
         "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(final)])
    print(f"SUCCESS: {final}")

if __name__ == "__main__":
    main()
