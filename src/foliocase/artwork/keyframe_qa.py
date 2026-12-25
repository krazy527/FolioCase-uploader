"""Optional model runners for TakeLab's private keyframe checks."""

import io
from importlib.metadata import version
import math
import os
from pathlib import Path
import re

from PIL import Image


def ocr_receipt(path, detection, recognition):
    detection, recognition = Path(detection).resolve(), Path(recognition).resolve()
    if not detection.is_dir() or not recognition.is_dir():
        raise ValueError("Supply local PaddleOCR detection and recognition model directories.")
    from paddleocr import PaddleOCR

    pipeline = PaddleOCR(text_detection_model_dir=str(detection), text_recognition_model_dir=str(recognition),
                         use_doc_orientation_classify=False, use_doc_unwarping=False,
                         use_textline_orientation=False, device="cpu")
    pages = list(pipeline.predict(str(path)))
    if len(pages) != 1:
        raise ValueError("PaddleOCR did not return a result for the keyframe.")
    result = pages[0].json
    lines = result.get("res", result).get("rec_texts")
    if not isinstance(lines, list) or any(not isinstance(line, str) for line in lines):
        raise ValueError("PaddleOCR returned no usable text inventory.")
    return {"engine": f"PaddleOCR {version('paddleocr')}", "detection": detection.name, "recognition": recognition.name,
            "text": lines}


def identity_receipt(raw, references, weights, regions):
    weights = Path(weights).resolve() if weights else None
    if not weights or not weights.is_file():
        raise ValueError("Supply the local OpenCLIP ViT-L-14 weights for identity checks.")
    if (len(references) > 1 or regions) and set(regions) != set(references):
        raise ValueError("Provide one normalized crop region per referenced character for the identity check.")
    with Image.open(io.BytesIO(raw)) as source:
        frame = source.convert("RGB")
    pairs = []
    for key, reference in references.items():
        region = regions.get(key, [0, 0, 1, 1])
        if not isinstance(region, list) or len(region) != 4 or any(type(value) not in (int, float) for value in region):
            raise ValueError(f"Invalid crop region for {key}.")
        left, top, right, bottom = region
        if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
            raise ValueError(f"Invalid crop region for {key}.")
        width, height = frame.size
        crop = frame.crop((round(left * width), round(top * height), round(right * width), round(bottom * height)))
        if crop.width < 16 or crop.height < 16:
            raise ValueError(f"The crop for {key} is too small for identity checking.")
        with Image.open(io.BytesIO(reference["bytes"])) as source:
            pairs.append((crop, source.convert("RGB")))

    import open_clip
    import torch

    model, _, preprocess = open_clip.create_model_and_transforms("ViT-L-14", pretrained=str(weights), device="cpu")
    model.eval()
    batch = torch.stack([preprocess(image) for pair in pairs for image in pair])
    with torch.inference_mode():
        features = torch.nn.functional.normalize(model.encode_image(batch).float(), dim=-1)
        scores = (features[0::2] * features[1::2]).sum(dim=-1).clamp(-1, 1).tolist()
    if not all(math.isfinite(score) for score in scores):
        raise ValueError("OpenCLIP returned an invalid identity score.")
    return {"engine": f"OpenCLIP {version('open_clip_torch')} ViT-L-14", "weights": weights.name,
            "scores": dict(zip(references, scores, strict=True))}


def vision_receipt(raw, shot, characters, model):
    if not re.fullmatch(r"gemini-[A-Za-z0-9.-]+", model) or not os.getenv("GEMINI_API_KEY", "").strip():
        raise ValueError("Supply an explicit Gemini vision model and configure GEMINI_API_KEY for the visual audit.")
    from foliocase.artwork.image_qa import ask_vision, qa_prompt

    prompt = qa_prompt(shot["prompt"], {}, [{"name": character} for character in characters])
    preview = io.BytesIO()
    with Image.open(io.BytesIO(raw)) as image:
        image.convert("RGB").save(preview, format="JPEG", quality=90)
    return {"engine": model, **ask_vision(prompt, preview.getvalue(), models=(model,), strict=True)}
