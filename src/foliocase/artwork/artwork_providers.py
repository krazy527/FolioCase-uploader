"""Image provider requests, reference preparation and access checks."""

import base64
import hashlib
import http.client
import io
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from uuid import uuid4

from PIL import Image, ImageOps

from foliocase.services import cost_receipt as cost
from foliocase.artwork.visual_direction import (
    ART_SURFACES, HAND_FRAMING, category_cinematography, compact_text, thumbnail_composition,
)


FLUX_MODEL = "black-forest-labs/flux.1-schnell"
CLOUDFLARE_FLUX_MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
CLOUDFLARE_THUMBNAIL_MODEL = "@cf/black-forest-labs/flux-2-klein-9b"
CLOUDFLARE_FALLBACK_MODEL = "@cf/black-forest-labs/flux-1-schnell"
CLOUDFLARE_PREVIOUS_FRAME_REF = "previous_frame"
ASSET_STYLE = "noir graphic novel, charcoal shadows, crimson accents, no text or watermarks"
REFRESH_ASSETS = ("thumbnail", "short_1", "short_2", "short_3")
VISUAL_PROVIDER_ERRORS = (OSError, ValueError, http.client.HTTPException)


def jpeg_bytes(image):
    out = io.BytesIO()
    image.convert("RGB").save(out, format="JPEG", quality=90)
    return out.getvalue()


def pollinations_quest_key(key):
    request = urllib.request.Request(
        "https://gen.pollinations.ai/account/key", headers={"Authorization": f"Bearer {key}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            info = json.load(response)
        return isinstance(info, dict) and info.get("valid") is True and info.get("questPollenOnly") is True
    except (OSError, ValueError, http.client.HTTPException) as error:
        print(f"[Warn] Could not verify the Pollinations key ({type(error).__name__}).")
        return False


def flux_prompt(prompt, style, width, height):
    if height == width:
        aspect = "square 1:1 portrait"
    else:
        aspect = "vertical 9:16 portrait" if height > width else "16:9 widescreen"
    return f"{prompt}, {style.replace('16:9 widescreen', aspect)}, {aspect}. {ART_SURFACES} {HAND_FRAMING}"


def fitted_jpeg(raw, width, height):
    with Image.open(io.BytesIO(raw)) as source:
        return jpeg_bytes(ImageOps.fit(source.convert("RGB"), (width, height)))


def fetch_flux_image(prompt, style, seed, width, height, key):
    full_prompt = flux_prompt(prompt, style, width, height)
    query = urllib.parse.urlencode({"model": FLUX_MODEL, "width": width, "height": height, "seed": seed})
    url = f"https://gen.pollinations.ai/image/{urllib.parse.quote(full_prompt, safe='')}?{query}"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "User-Agent": "FolioCaseBot/1.0"})
    cost.media_attempt("pollinations", target=(seed, width, height, hash(prompt)))
    with urllib.request.urlopen(request, timeout=28) as response:
        return fitted_jpeg(response.read(), width, height)


def cloudflare_account():
    account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not re.fullmatch(r"[0-9a-fA-F]{32}", account_id):
        raise ValueError("Set CLOUDFLARE_ACCOUNT_ID to the 32-character Workers AI account ID.")
    if not token:
        raise ValueError("CLOUDFLARE_API_TOKEN is missing.")
    return f"https://api.cloudflare.com/client/v4/accounts/{account_id}", {"Authorization": f"Bearer {token}"}


