"""Canonical book categories used for playlists, analysis and music selection."""

import re

CATEGORY_LABELS = {
    "entrepreneurship": "Entrepreneurship",
    "productivity": "Productivity",
    "critical thinking": "Critical Thinking",
    "personal finance": "Personal Finance",
    "psychology": "Psychology",
    "philosophical fiction": "Philosophical Fiction",
    "fiction": "Fiction",
}
ALIASES = {
    "business": "entrepreneurship", "startup": "entrepreneurship", "startups": "entrepreneurship",
    "business biography": "entrepreneurship", "leadership": "entrepreneurship",
    "self help": "productivity", "self development": "productivity", "time management": "productivity",
    "finance": "personal finance", "investing": "personal finance", "wealth": "personal finance",
    "money": "personal finance", "behavioral psychology": "psychology", "behavioural psychology": "psychology",
    "public domain fiction": "fiction", "literary fiction": "fiction", "mystery": "fiction", "thriller": "fiction",
    "philosophy": "philosophical fiction", "fiction philosophy": "philosophical fiction",
    "biography": "critical thinking", "history": "critical thinking", "science": "critical thinking",
    "general": "critical thinking", "nonfiction": "critical thinking", "non fiction": "critical thinking",
}


def known_category(label):
    key = re.sub(r"[^\w]+", " ", (label or "").casefold()).strip() if isinstance(label, str) else ""
    return key if key in CATEGORY_LABELS else ALIASES.get(key)


def category_key(label):
    return known_category(label) or "critical thinking"


def category_label(label):
    return CATEGORY_LABELS[category_key(label)]
