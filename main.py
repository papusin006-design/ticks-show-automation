
import os
import json
import math
import random
import subprocess
import urllib.request
import urllib.error
from pathlib import Path
from datetime import datetime, timezone

from PIL import Image, ImageDraw, ImageFont, ImageFilter
from google import genai
from google.genai import types

# ================= SETTINGS =================

W, H, FPS = 720, 1280, 24
MODEL = "gemini-3.8-flash"
ELEVEN_MODEL = "eleven_multilingual_v2"

ROOT = Path(".")
OUT = ROOT / "output"
FRAMES = ROOT / "frames"
AUDIO = OUT / "audio"

for folder in [OUT, FRAMES, AUDIO]:
    folder.mkdir(parents=True, exist_ok=True)

STORY_FILE = OUT / "story.json"
VIDEO_FILE = OUT / "ticks_show_daily.mp4"
HISTORY_FILE = ROOT / "story_history.json"

BACKGROUNDS = [
    "village", "city", "forest", "room", "market",
    "river", "mountain", "school", "road"
]

ACTIONS = [
    "talk", "walk", "run", "laugh",
    "sad", "point", "surprised"
]


def run(command):
    subprocess.run(command, check=True)


def font(size, bold=False):
    paths = [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    ]
    for p in paths:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def history():
    try:
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


# ================= STORY GENERATION =================

