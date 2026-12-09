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

GEMINI_MODEL = "gemini-3.8-flash"


def pick_next_book(books_data, history_data):
    last_cat = history_data.get("last_category")
    candidates = [
        b for b in books_data.get("queue", [])
        if b.get("status") == "pending" and b.get("parts_done", 0) < b.get("parts_total", 1)
    ]
    if not candidates:
        return None

    # Rule: Avoid consecutive videos from the same category
    different_cat = [b for b in candidates if b.get("category") != last_cat]
    return different_cat[0] if different_cat else candidates[0]


def generate_hinglish_script(book, brand):
    api_key = os.environ["GEMINI_API_KEY"]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={api_key}"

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
You are the lead writer for '{brand["channel_name"]}' ({brand["tagline"]}), a movie-recap style Hinglish videobook channel.
Create a complete episode script for:
- Book: "{book["title"]}" by {book["author"]}
- Category: {book["category"]}
- Part: {part_num} of {parts_total}

Rules:
1. Language: Natural, gripping Hinglish (Hindi in Roman script mixed with everyday English words, like a sharp late-night film narrator).
2. Structure: Generate exactly 24 scenes totaling 1,800 to 2,200 words of narration (~13-15 minutes spoken).
3. Hook: Scene 1 must open with a high-stakes curiosity gap in the first 35 seconds.
4. Copyright & Originality: {fiction_rule}
5. Disclaimer: {disclaimer_instruction}
6. Visuals: For each scene, write a concrete English visual_prompt describing a moody noir scene, metaphor, or character action (NO text or words inside the image).

Return ONLY valid JSON matching this schema:
{{
  "youtube_title": "Catchy Hinglish/English title under 68 chars",
  "youtube_description": "SEO description with key takeaways and chapter timestamps placeholder",
  "tags": ["tag1", "tag2", "tag3", "tag4", "tag5", "tag6", "tag7", "tag8", "tag9", "tag10"],
  "thumbnail_prompt": "Dramatic visual metaphor for YouTube thumbnail, no text",
  "scenes": [
    {{
      "scene_id": 1,
      "chapter": "The Hook",
      "narration": "Hinglish narration text...",
      "visual_prompt": "English visual description..."
    }}
  ]
}}
""".strip()

    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.75,
            "responseMimeType": "application/json"
        }
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        raw_resp = json.loads(resp.read().decode("utf-8"))

    text_out = raw_resp["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(text_out)


def make_noir_fallback(seed_idx):
    img = Image.new("RGB", (1280, 720), (18, 18, 18))
    draw = ImageDraw.Draw(img)
    accent = (239, 68, 68)
    offset = (seed_idx * 37) % 240
    draw.rectangle([80 + offset, 120, 1200 - offset, 600], outline=accent, width=3)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return buf.getvalue()


def fetch_noir_image(prompt, style_suffix, seed):
    full_prompt = f"{prompt}, {style_suffix}"
    encoded = urllib.parse.quote(full_prompt, safe="")
    pollinations_key = os.environ.get("POLLINATIONS_API_KEY", "").strip()

    if pollinations_key:
        img_url = (
            f"https://gen.pollinations.ai/image/{encoded}"
            f"?model=flux&width=1280&height=720&seed={seed}&key={urllib.parse.quote(pollinations_key)}"
        )
        headers = {
            "User-Agent": "FolioCaseBot/1.0",
            "Authorization": f"Bearer {pollinations_key}",
        }
    else:
        img_url = (
            f"https://image.pollinations.ai/prompt/{encoded}"
            f"?model=flux&width=1280&height=720&nologo=true&seed={seed}"
        )
        headers = {"User-Agent": "FolioCaseBot/1.0"}

    for attempt in range(3):
        try:
            req = urllib.request.Request(img_url, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
            im = Image.open(io.BytesIO(data)).convert("RGB")
            im = im.resize((1280, 720), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            im.save(out, format="JPEG", quality=90)
            return out.getvalue()
        except Exception as err:
            print(f"[Warn] Image attempt {attempt + 1} failed (seed={seed}): {err}")
            time.sleep(3 * (attempt + 1))

    print(f"[Fallback] Using Recap Noir placeholder for seed={seed}")
    return make_noir_fallback(seed)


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

    # 1. Generate & upload thumbnail base
    thumb_bytes = fetch_noir_image(
        script_data.get("thumbnail_prompt", book["title"]),
        style_suffix,
        seed=9001,
    )
    upsert_bytes(service, "thumbnail_base.jpg", thumb_bytes, "image/jpeg", ep_folder_id)

    # 2. Generate & upload scene visuals
    for idx, scene in enumerate(scenes, start=1):
        img_bytes = fetch_noir_image(
            scene.get("visual_prompt", "dramatic noir shadow silhouette"),
            style_suffix,
            seed=1000 + idx,
        )
        filename = f"scene_{idx:03d}.jpg"
        scene["image_file"] = filename
        upsert_bytes(service, filename, img_bytes, "image/jpeg", ep_folder_id)
        print(f"Uploaded {filename} ({idx}/{len(scenes)})")
        time.sleep(1.5)

    # 3. Save episode metadata + script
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

    # 4. Update state files on Drive
    book["parts_done"] = part_num
    if book["parts_done"] >= book.get("parts_total", 1):
        book["status"] = "buffered"
    history_data["last_category"] = book["category"]

    upsert_json(service, "books.json", books_data, state_id)
    upsert_json(service, "history.json", history_data, state_id)
    print(f"M1 Complete! {episode_id} buffered safely on Google Drive.")


if __name__ == "__main__":
    main()