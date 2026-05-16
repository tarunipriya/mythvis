import os, json, requests, textwrap, tempfile, time, re
from pathlib import Path
from groq import Groq
import pyttsx3
from PIL import Image
from io import BytesIO
import urllib.parse

# ── Config ──────────────────────────────────────────────────────────────────
OUTPUT_DIR = Path(__file__).parent.parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

client = Groq(api_key=os.environ.get("GROQ_API_KEY", ""))

STYLE = (
    "Indian epic mythology art style, Mahabharata Ramayana illustration, "
    "dramatic lighting, ancient Indian warriors, vivid colors, "
    "detailed ornamental armor, temple art style, cinematic"
)

NEGATIVE = "modern, photograph, cartoon, anime, ugly, blurry, watermark"

# ── 1. Generate scene script ─────────────────────────────────────────────────
def generate_scenes(incident: str, language: str = "english") -> dict:
    """Ask Groq to break the incident into 5 scenes with prompts & narration."""
    lang_note = {
        "english": "Write all narration in English.",
        "telugu":  "Write all narration in Telugu (తెలుగు script).",
        "both":    "Write narration in English. Also add a 'telugu_narration' field with the same text translated to Telugu (తెలుగు script)."
    }.get(language.lower(), "Write all narration in English.")

    system = (
        "You are an expert Indian mythology storyteller and video scriptwriter. "
        "Return ONLY valid JSON, no markdown, no explanation."
    )

    prompt = f"""
Create a 5-scene short video script for this mythology incident:
"{incident}"

{lang_note}

Return JSON exactly like this (5 scenes):
{{
  "title": "Short dramatic title",
  "epic": "Mahabharata or Ramayana",
  "scenes": [
    {{
      "scene_number": 1,
      "title": "Scene title",
      "image_prompt": "Detailed visual description for AI image generation in {STYLE} — 50 words",
      "narration": "Dramatic narration text for this scene — 2-3 sentences",
      "duration_seconds": 8
    }}
  ]
}}
"""

    resp = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {"role": "system", "content": system},
            {"role": "user",   "content": prompt}
        ],
        temperature=0.8,
        max_tokens=2000
    )

    raw = resp.choices[0].message.content.strip()
    # Strip any accidental markdown fences
    raw = re.sub(r"```json|```", "", raw).strip()
    return json.loads(raw)


# ── 2. Fetch image from Pollinations (free, no key) ──────────────────────────
def fetch_image(prompt: str, scene_num: int, width=768, height=512) -> Path:
    encoded = urllib.parse.quote(f"{prompt}, {STYLE}")
    url = f"https://image.pollinations.ai/prompt/{encoded}?width={width}&height={height}&nologo=true&seed={scene_num*42}"
    
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=60)
            if r.status_code == 200 and r.headers.get("content-type","").startswith("image"):
                img = Image.open(BytesIO(r.content)).convert("RGB")
                # Ensure consistent size
                img = img.resize((768, 512), Image.LANCZOS)
                path = OUTPUT_DIR / f"scene_{scene_num:02d}.jpg"
                img.save(path, "JPEG", quality=90)
                return path
        except Exception as e:
            print(f"  Image attempt {attempt+1} failed: {e}")
            time.sleep(3)
    
    # Fallback: colored placeholder
    return make_placeholder(scene_num)


def make_placeholder(scene_num: int) -> Path:
    colors = ["#1a1a3e","#2d1b4e","#0d2b4e","#3e1a1a","#1a3e1a"]
    from PIL import ImageDraw, ImageFont
    img = Image.new("RGB", (768, 512), colors[scene_num % len(colors)])
    draw = ImageDraw.Draw(img)
    draw.text((384, 256), f"Scene {scene_num}", fill="white", anchor="mm")
    path = OUTPUT_DIR / f"scene_{scene_num:02d}.jpg"
    img.save(path)
    return path


