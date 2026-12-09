import io
import json
import os
import time
import urllib.parse
import urllib.request
from PIL import Image, ImageDraw
from drive_utils import (
    get_drive_service,
    get_or_create_folder,
    read_json,
    upsert_bytes,
    upsert_json,
)

GEMINI_MODEL = "gemini-3.5-flash-lite"


def pick_next_book(books_data, history_data):
    last_cat = history_data.get("last_category")
    candidates = [
        b for b in books_data.get("queue", [])
        if b.get("status") == "pending" and b.get("parts_done", 0) < b.get("parts_total", 1)
    ]
    if not candidates:
        return None

    different_cat = [b for b in candidates if b.get("category") != last_cat]
    return different_cat[0] if different_cat else candidates[0]


def generate_hinglish_script(book, brand):
    api_key = os.environ["GEMINI_API_KEY"]

    part_num = book.get("parts_done", 0) + 1
    parts_total = book.get("parts_total", 1)

    disclaimer_instruction = (
        "Include a brief spoken educational-only finance disclaimer in Scene 1."
        if book.get("requires_disclaimer")
        else "No financial disclaimer needed."
    )
    fiction_rule = (
        "This is a public-domain work; narrate its dramatic arc with psychological commentary."
        if book.get("public_domain")
        else "Do NOT retell scene-by-scene plot or quote sentences; focus on transformative analysis, core mental models, counter-arguments, and 3+ original real-world insights."
    )

    prompt = f"""
You are the lead thriller-documentary scriptwriter for '{brand["channel_name"]}' ({brand["tagline"]}), a movie-recap style Hinglish videobook channel.
Create a complete, emotionally gripping episode script for:
- Book: "{book["title"]}" by {book["author"]}
- Category: {book["category"]}
- Part: {part_num} of {parts_total}

Storytelling & Voice Emotion Rules:
1. Language & Rhythm: Write natural, high-tension Hinglish (Hindi in Roman script mixed with everyday English words) like a charismatic late-night film narrator.
2. Emotional Delivery Cues: Use short punchy sentences (8-16 words), dramatic ellipsis pauses ("..."), rhetorical questions ("Lekin asli twist abhi baaki tha..."), and relatable Indian everyday examples so TTS narration sounds expressive, intense, and human—never flat or academic.
3. Structure: Generate exactly 24 scenes totaling 1,800 to 2,200 words (~13-15 minutes spoken).
4. Cold-Open Hook (Scenes 1-2):
   - Scene 1 (60-80 words): Drop straight into a shocking paradox or high-stakes human dilemma (an animated FolioCase title card plays right after Scene 1).
   - Scene 2 (65-85 words): Escalate the mystery and introduce the book as the case file. Together, Scenes 1 and 2 must also work standalone as a YouTube Short.
5. Lower-Third Chapter Labels: Group scenes into 6-8 punchy chapters using crisp 2-4 word ALL-CAPS titles (e.g., "THE COLD OPEN", "THE HIDDEN TRAP", "RULE 01: ILLUSION", "THE TURNING POINT", "FINAL VERDICT").
6. Short CTA: Write a punchy 1-sentence Hinglish CTA (12-18 words) telling viewers to tap the related video link right above the title to watch the full breakdown.
7. Copyright & Originality: {fiction_rule}
8. Disclaimer: {disclaimer_instruction}
9. Visuals: Write concrete English visual prompts describing moody noir scenes, shadows, or visual metaphors (NO text or words inside any image).

Return ONLY valid JSON matching this schema:
{{
  "youtube_title": "Catchy Hinglish/English title under 68 chars",
  "short_title": "Punchy hook title for YouTube Short under 65 chars",
  "youtube_description": "SEO description with key takeaways",
  "tags": ["tag1", "tag2", "tag3", "tag4", "tag5", "tag6", "tag7", "tag8", "tag9", "tag10"],
  "thumbnail_prompt": "Dramatic visual metaphor for YouTube thumbnail, no text",
  "short_cta": "Poora case aur asli twist samajhne ke liye neeche title ke upar wale link par tap karo.",
  "short_visual_prompts": [
    "Vertical 9:16 moody noir visual 1, no text",
    "Vertical 9:16 moody noir visual 2, no text",
    "Vertical 9:16 moody noir visual 3, no text"
  ],
  "scenes": [
    {{
      "scene_id": 1,
      "chapter": "THE COLD OPEN",
      "narration": "Hinglish narration text with natural pauses...",
      "visual_prompt": "English visual description..."
    }}
  ]
}}
""".strip()

    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "thinkingConfig": {"thinkingLevel": "low"},
        },
    }).encode("utf-8")

    models_to_try = [
        GEMINI_MODEL,
        "gemini-4-hydrogen",
        "gemini-3.6-flash",
        "gemini-3.8-flash",
    ]
    last_err = None
    for idx, model_name in enumerate(models_to_try, start=1):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
        try:
            print(f"Generating script with {model_name} (attempt {idx}/{len(models_to_try)})...")
            req = urllib.request.Request(
                url,
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=240) as resp:
                raw_resp = json.loads(resp.read().decode("utf-8"))
            text_out = raw_resp["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text_out)
        except Exception as err:
            last_err = err
            detail = ""
            if hasattr(err, "read"):
                detail = err.read().decode("utf-8", errors="ignore")[:220]
            print(f"[Warn] Attempt {idx} failed on {model_name}: {err} {detail}")
            time.sleep(5 * idx)

    raise RuntimeError(f"All Gemini script attempts failed: {last_err}")


def make_noir_fallback(seed_idx, width=1280, height=720):
    img = Image.new("RGB", (width, height), (18, 18, 18))
    draw = ImageDraw.Draw(img)
    accent = (239, 68, 68)
    margin_x = int(width * 0.08)
    margin_y = int(height * 0.14)
    offset = (seed_idx * 29) % max(40, margin_x)
    draw.rectangle(
        [margin_x + offset, margin_y, width - margin_x - offset, height - margin_y],
        outline=accent,
        width=3,
    )
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return buf.getvalue()


def fetch_noir_image(prompt, style_suffix, seed, width=1280, height=720):
    aspect_hint = "vertical 9:16 portrait composition" if height > width else "16:9 widescreen"
    clean_suffix = style_suffix.replace("16:9 widescreen", aspect_hint)
    full_prompt = f"{prompt}, {clean_suffix}"
    encoded = urllib.parse.quote(full_prompt, safe="")
    pollinations_key = os.environ.get("POLLINATIONS_API_KEY", "").strip()

    if pollinations_key:
        img_url = (
            f"https://gen.pollinations.ai/image/{encoded}"
            f"?model=flux&width={width}&height={height}&seed={seed}&key={urllib.parse.quote(pollinations_key)}"
        )
        headers = {
            "User-Agent": "FolioCaseBot/1.0",
            "Authorization": f"Bearer {pollinations_key}",
        }
    else:
        img_url = (
            f"https://image.pollinations.ai/prompt/{encoded}"
            f"?model=flux&width={width}&height={height}&nologo=true&seed={seed}"
        )
        headers = {"User-Agent": "FolioCaseBot/1.0"}

    for attempt in range(3):
        try:
            req = urllib.request.Request(img_url, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
            im = Image.open(io.BytesIO(data)).convert("RGB")
            im = im.resize((width, height), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            im.save(out, format="JPEG", quality=90)
            return out.getvalue()
        except Exception as err:
            print(f"[Warn] Image attempt {attempt + 1} failed ({width}x{height}, seed={seed}): {err}")
            time.sleep(3 * (attempt + 1))

    print(f"[Fallback] Using Recap Noir placeholder ({width}x{height}, seed={seed})")
    return make_noir_fallback(seed, width=width, height=height)


def main():
    service = get_drive_service()
    root_id = get_or_create_folder(service, "FolioCase")
    state_id = get_or_create_folder(service, "state", root_id)
    buffer_id = get_or_create_folder(service, "buffer", root_id)

    brand = read_json(service, "brand.json", state_id)
    books_data = read_json(service, "books.json", state_id)
    history_data = read_json(service, "history.json", state_id)

    book = pick_next_book(books_data, history_data)
    if not book:
        print("No pending books in queue. Buffer skipped.")
        return

    part_num = book.get("parts_done", 0) + 1
    episode_id = f"ep_{book['id']}_p{part_num}"
    print(f"Selected: {episode_id} -> {book['title']} ({book['category']})")

    script_data = generate_hinglish_script(book, brand)
    scenes = script_data.get("scenes", [])
    total_words = sum(len(s.get("narration", "").split()) for s in scenes)
    print(f"Generated {len(scenes)} scenes ({total_words} words).")

    ep_folder_id = get_or_create_folder(service, episode_id, buffer_id)
    style_suffix = brand["visual_style_suffix"]

    # 1. Generate & upload 16:9 thumbnail base
    thumb_bytes = fetch_noir_image(
        script_data.get("thumbnail_prompt", book["title"]),
        style_suffix,
        seed=9001,
        width=1280,
        height=720,
    )
    upsert_bytes(service, "thumbnail_base.jpg", thumb_bytes, "image/jpeg", ep_folder_id)

    # 2. Generate & upload 24 widescreen scene visuals (1280x720)
    for idx, scene in enumerate(scenes, start=1):
        img_bytes = fetch_noir_image(
            scene.get("visual_prompt", "dramatic noir shadow silhouette"),
            style_suffix,
            seed=1000 + idx,
            width=1280,
            height=720,
        )
        filename = f"scene_{idx:03d}.jpg"
        scene["image_file"] = filename
        upsert_bytes(service, filename, img_bytes, "image/jpeg", ep_folder_id)
        print(f"Uploaded {filename} ({idx}/{len(scenes)})")
        time.sleep(1.5)

    # 3. Generate & upload 3 vertical 9:16 visuals for YouTube Short (720x1280)
    short_prompts = script_data.get("short_visual_prompts") or [
        s.get("visual_prompt", book["title"]) for s in scenes[:3]
    ]
    short_files = []
    for s_idx in range(1, 4):
        v_prompt = short_prompts[(s_idx - 1) % len(short_prompts)]
        v_bytes = fetch_noir_image(
            v_prompt,
            style_suffix,
            seed=5000 + s_idx,
            width=720,
            height=1280,
        )
        v_name = f"short_{s_idx:03d}.jpg"
        upsert_bytes(service, v_name, v_bytes, "image/jpeg", ep_folder_id)
        short_files.append(v_name)
        print(f"Uploaded vertical Short visual {v_name} ({s_idx}/3)")
        time.sleep(1.5)

    script_data["short_image_files"] = short_files

    # 4. Save episode metadata + script
    package = {
        "episode_id": episode_id,
        "book_id": book["id"],
        "book_title": book["title"],
        "author": book["author"],
        "category": book["category"],
        "part": part_num,
        "parts_total": book.get("parts_total", 1),
        "word_count": total_words,
        "status": "buffered",
        "script": script_data,
    }
    upsert_json(service, "episode.json", package, ep_folder_id)

    # 5. Update state files on Drive
    book["parts_done"] = part_num
    if book["parts_done"] >= book.get("parts_total", 1):
        book["status"] = "buffered"
    history_data["last_category"] = book["category"]

    upsert_json(service, "books.json", books_data, state_id)
    upsert_json(service, "history.json", history_data, state_id)
    print(f"M1 Complete! {episode_id} (long + Short assets) buffered safely on Google Drive.")


if __name__ == "__main__":
    main()
