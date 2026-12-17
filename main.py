
import os
import json
import math
import wave
import random
import asyncio
import subprocess
from pathlib import Path
from datetime import datetime, timezone

from PIL import Image, ImageDraw, ImageFont
from google import genai
from google.genai import types
import edge_tts

# ---------------- SETTINGS ----------------

W, H = 720, 1280
FPS = 24

MODEL = "gemini-3.8-flash"
VOICE = "hi-IN-MadhurNeural"

VOICE_RATE = "-5%"
VOICE_PITCH = "-10Hz"

ROOT = Path(".")
OUT = ROOT / "output"
FRAMES = ROOT / "frames"
AUDIO = OUT / "audio"

OUT.mkdir(exist_ok=True)
FRAMES.mkdir(exist_ok=True)
AUDIO.mkdir(exist_ok=True)

HISTORY_FILE = ROOT / "story_history.json"
STORY_FILE = OUT / "story.json"
VIDEO_FILE = OUT / "ticks_show_daily.mp4"

BACKGROUNDS = [
    "village", "city", "forest", "room", "market",
    "river", "mountain", "school", "road"
]

ACTIONS = ["talk", "walk", "run", "laugh", "sad", "point", "surprised"]


def run(command):
    subprocess.run(command, check=True)


def get_font(size, bold=False):
    paths = [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    ]

    for path in paths:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)

    return ImageFont.load_default()


def load_history():
    if HISTORY_FILE.exists():
        try:
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return []