# ── 3. Generate audio narration (pyttsx3 + espeak-ng, works offline) ──────────
def generate_audio(text: str, scene_num: int, lang_code: str = "en") -> Path:
    path = OUTPUT_DIR / f"audio_{scene_num:02d}_{lang_code}.wav"
    engine = pyttsx3.init()
    # Map lang code to espeak voice ID
    voice_map = {"en": "en", "te": "te", "hi": "hi"}
    voice_id = voice_map.get(lang_code, "en")
    # Find matching voice
    voices = engine.getProperty('voices')
    matched = None
    for v in voices:
        lang_str = v.languages[0] if v.languages else ''
        if isinstance(lang_str, bytes): lang_str = lang_str.decode()
        if voice_id in v.id.lower() or voice_id in lang_str.lower():
            matched = v.id
            break
    if matched:
        engine.setProperty('voice', matched)
    engine.setProperty('rate', 155)   # slightly slower = more dramatic
    engine.setProperty('volume', 1.0)
    engine.save_to_file(text, str(path))
    engine.runAndWait()
    engine.stop()
    return path


# ── 4. Assemble video with MoviePy ───────────────────────────────────────────
def assemble_video(scenes_data: dict, image_paths: list, audio_paths: list,
                   output_name: str = "mythvis_output.mp4") -> Path:
    from moviepy.editor import ImageClip, AudioFileClip, concatenate_videoclips

    clips = []
    for i, (scene, img_path, aud_path) in enumerate(zip(scenes_data["scenes"], image_paths, audio_paths)):
        # Load audio to get real duration
        audio = AudioFileClip(str(aud_path))
        duration = max(audio.duration + 1.5, scene.get("duration_seconds", 8))

        # Image clip with audio
        img_clip = (ImageClip(str(img_path))
                    .set_duration(duration)
                    .set_audio(audio))
        clips.append(img_clip)

    final = concatenate_videoclips(clips, method="compose")
    out_path = OUTPUT_DIR / output_name
    final.write_videofile(
        str(out_path),
        fps=24,
        codec="libx264",
        audio_codec="aac",
        logger=None
    )
    return out_path


# ── Master pipeline ───────────────────────────────────────────────────────────
def run_pipeline(incident: str, language: str = "english") -> dict:
    print(f"\n{'='*50}")
    print(f"🎬 MythVis AI — Generating video for:")
    print(f"   '{incident}'")
    print(f"   Language: {language}")
    print(f"{'='*50}\n")

    # Step 1: Script
    print("📜 Step 1/4: Generating scene script...")
    script = generate_scenes(incident, language)
    print(f"   ✅ '{script['title']}' — {len(script['scenes'])} scenes ready")

    # Step 2: Images
    print("\n🎨 Step 2/4: Fetching AI images (Pollinations)...")
    image_paths = []
    for scene in script["scenes"]:
        print(f"   Scene {scene['scene_number']}: {scene['title'][:40]}...")
        path = fetch_image(scene["image_prompt"], scene["scene_number"])
        image_paths.append(path)
        print(f"   ✅ Saved: {path.name}")
        time.sleep(1)  # Be gentle with free API

    # Step 3: Audio
    print("\n🎙️  Step 3/4: Generating narration audio...")
    lang_code = "te" if language.lower() == "telugu" else "en"
    audio_paths = []
    for scene in script["scenes"]:
        narr = scene.get("telugu_narration" if language.lower() == "both" else "narration", scene["narration"])
        # For "both", generate English first
        path = generate_audio(scene["narration"], scene["scene_number"], "en")
        audio_paths.append(path)
        print(f"   ✅ Audio scene {scene['scene_number']}")

        # Also generate Telugu if requested
        if language.lower() in ("telugu", "both"):
            te_narr = scene.get("telugu_narration", scene["narration"])
            generate_audio(te_narr, scene["scene_number"], "te")

    # Step 4: Video
    print("\n🎬 Step 4/4: Assembling video...")
    safe_name = re.sub(r"[^a-z0-9]+", "_", incident.lower())[:40]
    video_path = assemble_video(script, image_paths, audio_paths,
                                output_name=f"mythvis_{safe_name}.mp4")
    print(f"\n✅ Done! Video saved: {video_path}")

    return {
        "success": True,
        "title": script["title"],
        "epic": script["epic"],
        "scenes": len(script["scenes"]),
        "video_path": str(video_path),
        "script": script
    }


if __name__ == "__main__":
    import sys
    incident = sys.argv[1] if len(sys.argv) > 1 else "Abhimanyu enters the Chakravyuha formation"
    lang     = sys.argv[2] if len(sys.argv) > 2 else "english"
    result   = run_pipeline(incident, lang)
    print(json.dumps(result, indent=2, ensure_ascii=False))