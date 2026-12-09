import hashlib
import io
import json
import os
import random
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from googleapiclient.errors import HttpError
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from drive_utils import get_drive_service, get_or_create_folder, read_json, upsert_bytes, upsert_json


GEMINI_MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
GEMINI_RETRYABLE_STATUS = {408, 500, 502, 503, 504}
GEMINI_PASS_TIMEOUT = 300
NARRATION_REPAIR_TIMEOUT = 120
DEVANAGARI_LETTER = re.compile(r"[\u0904-\u0939]")
SCRIPT_WORD_RANGE = (1800, 2200)
EPISODE_PATTERN = re.compile(r"ep_(.+)_p([1-9]\d*)")
CHARACTER_IDS = ("char_1", "char_2", "char_3")
ASSET_STYLE = "noir graphic novel, charcoal shadows, crimson accents, no text or watermarks"
DEFAULT_THUMBNAIL_HOOK = "THE HIDDEN LESSON"
DEFAULT_SHORT_CTA = "पूरी कहानी और असली twist के लिए, title के ऊपर related video link पर tap करें।"


def normalize_title(title):
    title = unicodedata.normalize("NFKC", title).casefold().translate(str.maketrans("", "", "'’ʼ"))
    words = re.findall(r"[^\W_]+", title)
    if words and words[0] in {"the", "a", "an"}:
        words = words[1:]
    # Common English spellings of the Tolstoy title are the same book.
    words = ["ilyich" if word in {"ilyitch", "ilich", "ilitch"} else word for word in words]
    if words == ["ivan", "ilyich"]:
        words = ["death", "of", *words]
    return " ".join(words)


def episode_matches(record, book_id, book_title, part):
    episode_id = record.get("episode_id") or ""
    if episode_id == f"ep_{book_id}_p{part}":
        return True
    match = EPISODE_PATTERN.fullmatch(episode_id)
    other_id = record.get("book_id") or (match[1] if match else "")
    other_part = record.get("part") or (int(match[2]) if match else None)
    if other_id and other_id == book_id:
        return other_part is None or other_part == part
    other_title = normalize_title(record.get("book_title") or record.get("title") or "")
    return bool(other_title and other_title == normalize_title(book_title))


def list_episode_folders(service, parent_id):
    page_token = None
    while True:
        page = service.files().list(
            q=f"'{parent_id}' in parents and mimeType = 'application/vnd.google-apps.folder' and trashed = false",
            fields="nextPageToken,files(id,name)", orderBy="name", pageSize=100, pageToken=page_token,
        ).execute()
        yield from page.get("files", [])
        page_token = page.get("nextPageToken")
        if not page_token:
            return


def archive_records(service, archive_id, known_books):
    titles = {book["id"]: book["title"] for book in known_books}
    records = []
    for folder in list_episode_folders(service, archive_id):
        match = EPISODE_PATTERN.fullmatch(folder["name"])
        record = {"episode_id": folder["name"]}
        if match:
            record.update(book_id=match[1], part=int(match[2]), book_title=titles.get(match[1]))
        else:
            record["book_title"] = folder["name"]
        try:
            record.update(read_json(service, "episode.json", folder["id"]))
        except FileNotFoundError:
            pass
        records.append(record)
    return records


def pick_next_book(books_data, history_data, archived=()):
    queue = books_data.get("queue", [])
    blocked = [*history_data.get("uploaded", []), *archived]
    published_titles = {normalize_title(book["title"]) for book in queue if book.get("status") == "published"}
    candidates = [
        book for book in queue
        if book.get("status") == "pending"
        and book.get("parts_done", 0) < book.get("parts_total", 1)
        and normalize_title(book["title"]) not in published_titles
        and not any(
            episode_matches(record, book["id"], book["title"], book.get("parts_done", 0) + 1)
            for record in blocked
        )
    ]
    last_category = history_data.get("last_category")
    return next((book for book in candidates if book.get("category") != last_category), candidates[0] if candidates else None)