def generate_story():
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("Missing GEMINI_API_KEY")

    old = history()
    previous = [
        x.get("title", "") + " " + x.get("idea", "")
        for x in old[-15:]
    ]

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    prompt = f"""
You write original Hindi stories for TICKS SHOW.

Create a fresh, entertaining story for Indian YouTube Shorts viewers.

Genre: mixed. Choose comedy, horror, mystery, suspense,
emotional, moral or adventure.

Requirements:
- Around 90 seconds narration.
- Exactly 9 connected scenes.
- Around 17-23 Hindi words per scene.
- Natural spoken Hindi and engaging dialogue.
- Strong hook in the first scene.
- Surprising and satisfying ending.
- One consistent main stickman character.
- Visually distinct locations.
- Short Hindi captions.
- Completely original story.

Avoid repeating:
{json.dumps(previous, ensure_ascii=False)}

Allowed backgrounds: {BACKGROUNDS}
Allowed actions: {ACTIONS}

Return only valid JSON:
{{
"title":"Hindi title",
"genre":"genre",
"idea":"short summary",
"scenes":[
{{
"narration":"Hindi narration",
"caption":"short Hindi caption",
"background":"village",
"action":"talk"
}}
]
}}
"""

    client = genai.Client(api_key=key)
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
        raise ValueError("Story must contain exactly 9 scenes")

    for scene in story["scenes"]:
        if scene.get("background") not in BACKGROUNDS:
            scene["background"] = "village"
        if scene.get("action") not in ACTIONS:
            scene["action"] = "talk"
        if not scene.get("narration") or not scene.get("caption"):
            raise ValueError("Scene text is missing")

    story["date"] = today

    STORY_FILE.write_text(
        json.dumps(story, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    old.append({
        "date": today,
        "title": story["title"],
        "idea": story["idea"]
    })

    HISTORY_FILE.write_text(
        json.dumps(old[-30:], ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    return story


# ================= ELEVENLABS VOICE =================

def create_voice(text, path, previous_text=""):
    key = os.environ.get("ELEVENLABS_API_KEY")
    voice_id = os.environ.get("ELEVENLABS_VOICE_ID")

    if not key or not voice_id:
        raise RuntimeError("ElevenLabs GitHub secrets are missing")

    url = (
        "https://api.elevenlabs.io/v1/text-to-speech/"
        + voice_id
        + "?output_format=mp3_44100_128"
    )

    payload = {
        "text": text,
        "model_id": ELEVEN_MODEL,
        "voice_settings": {
            "stability": 0.48,
            "similarity_boost": 0.80,
            "style": 0.20,
            "use_speaker_boost": True
        }
    }

    if previous_text:
        payload["previous_text"] = previous_text

    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "xi-api-key": key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=180) as response:
            audio = response.read()

        if not audio:
            raise RuntimeError("Empty ElevenLabs audio")

        path.write_bytes(audio)
        print("Voice generated:", path.name)

    except urllib.error.HTTPError as e:
        details = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"ElevenLabs error {e.code}: {details[:800]}"
        )


def audio_length(path):
    result = subprocess.check_output([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path)
    ])
    return float(result.decode().strip())


# ================= CINEMATIC BACKGROUNDS =================

def background(kind, t, scene_index):
    palettes = {
        "village": (170, 105, 65),
        "city": (25, 35, 75),
        "forest": (15, 55, 42),
        "room": (65, 48, 82),
        "market": (150, 75, 45),
        "river": (25, 95, 145),
        "mountain": (65, 85, 115),
        "school": (145, 115, 75),
        "road": (45, 48, 60)
    }

    base = palettes.get(kind, (30, 40, 60))
    img = Image.new("RGB", (W, H), base)
    d = ImageDraw.Draw(img, "RGBA")

    # Atmospheric sky gradient
    for y in range(0, 900, 5):
        f = y / 900
        col = tuple(
            int(base[i] * (1 - f * .45) + 5 * f)
            for i in range(3)
        )
        d.rectangle((0, y, W, y + 5), fill=col)

    # Atmospheric sun/moon
    sx = 560 + int(math.sin(t * .2) * 18)
    d.ellipse(
        (sx-55, 140, sx+55, 250),
        fill=(255, 210, 145, 180)
    )

    if kind == "village":
        for x in [20, 260, 510]:
            d.rectangle((x, 450, x+155, 790),
                        fill=(175, 100, 65))
            d.polygon(
                [(x-20, 455), (x+75, 345), (x+175, 455)],
                fill=(80, 40, 42)
            )
            d.rectangle((x+60, 570, x+105, 790),
                        fill=(55, 35, 28))
        for x in [170, 470, 680]:
            d.rectangle((x-10, 460, x+10, 850),
                        fill=(70, 42, 28))
            d.ellipse((x-65, 340, x+70, 560),
                      fill=(28, 100, 52))

    elif kind == "city":
        for i, x in enumerate(range(-20, W, 100)):
            height = 260 + (i * 79) % 330
            d.rectangle(
                (x, 850-height, x+85, 850),
                fill=(18, 25, 45)
            )
            for wx in range(x+12, x+80, 23):
                for wy in range(850-height+30, 820, 50):
                    d.rectangle(
                        (wx, wy, wx+9, wy+17),
                        fill=(255, 205, 100, 190)
                    )

    elif kind == "forest":
        for x in range(-30, 800, 100):
            d.rectangle((x, 430, x+25, 900),
                        fill=(60, 35, 22))
            d.ellipse((x-75, 280, x+100, 580),
                      fill=(15, 80, 42))
            d.ellipse((x-55, 230, x+80, 510),
                      fill=(20, 105, 52))

    elif kind == "room":
        d.rectangle((0, 450, W, 850), fill=(145, 112, 105))
        d.rectangle((65, 490, 300, 690), fill=(45, 90, 135))
        d.rectangle((390, 620, 650, 670), fill=(90, 48, 28))
        d.rectangle((420, 670, 445, 830), fill=(55, 30, 20))
        d.rectangle((600, 670, 625, 830), fill=(55, 30, 20))

    elif kind == "market":
        for x in range(0, W, 170):
            d.rectangle((x+10, 470, x+150, 790),
                        fill=(160, 90, 50))
            d.polygon(
                [(x, 475), (x+80, 365), (x+160, 475)],
                fill=(170, 42, 58)
            )

    elif kind == "river":
        d.polygon(
            [(0, 550), (720, 490), (720, 940), (0, 940)],
            fill=(25, 110, 175)
        )
        for y in range(610, 900, 65):
            d.line((20, y, 690, y-30),
                   fill=(150, 210, 240), width=4)

    elif kind == "mountain":
        d.polygon(
            [(0, 750), (180, 260), (400, 750)],
            fill=(65, 85, 115)
        )
        d.polygon(
            [(250, 750), (500, 210), (780, 750)],
            fill=(80, 100, 130)
        )
        d.polygon(
            [(135, 380), (180, 260), (230, 385)],
            fill=(235, 240, 245)
        )

    elif kind == "school":
        d.rectangle((75, 430, 645, 810),
                    fill=(205, 175, 125))
        d.polygon(
            [(50, 440), (360, 290), (670, 440)],
            fill=(110, 45, 45)
        )
        d.rectangle((300, 570, 420, 810),
                    fill=(75, 50, 32))

    elif kind == "road":
        d.polygon(
            [(250, 450), (470, 450), (780, 1000), (-60, 1000)],
            fill=(42, 43, 48)
        )
        for y in range(550, 900, 120):
            d.rectangle((350, y, 370, y+55),
                        fill=(240, 215, 145))

    # Foreground ground
    d.rectangle((0, 900, W, H), fill=(20, 25, 30))
    d.rectangle((0, 900, W, 920), fill=(75, 105, 70))

    # Cinematic vignette
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rectangle((0, 0, W, 75), fill=(0, 0, 0, 85))
    od.rectangle((0, H-120, W, H), fill=(0, 0, 0, 95))
    img = Image.alpha_composite(img.convert("RGBA"), overlay)
    return img.convert("RGB")


# ================= CHARACTER ANIMATION =================

def draw_character(draw, t, action, scene_index):
    cx = 360
    bob = int(math.sin(t * 5) * 9)

    if action == "run":
        bob += int(abs(math.sin(t * 9)) * 18)

    cy = 730 + bob
    white = (248, 249, 255)
    dark = (12, 14, 22)

    # Character shadow
    draw.ellipse(
        (cx-100, 1120, cx+100, 1150),
        fill=(0, 0, 0, 110)
    )

    hy = cy - 70

    # Head
    draw.ellipse(
        (cx-73, hy-73, cx+73, hy+73),
        fill=white,
        outline=dark,
        width=8
    )

    # Eyes
    if action == "sad":
        draw.ellipse((cx-40, hy-20, cx-20, hy+5), fill=dark)
        draw.ellipse((cx+20, hy-20, cx+40, hy+5), fill=dark)
        draw.arc((cx-30, hy+25, cx+30, hy+85),
                 190, 345, fill=dark, width=7)

    elif action == "surprised":
        draw.ellipse((cx-42, hy-30, cx-14, hy+5), fill=dark)
        draw.ellipse((cx+14, hy-30, cx+42, hy+5), fill=dark)
        draw.ellipse((cx-13, hy+25, cx+13, hy+60), fill=dark)

    elif action == "laugh":
        draw.arc((cx-45, hy-30, cx-10, hy+15),
                 190, 350, fill=dark, width=7)
        draw.arc((cx+10, hy-30, cx+45, hy+15),
                 190, 350, fill=dark, width=7)
        draw.ellipse((cx-27, hy+20, cx+27, hy+60), fill=dark)

    else:
        draw.ellipse((cx-38, hy-20, cx-20, hy+5), fill=dark)
        draw.ellipse((cx+20, hy-20, cx+38, hy+5), fill=dark)
        draw.arc((cx-28, hy+20, cx+28, hy+55),
                 5, 175, fill=dark, width=6)

    # Body
    draw.line((cx, cy, cx, cy+245), fill=white, width=15)

    swing = int(math.sin(t*5) * 35)

    if action == "point":
        draw.line((cx, cy+65, cx-100, cy+155),
                  fill=white, width=14)
        draw.line((cx, cy+65, cx+95, cy-30),
                  fill=white, width=14)
        draw.line((cx+95, cy-30, cx+180, cy-65),
                  fill=white, width=14)

    elif action == "surprised":
        draw.line((cx, cy+65, cx-105, cy-20),
                  fill=white, width=14)
        draw.line((cx, cy+65, cx+105, cy-20),
                  fill=white, width=14)

    else:
        draw.line(
            (cx, cy+65, cx-105, cy+145+swing),
            fill=white, width=14
        )
        draw.line(
            (cx, cy+65, cx+105, cy+145-swing),
            fill=white, width=14
        )

    step = int(math.sin(t*5)*30)

    draw.line(
        (cx, cy+245, cx-70+step, cy+420),
        fill=white, width=15
    )
    draw.line(
        (cx, cy+245, cx+70-step, cy+420),
        fill=white, width=15
    )
    draw.line(
        (cx-70+step, cy+420, cx-125+step, cy+420),
        fill=white, width=15
    )
    draw.line(
        (cx+70-step, cy+420, cx+125-step, cy+420),
        fill=white, width=15
    )


# ================= SUBTITLES =================

def wrap_text(draw, text, fnt, width):
    words = text.split()
    lines = []
    current = ""

    for word in words:
        test = (current + " " + word).strip()
        if draw.textbbox((0, 0), test, font=fnt)[2] <= width:
            current = test
        else:
            if current:
                lines.append(current)
            current = word

    if current:
        lines.append(current)

    return lines[:3]


def render_scene(scene, index, duration, start_frame):
    caption_font = font(38, True)
    brand_font = font(26, True)
    small_font = font(22, True)

    count = max(1, round(duration * FPS))

    for frame in range(count):
        t = frame / FPS

        img = background(
            scene["background"], t, index
        ).convert("RGBA")

        # Slight cinematic camera movement
        zoom = 1.0 + 0.008 * math.sin(t * 0.8)
        nw, nh = int(W * zoom), int(H * zoom)
        img = img.resize((nw, nh), Image.Resampling.LANCZOS)
        left = (nw-W)//2
        top = (nh-H)//2
        img = img.crop((left, top, left+W, top+H))

        d = ImageDraw.Draw(img, "RGBA")

        # Brand
        d.rounded_rectangle(
            (25, 28, 250, 88),
            radius=20,
            fill=(0, 0, 0, 170)
        )
        d.text(
            (45, 42),
            "TICKS SHOW",
            font=brand_font,
            fill=(255, 255, 255)
        )

        # Scene caption
        d.rounded_rectangle(
            (25, 125, 695, 310),
            radius=25,
            fill=(0, 0, 0, 195),
            outline=(255, 255, 255, 120),
            width=2
        )

        lines = wrap_text(
            d, scene["caption"], caption_font, 610
        )

        y = 165
        for line in lines:
            box = d.textbbox((0, 0), line, font=caption_font)
            x = (W-(box[2]-box[0]))//2
            d.text(
                (x, y),
                line,
                font=caption_font,
                fill=(255, 255, 255)
            )
            y += 52

        draw_character(
            d, t, scene["action"], index
        )

        d.text(
            (25, 1200),
            f"DAILY STORY  |  SCENE {index+1}/9",
            font=small_font,
            fill=(235, 235, 245)
        )

        frame_path = FRAMES / f"{start_frame+frame:06d}.jpg"
        img.convert("RGB").save(
            frame_path,
            quality=92
        )

    return count


# ================= SOUND DESIGN =================

def make_ambience(duration):
    # Original low-volume atmospheric sound bed.
    path = OUT / "ambience.wav"

    run([
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", "anoisesrc=color=pink:amplitude=0.018:sample_rate=44100",
        "-t", str(duration),
        "-af", "lowpass=f=350,volume=0.65",
        "-ac", "2",
        str(path)
    ])

    return path


def make_swoosh(duration):
    path = OUT / "swoosh.wav"

    run([
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", "sine=frequency=500:sample_rate=44100",
        "-t", str(duration),
        "-af",
        "afade=t=in:st=0:d=0.03,"
        "afade=t=out:st=0.12:d=0.12,"
        "volume=0.08",
        str(path)
    ])

    return path


# ================= FINAL VIDEO =================

def main():
    print("TICKS SHOW PRODUCTION STARTED")

    story = generate_story()

    print("Story:", story["title"])
    print("Genre:", story["genre"])

    # Clear old frames to prevent stale frames in export.
    for f in FRAMES.glob("*.jpg"):
        f.unlink()

    audio_files = []
    durations = []
    previous_text = ""

    print("Generating ElevenLabs Hindi narration...")

    for i, scene in enumerate(story["scenes"]):
        path = AUDIO / f"scene_{i:02d}.mp3"

        create_voice(
            scene["narration"],
            path,
            previous_text
        )

        audio_files.append(path)
        durations.append(audio_length(path))
        previous_text = scene["narration"]

    total_duration = sum(durations)

    print("Voice duration:", round(total_duration, 2))

    # Render every scene
    frame_number = 0

    print("Rendering animated scenes...")

    for i, scene in enumerate(story["scenes"]):
        count = render_scene(
            scene,
            i,
            durations[i],
            frame_number
        )
        frame_number += count

    # Concatenate voice files
    concat_file = OUT / "audio_list.txt"

    concat_file.write_text(
        "".join(
            f"file '{p.resolve()}'\n"
            for p in audio_files
        ),
        encoding="utf-8"
    )

    voice_joined = OUT / "voice_joined.wav"

    run([
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat_file),
        "-c:a", "pcm_s16le",
        str(voice_joined)
    ])

    # Sound design
    ambience = make_ambience(total_duration)
    swoosh = make_swoosh(total_duration)

    # Mix narration and ambience
    final_audio = OUT / "final_audio.wav"

    run([
        "ffmpeg", "-y",
        "-i", str(voice_joined),
        "-stream_loop", "-1",
        "-i", str(ambience),
        "-i", str(swoosh),
        "-filter_complex",
        "[0:a]volume=1.0[v];"
        "[1:a]volume=0.16[bg];"
        "[2:a]volume=0.25[fx];"
        "[v][bg][fx]amix=inputs=3:"
        "duration=first:normalize=0[a]",
        "-map", "[a]",
        "-c:a", "pcm_s16le",
        str(final_audio)
    ])

    print("Exporting final Shorts video...")

    run([
        "ffmpeg", "-y",
        "-framerate", str(FPS),
        "-i", str(FRAMES / "%06d.jpg"),
        "-i", str(final_audio),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-vf", "scale=720:1280,format=yuv420p",
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "19",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        str(VIDEO_FILE)
    ])

    print("SUCCESS:", VIDEO_FILE)
    print("TITLE:", story["title"])
    print("DURATION:", round(total_duration, 2))


if __name__ == "__main__":
    main()
            