def check_cloudflare_subscriptions(account_url, headers):
    seen = 0
    for page in range(1, 11):
        request = urllib.request.Request(f"{account_url}/subscriptions?page={page}&per_page=50", headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                data = json.load(response)
        except urllib.error.HTTPError as error:
            code = error.code
            error.close()
            hint = {
                401: " Check the API token value and expiry.",
                403: " Grant account-scoped Billing Read and confirm the token and account ID match.",
            }.get(code, "")
            raise RuntimeError(f"Cloudflare subscription check HTTP {code}.{hint}") from None
        if not isinstance(data, dict) or data.get("success") is not True or not isinstance(data.get("result"), list):
            raise ValueError("Invalid subscriptions response")
        subscriptions = data["result"]
        for subscription in subscriptions:
            plan = subscription.get("rate_plan") if isinstance(subscription, dict) else None
            if not isinstance(plan, dict) or not isinstance(plan.get("id"), str) or not plan["id"].strip():
                raise ValueError("Missing subscription plan")
            plan_id = re.sub(r"[^a-z0-9]+", "_", plan["id"].strip().casefold()).strip("_")
            plan_name = str(plan.get("public_name") or "").strip().casefold()
            workers_plan = "workers" in plan_id or "workers" in plan_name
            free_plan = plan_id in {"free", "workers_free"} and plan.get("is_contract") is not True
            if workers_plan and (not free_plan or "paid" in plan_name):
                raise RuntimeError("A Cloudflare Workers subscription other than Free was found")
        seen += len(subscriptions)
        result_info = data.get("result_info") or {}
        if not isinstance(result_info, dict):
            raise ValueError("Invalid subscriptions pagination")
        total = result_info.get("total_count")
        pages = result_info.get("total_pages")
        if pages == 0 and page == 1 and not seen:
            pages = 1
        if (result_info.get("page", page) != page or (total is not None and (type(total) is not int or total < seen))
                or (pages is not None and (type(pages) is not int or pages < page))):
            raise ValueError("Invalid subscriptions pagination")
        more = (
            (total is not None and seen < total)
            or (pages is not None and page < pages)
            or (total is None and pages is None and len(subscriptions) == 50)
        )
        if not more:
            return
        if not subscriptions:
            raise ValueError("Incomplete subscriptions list")
    raise ValueError("Cloudflare subscription pagination exceeded the check limit")


def cloudflare_klein_body(prompt, width, height, seed, references):
    boundary = uuid4().hex
    separator = f"--{boundary}\r\n".encode("ascii")
    # Keep model dimensions on its latent grid and fit the image to the final asset size afterward.
    fields = {"prompt": prompt, "width": (width + 16) // 32 * 32,
              "height": (height + 16) // 32 * 32, "seed": seed}
    parts = []
    for name, value in fields.items():
        parts.extend((separator, f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("ascii"),
                      str(value).encode("utf-8"), b"\r\n"))
    for index, (_, image) in enumerate(references):
        header = (f'Content-Disposition: form-data; name="input_image_{index}"; filename="portrait-{index}.jpg"\r\n'
                  "Content-Type: image/jpeg\r\n\r\n")
        parts.extend((separator, header.encode("ascii"), image, b"\r\n"))
    parts.append(f"--{boundary}--\r\n".encode("ascii"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def fetch_cloudflare_flux_image(prompt, style, width, height, account_url, headers, *, model, seed, references=()):
    if model == CLOUDFLARE_FALLBACK_MODEL:
        full_prompt = flux_prompt(compact_text(prompt, 1200), compact_text(style, 350), width, height)
        if width != height:
            safe_area = "center half of the image's width" if height > width else "middle half of the image's height"
            full_prompt += f". Keep all important details inside the {safe_area} for cropping."
        body = json.dumps({"prompt": full_prompt, "steps": 4}).encode()
        content_type = "application/json"
    else:
        full_prompt = flux_prompt(prompt, style, width, height)
        if references:
            identities = ", ".join(f"image {index} shows {label}" for index, (label, _) in enumerate(references)
                                   if label != CLOUDFLARE_PREVIOUS_FRAME_REF)
            if identities:
                full_prompt += f". Character identity references: {identities}. Preserve their faces."
            for index, (label, _) in enumerate(references):
                if label == CLOUDFLARE_PREVIOUS_FRAME_REF:
                    full_prompt += (f". Image {index} is the preceding shot. Keep its setting, layout and recurring props, "
                                    "then show the new action from the requested viewpoint. Preserve blank surfaces and "
                                    "replace any visible lettering in the reference. Portraits control identity.")
                    break
            full_prompt += " Use the written scene for the current action, clothing and framing."
        body, content_type = cloudflare_klein_body(full_prompt, width, height, seed, references)
    request = urllib.request.Request(
        f"{account_url}/ai/run/{model}",
        data=body,
        headers={**headers, "Content-Type": content_type},
    )
    cost.media_attempt("cloudflare", target=(seed, width, height, hash(prompt)))
    with urllib.request.urlopen(request, timeout=28) as response:
        data = json.load(response)
    result = data.get("result") if isinstance(data, dict) and data.get("success") is True else None
    if not isinstance(result, dict) or not isinstance(result.get("image"), str):
        raise ValueError("Missing Cloudflare Flux image")
    return fitted_jpeg(base64.b64decode(result["image"], validate=True), width, height)


def resize_cloudflare_reference(raw):
    # Klein reference inputs must be smaller than 512 by 512.
    with Image.open(io.BytesIO(raw)) as source:
        source.thumbnail((448, 448), Image.Resampling.LANCZOS)
        return jpeg_bytes(source)


def cloudflare_image_reference(service, file_id):
    return resize_cloudflare_reference(service.files().get_media(fileId=file_id).execute())


def check_cloudflare_artwork(output=None):
    account_url, headers = cloudflare_account()
    check_cloudflare_subscriptions(account_url, headers)
    print("Cloudflare Workers Free plan check passed.", flush=True)
    if output is None:
        return

    output.mkdir(parents=True, exist_ok=True)
    style = f"{ASSET_STYLE}. Cinematography: {category_cinematography('fiction')}"

    def sample(filename, prompt, width, height, *, model=CLOUDFLARE_FLUX_MODEL, references=()):
        seed = int.from_bytes(hashlib.sha256(filename.encode()).digest()[:3], "big")
        try:
            picture = fetch_cloudflare_flux_image(
                prompt, style, width, height, account_url, headers, model=model, seed=seed, references=references,
            )
        except urllib.error.HTTPError as error:
            code = error.code
            error.close()
            hint = {403: " Check Workers AI request permissions for this account.",
                    429: " Check the Workers AI quota and rate limits."}.get(code, "")
            raise RuntimeError(f"{model} inference failed for {filename} (HTTP {code}).{hint}") from None
        (output / filename).write_bytes(picture)
        print(f"Saved {filename} with {model}, reference inputs: {len(references)}.", flush=True)
        return resize_cloudflare_reference(picture)

    subject = "a fictional female archive investigator with shoulder-length dark hair and a charcoal coat"
    portrait = sample("portrait.jpg", f"Neutral head-and-shoulders portrait of {subject}.", 384, 384)
    cast = (("char_1", portrait),)
    setting = "a dim document archive with a wooden table, an amber desk lamp and blank paper folders"
    first = sample("scene_01.jpg", f"Wide shot of {subject} seated at {setting}.", 640, 360, references=cast)
    sample("scene_02.jpg", f"Desk-level three-quarter view of {subject} in {setting}. The folder is "
           "now at the near right edge of the desk. Show one open guiding hand on top of that folder "
           "and her other hand resting near the far end of the desk. Keep the same lamp and archive "
           "geometry. Change the pose and camera angle so the new action is plainly visible.",
           640, 360, references=(*cast, (CLOUDFLARE_PREVIOUS_FRAME_REF, first)))
    sample("short.jpg", f"Vertical medium shot of {subject} reacting to a blank paper folder in {setting}.",
           360, 640, references=cast)
    sample("thumbnail.jpg", thumbnail_composition(f"An intense close-up of {subject} in {setting}."),
           640, 360, model=CLOUDFLARE_THUMBNAIL_MODEL, references=cast)