def ask_gemini(prompt, validator, *, timeout=GEMINI_PASS_TIMEOUT):
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": 16384},
    }).encode()
    headers = {"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]}
    deadline = time.monotonic() + timeout
    models = GEMINI_MODELS
    failures = {}
    last_error = None
    for attempt in range(2):
        retry_models = []
        for model in models:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                request = urllib.request.Request(url, data=body, headers=headers, method="POST")
                with urllib.request.urlopen(request, timeout=min(150, remaining)) as response:
                    candidate = json.load(response)["candidates"][0]
                if candidate.get("finishReason") != "STOP":
                    raise ValueError(f"Gemini finish reason: {candidate.get('finishReason')}")
                answer = "".join(part["text"] for part in candidate["content"]["parts"] if not part.get("thought"))
                result = json.loads(answer)
                validator(result)
                return result
            except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as error:
                if isinstance(error, urllib.error.HTTPError):
                    if error.code in GEMINI_RETRYABLE_STATUS:
                        retry_models.append(model)
                    error.close()
                elif isinstance(error, (TimeoutError, ConnectionError, urllib.error.URLError)):
                    retry_models.append(model)
                print(f"[Warn] {model} script pass failed: {error}")
                failures[model] = str(error)
                last_error = error
        if attempt == 0 and retry_models and deadline - time.monotonic() > 5:
            print("Retrying Gemini models that reported a temporary failure in 5 seconds.")
            time.sleep(5)
            models = retry_models
        else:
            break
    details = " | ".join(f"{model}: {error}" for model, error in failures.items())
    raise RuntimeError(f"Gemini could not produce a valid script pass ({details})") from last_error


def narration_word_count(narration):
    return sum(any(character.isalnum() for character in word) for word in narration.split())


def scene_list(result, start, end, character_ids, *, require_devanagari=True):
    scenes = result["scenes"]
    if [scene["scene_id"] for scene in scenes] != list(range(start, end + 1)):
        raise ValueError(f"Expected scenes {start}–{end} in order")
    for scene in scenes:
        for field in ("chapter", "narration", "visual_prompt"):
            if not scene[field].strip():
                raise ValueError(f"Scene {scene['scene_id']} is missing {field}")
        if require_devanagari and not DEVANAGARI_LETTER.search(scene["narration"]):
            raise ValueError(f"Scene {scene['scene_id']} needs Devanagari narration")
        ids = scene["character_ids"]
        if not isinstance(ids, list) or not set(ids).issubset(character_ids):
            raise ValueError(f"Scene {scene['scene_id']} uses undefined characters")
    return scenes


def repair_narration_language(scenes, book_title, *, word_range=None):
    affected = [scene for scene in scenes if not DEVANAGARI_LETTER.search(scene["narration"])]
    if not affected:
        return

    scene_ids = [scene["scene_id"] for scene in affected]
    sources = [{key: scene[key] for key in ("scene_id", "chapter", "narration")} for scene in affected]
    length_instruction = "Keep each scene close to its original spoken length."
    if word_range is not None:
        kept_words = sum(
            narration_word_count(scene["narration"]) for scene in scenes if scene["scene_id"] not in scene_ids
        )
        min_words = max(len(affected), word_range[0] - kept_words)
        max_words = word_range[1] - kept_words
        length_instruction += f" All rewritten narrations together must contain {min_words}–{max_words} words."

    def validate_repair(result):
        revisions = result["scenes"]
        if [scene["scene_id"] for scene in revisions] != scene_ids:
            raise ValueError(f"Expected repaired narration for scenes {scene_ids} in order")
        for revision in revisions:
            if not DEVANAGARI_LETTER.search(revision["narration"]):
                raise ValueError(f"Repaired scene {revision['scene_id']} needs Devanagari narration")
        if word_range is not None:
            words = sum(narration_word_count(scene["narration"]) for scene in revisions)
            if not min_words <= words <= max_words:
                raise ValueError(f"Expected {min_words}–{max_words} rewritten words, received {words}")

    print(f"Repairing Devanagari narration for scenes {scene_ids}.")
    repaired = ask_gemini(f"""
Rewrite the narration of the following scenes for a Hinglish episode about {book_title!r}.
Write the spoken sentences in natural Hindi, using Devanagari for every Hindi word. Retain intentional
English terms and names in Roman letters. Translate an English-only sentence into spoken Hindi.
Example: 'Lekin asli twist abhi baaki tha' becomes 'लेकिन असली twist अभी बाकी था।'
Preserve each scene's meaning, hook, sequence of ideas and any spoken disclaimer. {length_instruction}
Return only JSON of the form {{"scenes":[{{"scene_id":1,"narration":"लेकिन असली twist अभी बाकी था।"}}]}}.
Use the input scene IDs in exactly the same order.
Input scenes: {json.dumps(sources, ensure_ascii=False)}
""".strip(), validate_repair, timeout=NARRATION_REPAIR_TIMEOUT)
    for scene, revision in zip(affected, repaired["scenes"]):
        scene["narration"] = revision["narration"]


def normalize_thumbnail_hook(value):
    if isinstance(value, str):
        text = unicodedata.normalize("NFKC", value).replace("’", "'")
        if all(char.isascii() or not char.isalnum() for char in text):
            words = re.findall(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*", text)
            if 3 <= len(words) <= 4 and any(char.isalpha() for word in words for char in word):
                return " ".join(words).upper()
    print("Using the default thumbnail hook.")
    return DEFAULT_THUMBNAIL_HOOK


def generate_hinglish_script(book, brand):
    part_num = book.get("parts_done", 0) + 1
    part_total = book.get("parts_total", 1)
    editorial_rule = (
        "This public-domain story may be retold with original psychological commentary."
        if book.get("public_domain") else
        "Use transformative analysis, counterarguments and original examples. Avoid quoting or retelling the book scene by scene."
    )
    disclaimer = "Include a brief spoken educational-only finance disclaimer in Scene 1." if book.get("requires_disclaimer") else ""
    common = f"""
Write a thriller-documentary Hinglish episode for FolioCase, covering "{book['title']}" by {book['author']},
category {book['category']}.
Part {part_num} of {part_total}. Channel tagline: {brand['tagline']}.
For every scene, begin the narration field with a Hindi phrase in Devanagari. Use Devanagari for all Hindi words
throughout the spoken narration. Keep English terms and names in Roman letters.
Example JSON field: {{"narration":"लेकिन असली twist अभी बाकी था। अब कहानी बदलने वाली थी।"}}
Check each narration field before returning JSON. The cold open in Scene 1 must follow the same rule.
Write for the ear with punchy 8–16-word sentences, dramatic ellipses, rhetorical questions and relatable
Indian examples. {editorial_rule}
Use 6–8 chapters across the full episode with crisp, 2–4-word, uppercase English headings. Reuse the
exact heading for consecutive scenes in a chapter. Write visual prompts in English.
Return only JSON. Scene fields: scene_id (int), chapter, narration, visual_prompt, character_ids (array).
Give concrete visual directions with contrast and a focal subject. Include no typography in the image.
Identify recurring characters via their IDs in the character_ids array. Use [] for abstract scenes.
""".strip()

    def validate_first(result):
        characters = result["characters"]
        ids = [char["id"] for char in characters]
        if ids != list(CHARACTER_IDS[:len(ids)]) or any(not char["appearance"].strip() for char in characters):
            raise ValueError("Use at most three named character IDs in order")
        if len(result["short_visuals"]) != 3:
            raise ValueError("Expected three vertical visuals")
        for visual in result["short_visuals"]:
            short_ids = visual["character_ids"]
            if not visual["visual_prompt"].strip() or not isinstance(short_ids, list) or not set(short_ids).issubset(ids):
                raise ValueError("Invalid Short visual")
        for field in ("youtube_title", "short_title", "youtube_description", "thumbnail_prompt"):
            if not result[field].strip():
                raise ValueError(f"Missing metadata: {field}")
        if not isinstance(result["tags"], list) or not all(isinstance(tag, str) for tag in result["tags"]):
            raise ValueError("Expected a list of tags")
        scene_list(result, 1, 12, ids, require_devanagari=False)

    print("Generating metadata and scenes 1–12.")
    first = ask_gemini(f"""{common}
Generate ONLY scenes 1–12 and metadata. Aim for 950–1,050 words across these 12 scenes.
Scene 1 is a self-contained 65–80 word cold open. Start with a shocking paradox or high-stakes dilemma
that works on its own as a Short. Scene 2 escalates the mystery and introduces the book as the case file.
It should work immediately after the hook in the Short and after a title bumper in the long video. {disclaimer}
Return these top-level keys:
youtube_title (under 68 chars), short_title (under 65 chars), youtube_description, tags,
thumbnail_prompt (strong metaphor), thumbnail_hook (3–4 uppercase English words, e.g. "TIME RUNS OUT"),
short_cta (12–18 words directing viewers to the related video link above the title.
Use Devanagari for Hindi words, as in "{DEFAULT_SHORT_CTA}"),
short_visuals (three objects with visual_prompt and character_ids, composed vertically),
characters (0–3 objects with id and appearance; use char_1, char_2 and char_3 in that order,
only for figures that recur. Include body type, face, hair and wardrobe in appearance),
scenes (array).
""", validate_first)
    repair_narration_language(first["scenes"], book["title"])
    first["thumbnail_hook"] = normalize_thumbnail_hook(first.get("thumbnail_hook"))
    short_cta = first.get("short_cta")
    if not isinstance(short_cta, str) or not DEVANAGARI_LETTER.search(short_cta):
        print("Using the default Devanagari Short CTA.")
        first["short_cta"] = DEFAULT_SHORT_CTA
    character_ids = {char["id"] for char in first["characters"]}
    context = [{"chapter": scene["chapter"], "narration": scene["narration"]} for scene in first["scenes"]]
    print("Generating scenes 13–24.")
    second = ask_gemini(f"""{common}
Continue the first half. Return only {{"scenes":[...]}} for scenes 13–24.
Aim for 950–1,100 spoken words in this half. Close with a clear takeaway and a viewer question.
Only use the locked characters from this list: {json.dumps(first['characters'], ensure_ascii=False)}.
First-half script for continuity: {json.dumps(context, ensure_ascii=False)}
""", lambda result: scene_list(result, 13, 24, character_ids, require_devanagari=False))
    scenes = first["scenes"] + second["scenes"]
    min_words, max_words = SCRIPT_WORD_RANGE
    word_count = sum(narration_word_count(scene["narration"]) for scene in scenes)
    if not min_words <= word_count <= max_words:
        print(f"Adjusting script length in pass 3 ({word_count} words).")
        fixed_words = sum(narration_word_count(scene["narration"]) for scene in scenes[:2])
        target = 2000 - fixed_words

        def validate_revision(result):
            revisions = result["scenes"]
            if [scene["scene_id"] for scene in revisions] != list(range(3, 25)):
                raise ValueError("Expected narration revisions for scenes 3–24")
            if any(not scene["narration"].strip() for scene in revisions):
                raise ValueError("Narration revisions must contain spoken text")
            words = sum(narration_word_count(scene["narration"]) for scene in revisions)
            if not min_words <= words + fixed_words <= max_words:
                raise ValueError(f"Revised script length is {words + fixed_words} words")

        revision = ask_gemini(f"""{common}
Rewrite ONLY narration for scenes 3–24 to total about {target} words across those scenes
(aim for {round(target / 22)} words in each). Add original concrete examples, mechanisms and
consequences when expanding. Preserve the scene topics, visuals and ordering, and avoid
repeating the hook. Return only {{"scenes":[{{"scene_id":3,"narration":"..."}}]}} with all 22 IDs.
Current script: {json.dumps(scenes, ensure_ascii=False)}
""", validate_revision)
        for scene, revised in zip(scenes[2:], revision["scenes"]):
            scene["narration"] = revised["narration"]

    first["scenes"] = scenes
    repair_narration_language(scenes, book["title"], word_range=SCRIPT_WORD_RANGE)
    scene_list(first, 1, 24, character_ids)
    first["short_visual_prompts"] = [visual["visual_prompt"] for visual in first["short_visuals"]]
    return first


def jpeg_bytes(image):
    out = io.BytesIO()
    image.convert("RGB").save(out, format="JPEG", quality=90)
    return out.getvalue()


def make_noir_art(prompt, seed, width, height, portraits=(), portrait=False):
    # Compose an illustrated noir frame at a fixed working scale, then resize.
    rng = random.Random(f"{seed}:{prompt}")
    w, h = round(480 * width / max(width, height)), round(480 * height / max(width, height))
    image = Image.new("RGB", (w, h), (12, 12, 17))
    glow = Image.new("RGB", (w, h))
    glow_draw = ImageDraw.Draw(glow)
    x = rng.uniform(.27, .73) * w
    y = rng.uniform(.25, .52) * h
    r = max(w, h) * .37
    glow_draw.ellipse((x-r, y-r, x+r, y+r), fill=(96, 35, 43))
    image = Image.blend(image, glow.filter(ImageFilter.GaussianBlur(r / 2)), .8)
    draw = ImageDraw.Draw(image)
    draw.polygon([(0, h), (x-w*.08, y), (x+w*.08, y), (w, h)], fill=(31, 27, 33))
    for i in range(12):
        left = i * w / 12
        top = y + rng.uniform(-.05, .45) * h
        if top < h*.84:
            draw.rectangle((left, top, left + w / 16, h*.84), fill=(16, 16, 23))
    draw.line([(0, h*.98), (x, y), (w, h*.98)], fill=(106, 42, 52), width=2)
    for i in range(1, 8):
        line_y = y + (h-y) * (i / 8)**2
        draw.line([(0, line_y), (w, line_y)], fill=(51, 33, 43), width=1)

    if portrait:
        head_w = w * rng.uniform(.21, .28)
        face = (114 + rng.randrange(35), 79 + rng.randrange(22), 72 + rng.randrange(20))
        draw.ellipse((w*.07, h*.62, w*.93, h*1.20), fill=(22, 21, 29), outline=(124, 53, 61), width=2)
        draw.rounded_rectangle(
            (w/2-head_w, h*.2, w/2+head_w, h*.69), radius=w*.17, fill=face, outline=(176, 82, 81), width=2,
        )
        draw.pieslice((w/2-head_w-2, h*.18, w/2+head_w+2, h*.51), 176, 355, fill=(19, 17, 23))
        draw.polygon([(w*.49, h*.33), (w*.30, h*.45), (w*.32, h*.58), (w*.48, h*.68)], fill=(63, 43, 48))
        for eye_x in (.40, .57):
            draw.line([(w*eye_x, h*.44), (w*(eye_x+.06), h*.435)], fill=(36, 24, 29), width=2)
        draw.line([(w*.43, h*.60), (w*.57, h*.59)], fill=(54, 32, 37), width=2)
    elif portraits:
        card_width = min(int(w*.35), int(w*.77 / len(portraits)))
        card_height = int(h*.57)
        for index, data in enumerate(portraits):
            with Image.open(io.BytesIO(data)) as ref:
                card = ImageOps.fit(ref, (card_width, card_height))
            left = (w - len(portraits)*card_width)//2 + index*card_width
            top = int(h*.17)
            image.paste(card, (left, top))
            draw.rectangle((left, top, left+card_width-1, top+card_height-1), outline=(145, 53, 64), width=2)
    else:
        cx, cy = w * rng.uniform(.35, .65), h * .46
        radius = min(w, h) * .16
        motif = next((word for word in ("clock", "mirror", "stairs", "door", "book", "coin", "window")
                      if word in prompt.lower()), "")
        if motif in {"clock", "coin", "mirror"}:
            draw.ellipse((cx-radius, cy-radius*1.2, cx+radius, cy+radius*1.2),
                         fill=(32, 24, 31), outline=(192, 101, 97), width=3)
            draw.line([(cx, cy-radius*.75), (cx, cy), (cx+radius*.64, cy+radius*.24)], fill=(232, 181, 153), width=2)
        elif motif in {"door", "window", "book"}:
            draw.rectangle((cx-radius, cy-radius*1.5, cx+radius, cy+radius*1.5),
                           fill=(56, 38, 46), outline=(187, 93, 92), width=3)
            draw.line([(cx, cy-radius*1.5), (cx, cy+radius*1.5)], fill=(228, 144, 126), width=2)
        else:
            for i in range(4):
                arc = radius * (1 + i * .30)
                draw.arc((cx-arc, cy-arc, cx+arc, cy+arc), 192+i*10, 350-i*13,
                         fill=(171-i*24, 72-i*8, 79-i*7), width=2)
            draw.polygon([(cx, cy-radius*.7), (cx+radius*.68, cy), (cx, cy+radius*.92),
                          (cx-radius*.62, cy)], fill=(74, 39, 49), outline=(205, 108, 98))

    return jpeg_bytes(image.resize((width, height), Image.Resampling.LANCZOS))


def fetch_noir_image(prompt, style, seed, width, height, model, key, reference_url=None):
    aspect = "vertical 9:16 portrait" if height > width else "16:9 widescreen"
    full_prompt = f"{prompt}, {style.replace('16:9 widescreen', aspect)}, {aspect}"
    query = {"model": model, "width": width, "height": height, "seed": seed}
    if reference_url:
        query["image"] = reference_url
    url = f"https://gen.pollinations.ai/image/{urllib.parse.quote(full_prompt, safe='')}?{urllib.parse.urlencode(query)}"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "User-Agent": "FolioCaseBot/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=28) as response:
            with Image.open(io.BytesIO(response.read())) as source:
                return jpeg_bytes(ImageOps.fit(source.convert("RGB"), (width, height)))
    except (OSError, ValueError) as error:
        print(f"[Warn] {model} image unavailable for seed {seed}: {type(error).__name__}")
        if isinstance(error, urllib.error.HTTPError) and error.code in {401, 402, 403, 429}:
            raise
        return None


def public_reference_url(service, file_id):
    permissions = service.permissions().list(fileId=file_id, fields="permissions(type, role)").execute()
    if not any(permission["type"] == "anyone" for permission in permissions.get("permissions", [])):
        service.permissions().create(
            fileId=file_id, body={"type": "anyone", "role": "reader", "allowFileDiscovery": False},
        ).execute()
    return f"https://lh3.googleusercontent.com/d/{file_id}"


def upload_visuals(service, folder_id, script, brand, episode_id):
    style = brand.get("visual_style_suffix", ASSET_STYLE)
    settings = brand.get("visuals", {})
    key = os.environ.get("POLLINATIONS_API_KEY", "").strip()
    premium = bool(key and settings.get("premium_thumbnail") is True)
    flux = bool(key and settings.get("allow_metered_flux") is True)
    kontext = bool(key and settings.get("allow_metered_kontext") is True)
    seed_base = int.from_bytes(hashlib.sha256(episode_id.encode()).digest()[:3], "big")
    deadline = time.monotonic() + 360

    def remote(prompt, seed, width, height, model, reference_url=None):
        nonlocal key
        if key and time.monotonic() < deadline:
            try:
                return fetch_noir_image(prompt, style, seed, width, height, model, key, reference_url)
            except urllib.error.HTTPError as error:
                print(f"[Warn] Pollinations stopped for this episode (HTTP {error.code}).")
                key = ""
        return None

    characters = {character["id"]: character["appearance"] for character in script["characters"]}
    portraits = {}
    references = {}

    def share_reference(ids, file_id):
        try:
            references[ids] = public_reference_url(service, file_id)
        except (HttpError, OSError) as error:
            references[ids] = None
            print(f"[Warn] Could not share {'/'.join(ids)}; using local portraits: {type(error).__name__}")

    for index, (char_id, appearance) in enumerate(characters.items(), start=1):
        char_seed = seed_base + 300 + index
        prompt = f"Head and shoulders portrait of {appearance}, looking at the camera"
        portrait = remote(prompt, char_seed, 640, 640, "flux") if flux else None
        portraits[char_id] = portrait or make_noir_art(prompt, char_seed, 640, 640, portrait=True)
        file_id = upsert_bytes(service, f"ref_{char_id}.jpg", portraits[char_id], "image/jpeg", folder_id)
        if kontext and key:
            share_reference((char_id,), file_id)

    thumb_prompt = f"{script['thumbnail_prompt']}, strong key art, clear lower-left space for typography"
    thumb = remote(thumb_prompt, seed_base + 900, 1280, 720, "gptimage") if premium else None
    if thumb is None and flux:
        thumb = remote(thumb_prompt, seed_base + 900, 1280, 720, "flux")
    upsert_bytes(service, "thumbnail_base.jpg", thumb or make_noir_art(thumb_prompt, seed_base+900, 1280, 720),
                 "image/jpeg", folder_id)

    def save_scene(visual, filename, seed, width, height):
        char_ids = tuple(sorted(set(visual["character_ids"])))
        prompt = visual["visual_prompt"]
        picture = None
        if char_ids and kontext and key and time.monotonic() < deadline:
            if len(char_ids) > 1 and char_ids not in references:
                # Kontext takes one input image. Put the locked portraits in reading order.
                size = 384
                sheet_height = 512 if len(char_ids) == 3 else size
                sheet = Image.new("RGB", (size * len(char_ids), sheet_height), (16, 16, 23))
                for index, char_id in enumerate(char_ids):
                    with Image.open(io.BytesIO(portraits[char_id])) as portrait:
                        start = (size * index, (sheet_height - size) // 2)
                        sheet.paste(ImageOps.fit(portrait.convert("RGB"), (size, size)), start)
                name = f"ref_{'_'.join(char_ids)}.jpg"
                file_id = upsert_bytes(service, name, jpeg_bytes(sheet), "image/jpeg", folder_id)
                share_reference(char_ids, file_id)
            if reference_url := references.get(char_ids):
                descriptions = " ".join(f"{char_id}: {characters[char_id]}." for char_id in char_ids)
                picture = remote(
                    f"{prompt}. Preserve each subject's face, hair and wardrobe from the reference portrait "
                    f"(left to right for multiple subjects). Compose one scene. {descriptions}",
                    seed, width, height, "kontext", reference_url,
                )
        elif not char_ids and flux:
            picture = remote(prompt, seed, width, height, "flux")
        if not picture:
            picture = make_noir_art(prompt, seed, width, height, [portraits[char_id] for char_id in char_ids])
        upsert_bytes(service, filename, picture, "image/jpeg", folder_id)

    for scene in script["scenes"]:
        index = scene["scene_id"]
        scene["image_file"] = f"scene_{index:03d}.jpg"
        save_scene(scene, scene["image_file"], seed_base + index, 1280, 720)
    script["short_image_files"] = []
    for index, visual in enumerate(script.pop("short_visuals"), start=1):
        filename = f"short_{index:03d}.jpg"
        save_scene(visual, filename, seed_base + 100 + index, 720, 1280)
        script["short_image_files"].append(filename)


def main():
    service = get_drive_service()
    root_id = get_or_create_folder(service, "FolioCase")
    state_id = get_or_create_folder(service, "state", root_id)
    buffer_id = get_or_create_folder(service, "buffer", root_id)
    archive_id = get_or_create_folder(service, "archive", root_id)

    brand = read_json(service, "brand.json", state_id)
    books_data = read_json(service, "books.json", state_id)
    history_data = read_json(service, "history.json", state_id)
    archived = archive_records(service, archive_id, books_data.get("queue", []))
    book = pick_next_book(books_data, history_data, archived)
    if not book:
        print("No eligible pending book. Buffer skipped.")
        return

    part_num = book.get("parts_done", 0) + 1
    episode_id = f"ep_{book['id']}_p{part_num}"
    print(f"Selected: {episode_id} — {book['title']} ({book['category']})")
    ep_folder_id = get_or_create_folder(service, episode_id, buffer_id)
    try:
        package = read_json(service, "episode.json", ep_folder_id)
    except FileNotFoundError:
        package = None
    if package is None:
        script = generate_hinglish_script(book, brand)
        upload_visuals(service, ep_folder_id, script, brand, episode_id)
        package = {
            "episode_id": episode_id, "book_id": book["id"], "book_title": book["title"],
            "author": book["author"], "category": book["category"], "part": part_num,
            "parts_total": book.get("parts_total", 1), "status": "buffered", "script": script,
            "word_count": sum(narration_word_count(scene["narration"]) for scene in script["scenes"]),
        }
        upsert_json(service, "episode.json", package, ep_folder_id)

    # Re-read just before updating so a render or queue replenishment during generation is retained.
    books_data = read_json(service, "books.json", state_id)
    for queued in books_data["queue"]:
        if queued["id"] == book["id"] and queued.get("status") == "pending":
            queued["parts_done"] = max(part_num, queued.get("parts_done", 0))
            if queued["parts_done"] >= queued.get("parts_total", 1):
                queued["status"] = "buffered"
            break
    upsert_json(service, "books.json", books_data, state_id)
    history_data = read_json(service, "history.json", state_id)
    history_data["last_category"] = book["category"]
    upsert_json(service, "history.json", history_data, state_id)
    print(f"Buffered {episode_id} ({package.get('word_count', 'unknown')} words).")


if __name__ == "__main__":
    main()