def generate_story():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY missing. Add it in GitHub Actions secrets."
        )

    history = load_history()
    previous = [
        item.get("title", "") + " - " + item.get("idea", "")
        for item in history[-15:]
    ]

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    prompt = f"""
You are the original Hindi story writer for TICKS SHOW,
a professional animated stickman storytelling channel.

Create ONE completely original Hindi story for today's episode.
Date: {today}

CATEGORY: MIXED
Choose one suitable genre:
comedy, horror, mystery, suspense, emotional, moral or adventure.

Requirements:
- Story should be entertaining and understandable to Indian viewers.
- Duration target: approximately 90 seconds of Hindi narration.
- Use natural spoken Hindi, not formal textbook Hindi.
- Approximately 165 to 195 Hindi words in total.
- Strong opening hook in the first scene.
- Interesting events, dialogue and a satisfying twist or ending.
- No copied film, TV, book or internet story.
- Keep one recurring main stickman character.
- Give every scene a visually different setting where appropriate.
- Exactly 9 scenes.
- Each scene should have narration of around 17-23 words.
- Make the story flow continuously between scenes.
- Captions must be short and readable.

Do not repeat these previous story ideas:
{json.dumps(previous, ensure_ascii=False)}

Return ONLY valid JSON in this structure:
{{
  "title": "Hindi story title",
  "genre": "genre",
  "idea": "one sentence summary",
  "scenes": [
    {{
      "narration": "Hindi narration",
      "caption": "short Hindi caption",
      "background": "one allowed background",
      "action": "one allowed action"
    }}
  ]
}}

Allowed backgrounds: {BACKGROUNDS}
Allowed actions: {ACTIONS}
"""

    client = genai.Client(api_key=api_key)

    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.95
        )
    )

    story = json.loads(response.text)

    if len(story.get("scenes", [])) != 9:
        raise ValueError("AI did not return exactly 9 scenes.")

    for scene in story["scenes"]:
        if scene.get("background") not in BACKGROUNDS:
            scene["background"] = "village"
        if scene.get("action") not in ACTIONS:
            scene["action"] = "talk"
        if not scene.get("narration") or not scene.get("caption"):
            raise ValueError("A scene is missing narration or caption.")

    story["date"] = today
    STORY_FILE.write_text(
        json.dumps(story, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    history.append({
        "date": today,
        "title": story["title"],
        "idea": story["idea"]
    })

    HISTORY_FILE.write_text(
        json.dumps(history[-30:], ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    return story


async def create_voice(text, path):
    speaker = edge_tts.Communicate(
        text=text,
        voice=VOICE,
        rate=VOICE_RATE,
        pitch=VOICE_PITCH
    )
    await speaker.save(str(path))


def audio_length(path):
    result = subprocess.check_output([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path)
    ])
    return float(result.decode().strip())


def create_background(kind, t, index):
    colors = {
        "village": (235, 177, 100),
        "city": (45, 55, 95),
        "forest": (20, 75, 55),
        "room": (75, 65, 95),
        "market": (180, 105, 65),
        "river": (55, 130, 175),
        "mountain": (95, 115, 145),
        "school": (180, 155, 105),
        "road": (70, 75, 85)
    }

    base = colors.get(kind, (40, 50, 70))
    img = Image.new("RGB", (W, H), base)
    d = ImageDraw.Draw(img, "RGBA")

    # Sky gradient
    for y in range(0, 650, 8):
        blend = y / 650
        color = tuple(
            int(base[i] * (1 - blend * 0.45) + 10 * blend)
            for i in range(3)
        )
        d.rectangle((0, y, W, y + 8), fill=color)

    # Sun / moon
    sun_x = 570 + int(math.sin(t * 0.4) * 12)
    d.ellipse((sun_x-48, 125, sun_x+48, 221),
              fill=(255, 218, 135, 230))

    if kind == "village":
        # Houses, roofs and trees
        for x in (35, 260, 510):
            d.rectangle((x, 430, x+150, 690),
                        fill=(174, 105, 65))
            d.polygon([(x-20, 435), (x+75, 340), (x+170, 435)],
                      fill=(100, 48, 45))
            d.rectangle((x+55, 530, x+100, 690),
                        fill=(75, 43, 30))
        for x in (190, 470, 665):
            d.rectangle((x-8, 460, x+8, 720), fill=(80, 50, 30))
            d.ellipse((x-55, 370, x+55, 510), fill=(40, 115, 60))

    elif kind == "city":
        for i, x in enumerate(range(0, W, 115)):
            height = 250 + ((i * 79) % 300)
            d.rectangle((x, 650-height, x+95, 650),
                        fill=(25, 32, 55))
            for wx in range(x+15, x+85, 25):
                for wy in range(680-height, 620, 55):
                    d.rectangle((wx, wy, wx+10, wy+18),
                                fill=(255, 220, 125, 190))

    elif kind == "forest":
        for x in range(-30, W+80, 110):
            d.rectangle((x, 430, x+22, 850), fill=(75, 45, 30))
            d.ellipse((x-65, 320, x+90, 570),
                      fill=(22, 95, 52))
            d.ellipse((x-40, 270, x+75, 480),
                      fill=(30, 115, 60))

    elif kind == "room":
        d.rectangle((0, 400, W, 850), fill=(180, 150, 125))
        d.rectangle((70, 470, 300, 670), fill=(65, 105, 145))
        d.rectangle((380, 580, 650, 625), fill=(100, 55, 35))
        d.rectangle((420, 625, 445, 790), fill=(70, 40, 30))
        d.rectangle((600, 625, 625, 790), fill=(70, 40, 30))

    elif kind == "market":
        for x in range(20, W, 175):
            d.rectangle((x, 470, x+145, 750), fill=(175, 105, 65))
            d.polygon([(x-10, 470), (x+72, 380), (x+155, 470)],
                      fill=(185, 55, 65))
            d.rectangle((x+15, 535, x+130, 560),
                        fill=(245, 205, 130))

    elif kind == "river":
        d.polygon([(0, 540), (720, 490), (720, 900), (0, 900)],
                  fill=(35, 125, 190))
        for y in range(590, 850, 65):
            d.line((30, y, 650, y-20), fill=(160, 220, 245), width=4)
        d.polygon([(0, 500), (200, 370), (360, 510)],
                  fill=(55, 100, 65))

    elif kind == "mountain":
        d.polygon([(0, 650), (190, 240), (390, 650)],
                  fill=(75, 95, 125))
        d.polygon([(240, 650), (500, 210), (760, 650)],
                  fill=(90, 110, 140))
        d.polygon([(145, 340), (190, 240), (240, 345)],
                  fill=(235, 240, 245))
        d.polygon([(440, 310), (500, 210), (560, 315)],
                  fill=(240, 240, 245))

    elif kind == "school":
        d.rectangle((80, 400, 640, 740), fill=(220, 190, 135))
        d.polygon([(55, 410), (360, 270), (665, 410)],
                  fill=(125, 55, 50))
        d.rectangle((295, 520, 425, 740), fill=(95, 65, 40))
        d.rectangle((140, 465, 245, 560), fill=(80, 145, 185))
        d.rectangle((470, 465, 575, 560), fill=(80, 145, 185))

    elif kind == "road":
        d.polygon([(260, 450), (460, 450), (720, 950), (0, 950)],
                  fill=(55, 55, 60))
        for y in range(520, 900, 120):
            d.rectangle((350, y, 370, y+55), fill=(245, 220, 150))

    # Ground
    d.rectangle((0, 850, W, H), fill=(28, 35, 38, 255))
    d.rectangle((0, 850, W, 870), fill=(110, 135, 100, 255))

    return img


def draw_character(d, t, action):
    cx = 360
    bob = int(math.sin(t * 5) * 10)
    cy = 720 + bob

    white = (250, 250, 255)
    dark = (12, 14, 22)

    # Shadow
    d.ellipse((cx-100, 1110, cx+100, 1140),
              fill=(0, 0, 0, 100))

    # Head
    hy = cy - 70
    d.ellipse((cx-72, hy-72, cx+72, hy+72),
              fill=white, outline=dark, width=7)

    # Face expressions
    if action == "sad":
        d.ellipse((cx-38, hy-20, cx-20, hy+5), fill=dark)
        d.ellipse((cx+20, hy-20, cx+38, hy+5), fill=dark)
        d.arc((cx-28, hy+35, cx+30, hy+80),
              190, 345, fill=dark, width=6)
    elif action == "surprised":
        d.ellipse((cx-40, hy-28, cx-15, hy+5), fill=dark)
        d.ellipse((cx+15, hy-28, cx+40, hy+5), fill=dark)
        d.ellipse((cx-12, hy+25, cx+12, hy+55), fill=dark)
    elif action == "laugh":
        d.arc((cx-48, hy-30, cx-10, hy+10),
              190, 350, fill=dark, width=7)
        d.arc((cx+10, hy-30, cx+48, hy+10),
              190, 350, fill=dark, width=7)
        d.ellipse((cx-25, hy+20, cx+25, hy+60), fill=dark)
    else:
        d.ellipse((cx-38, hy-20, cx-20, hy+5), fill=dark)
        d.ellipse((cx+20, hy-20, cx+38, hy+5), fill=dark)
        d.arc((cx-28, hy+18, cx+28, hy+55),
              5, 175, fill=dark, width=6)

    # Body
    d.line((cx, cy, cx, cy+250), fill=white, width=13)

    swing = int(math.sin(t*5) * 30)

    if action == "point":
        d.line((cx, cy+65, cx-105, cy+155), fill=white, width=13)
        d.line((cx, cy+65, cx+100, cy-35), fill=white, width=13)
        d.line((cx+100, cy-35, cx+180, cy-70), fill=white, width=13)
    elif action == "surprised":
        d.line((cx, cy+65, cx-105, cy-15), fill=white, width=13)
        d.line((cx, cy+65, cx+105, cy-15), fill=white, width=13)
    else:
        d.line((cx, cy+65, cx-105, cy+145+swing), fill=white, width=13)
        d.line((cx, cy+65, cx+105, cy+145-swing), fill=white, width=13)

    step = int(math.sin(t*5) * 24)
    d.line((cx, cy+250, cx-70+step, cy+420), fill=white, width=13)
    d.line((cx, cy+250, cx+70-step, cy+420), fill=white, width=13)
    d.line((cx-70+step, cy+420, cx-125+step, cy+420),
           fill=white, width=13)
    d.line((cx+70-step, cy+420, cx+125-step, cy+420),
           fill=white, width=13)


def wrap_text(draw, text, fnt, max_width):
    words = text.split()
    lines = []
    current = ""

    for word in words:
        test = (current + " " + word).strip()
        if draw.textbbox((0, 0), test, font=fnt)[2] <= max_width:
            current = test
        else:
            if current:
                lines.append(current)
            current = word

    if current:
        lines.append(current)

    return lines[:3]


def render_scene(scene, index, duration, start_frame):
    font_caption = get_font(38, True)
    font_brand = get_font(25, True)

    frames_count = max(1, int(duration * FPS))

    for local_frame in range(frames_count):
        t = local_frame / FPS
        img = create_background(
            scene["background"], t, index
        )
        d = ImageDraw.Draw(img, "RGBA")

        # Brand
        d.rounded_rectangle(
            (28, 30, 250, 85), radius=20,
            fill=(0, 0, 0, 155)
        )
        d.text((48, 42), "TICKS SHOW", font=font_brand,
               fill=(255, 255, 255))

        # Scene caption
        d.rounded_rectangle(
            (25, 125, 695, 305), radius=24,
            fill=(0, 0, 0, 195),
            outline=(255, 255, 255, 120), width=2
        )

        lines = wrap_text(d, scene["caption"], font_caption, 610)
        y = 165
        for line in lines:
            box = d.textbbox((0, 0), line, font=font_caption)
            x = (W - (box[2] - box[0])) // 2
            d.text((x, y), line, font=font_caption,
                   fill=(255, 255, 255))
            y += 52

        draw_character(d, t, scene["action"])

        # Episode number
        d.text((25, 1200), f"DAILY STORY  |  SCENE {index+1}/9",
               font=get_font(22, True), fill=(230, 230, 240))

        frame_path = FRAMES / f"{start_frame + local_frame:06d}.jpg"
        img.save(frame_path, quality=90)


def create_sound_effects(total_duration):
    sample_rate = 44100
    count = int(total_duration * sample_rate)
    samples = [0.0] * count

    # Original short transition swooshes
    for event in range(1, 9):
        start = int((total_duration * event / 9) * sample_rate)
        length = int(0.20 * sample_rate)

        for i in range(length):
            pos = start + i
            if pos >= count:
                break
            u = i / length
            freq = 250 + 650 * u
            envelope = (1-u) ** 2
            samples[pos] += 0.12 * envelope * math.sin(
                2 * math.pi * freq * i / sample_rate
            )

    path = OUT / "effects.wav"
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)

        data = bytearray()
        for value in samples:
            value = max(-1, min(1, value))
            data.extend(
                int(value * 32767).to_bytes(2, "little", signed=True)
            )
        wf.writeframes(data)

    return path


def main():
    print("Creating a fresh original Hindi story...")
    story = generate_story()

    print("Story:", story["title"])
    print("Genre:", story["genre"])

    audio_files = []
    durations = []

    print("Generating Hindi neural voice scene by scene...")

    for i, scene in enumerate(story["scenes"]):
        path = AUDIO / f"scene_{i:02d}.mp3"
        asyncio.run(create_voice(scene["narration"], path))
        audio_files.append(path)
        durations.append(audio_length(path))

    total_duration = sum(durations)
    print("Narration duration:", round(total_duration, 1), "seconds")

    print("Rendering different animated locations...")
    frame_number = 0

    for i, scene in enumerate(story["scenes"]):
        render_scene(
            scene, i, durations[i], frame_number
        )
        frame_number += max(1, int(durations[i] * FPS))

    # Join narration segments in story order
    concat_file = OUT / "audio_list.txt"
    concat_file.write_text(
        "".join(
            f"file '{path.resolve()}'\n"
            for path in audio_files
        ),
        encoding="utf-8"
    )

    voice_joined = OUT / "voice_joined.wav"

    run([
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_file),
        "-c:a", "pcm_s16le",
        str(voice_joined)
    ])

    effects = create_sound_effects(total_duration)
    mixed = OUT / "final_audio.wav"

    run([
        "ffmpeg", "-y",
        "-i", str(voice_joined),
        "-i", str(effects),
        "-filter_complex",
        "[0:a]volume=1.0[v];"
        "[1:a]volume=0.45[s];"
        "[v][s]amix=inputs=2:duration=first:normalize=0[a]",
        "-map", "[a]",
        "-c:a", "pcm_s16le",
        str(mixed)
    ])

    print("Exporting final 9:16 video...")

    run([
        "ffmpeg", "-y",
        "-framerate", str(FPS),
        "-i", str(FRAMES / "%06d.jpg"),
        "-i", str(mixed),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-vf", "scale=720:1280,format=yuv420p",
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-crf", "20",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        str(VIDEO_FILE)
    ])

    print("SUCCESS:", VIDEO_FILE)
    print("Story title:", story["title"])
    print("Video length:", round(total_duration, 1), "seconds")


if __name__ == "__main__":
    main()
