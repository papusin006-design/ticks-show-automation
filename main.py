
import os
import math
import subprocess
from PIL import Image, ImageDraw, ImageFont
from gtts import gTTS

W, H = 720, 1280
FPS = 15
OUT = "output"
os.makedirs(OUT, exist_ok=True)

# First Ticks Show original roast episode
lines = [
    "Bhai, tera confidence toh dekho!",
    "Kaam zero, attitude hero!",
    "Gyaan aise deta hai jaise Google ka CEO ho!",
    "Pehle khud kuch kar le, phir duniya ko sikha!",
    "Ticks Show mein swagat hai!"
]

script = " ".join(lines)

print("Generating Hindi voice...")
gTTS(text=script, lang="hi", slow=False).save("voice.mp3")

probe = subprocess.check_output([
    "ffprobe", "-v", "error",
    "-show_entries", "format=duration",
    "-of", "default=noprint_wrappers=1:nokey=1",
    "voice.mp3"
], text=True)

duration = float(probe.strip()) + 1.5
total_frames = int(duration * FPS)

font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"
font = ImageFont.truetype(font_path, 39)
small = ImageFont.truetype(font_path, 30)

def draw_stickman(draw, x, y, t):
    bounce = int(12 * math.sin(t * 5))
    y += bounce

    # Head
    draw.ellipse((x-48, y-190, x+48, y-94),
                 outline="black", width=9)

    # Eyes and smile
    draw.ellipse((x-22, y-158, x-12, y-148), fill="black")
    draw.ellipse((x+12, y-158, x+22, y-148), fill="black")
    draw.arc((x-22, y-145, x+22, y-115),
             0, 180, fill="black", width=5)

    # Body
    draw.line((x, y-94, x, y+75), fill="black", width=10)

    swing = int(35 * math.sin(t * 4))
    draw.line((x, y-50, x-75, y+5+swing),
              fill="black", width=10)
    draw.line((x, y-50, x+75, y+5-swing),
              fill="black", width=10)

    # Legs
    draw.line((x, y+75, x-65, y+165),
              fill="black", width=10)
    draw.line((x, y+75, x+65, y+165),
              fill="black", width=10)

def wrap_text(draw, text, font, max_width):
    words = text.split()
    result, current = [], ""

    for word in words:
        test = current + " " + word if current else word
        if draw.textbbox((0, 0), test, font=font)[2] > max_width:
            result.append(current)
            current = word
        else:
            current = test

    if current:
        result.append(current)

    return result

print("Creating animated Stickman video...")

ffmpeg = subprocess.Popen([
    "ffmpeg", "-y",
    "-f", "rawvideo",
    "-pix_fmt", "rgb24",
    "-s", f"{W}x{H}",
    "-r", str(FPS),
    "-i", "-",
    "-an",
    "-c:v", "libx264",
    "-preset", "ultrafast",
    "-pix_fmt", "yuv420p",
    "silent.mp4"
], stdin=subprocess.PIPE)

try:
    for i in range(total_frames):
        t = i / FPS
        img = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(img)

        d.text((35, 35), "TICKS SHOW", font=font, fill="black")
        d.line((35, 100, 685, 100), fill="black", width=4)

        draw_stickman(d, 360, 610, t)

        index = min(
            int(t / duration * len(lines)),
            len(lines)-1
        )
        caption = lines[index]

        wrapped = wrap_text(d, caption, font, 640)
        y = 960

        for line in wrapped:
            bbox = d.textbbox((0, 0), line, font=font)
            tw = bbox[2] - bbox[0]
            d.text(((W-tw)//2, y), line,
                   font=font, fill="black")
            y += 55

        d.text((250, 1190), "FOLLOW FOR MORE ROASTS",
               font=small, fill="black")

        ffmpeg.stdin.write(img.tobytes())

finally:
    ffmpeg.stdin.close()

if ffmpeg.wait() != 0:
    raise RuntimeError("Video generation failed")

print("Adding Hindi voice...")
subprocess.run([
    "ffmpeg", "-y",
    "-i", "silent.mp4",
    "-i", "voice.mp3",
    "-c:v", "copy",
    "-c:a", "aac",
    "-b:a", "128k",
    "-shortest",
    "-movflags", "+faststart",
    f"{OUT}/ticks_show_ep01.mp4"
], check=True)

print("SUCCESS: Ticks Show video generated!")
