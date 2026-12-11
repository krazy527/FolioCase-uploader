"""Fetch lightweight catalog context for the book being drafted."""

import json
import re
import time
import unicodedata
import urllib.parse
import urllib.request


OPEN_LIBRARY = "https://openlibrary.org"
WORK_KEY = re.compile(r"(?:/works/)?(OL\d+W)")
REQUEST_TIMEOUT = 6
MAX_RESPONSE_BYTES = 256 * 1024


def normalized_name(value):
    text = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.findall(r"[^\W_]+", text))


def catalog_identity(book):
    return [normalized_name(book.get("title") or ""), normalized_name(book.get("author") or "")]


def cached_catalog(book):
    entry = book.get("catalog_context")
    if isinstance(entry, dict) and entry.get("identity") == catalog_identity(book):
        return entry
    return None


def catalog_hint(book):
    entry = cached_catalog(book) or {}
    synopsis, reference = entry.get("synopsis"), entry.get("reference")
    if (isinstance(synopsis, str) and synopsis.strip() and isinstance(reference, str)
            and re.fullmatch(r"https://openlibrary\.org/works/OL\d+W", reference)):
        return {"reference": reference, "synopsis": " ".join(synopsis.split()[:25])[:450]}
    return {}


def fetch_catalog_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "FolioCase book catalog", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("Catalog response exceeds the size limit")
    result = json.loads(raw)
    if not isinstance(result, dict):
        raise ValueError("Invalid catalog response")
    return result


def lookup_catalog(book):
    entry = {"identity": catalog_identity(book)}
    if not all(entry["identity"]):
        return entry

    title = book["title"].split(":", 1)[0].strip()
    author = book["author"]
    query = urllib.parse.urlencode({"title": title, "author": author, "fields": "key,title,author_name", "limit": 8})
    started = time.monotonic()
    docs = fetch_catalog_json(f"{OPEN_LIBRARY}/search.json?{query}").get("docs")
    if not isinstance(docs, list):
        raise ValueError("Catalog search did not return its results list")
    matches = set()
    for item in docs:
        if not isinstance(item, dict):
            continue
        candidate_title = item.get("title")
        authors = item.get("author_name")
        raw_key = item.get("key")
        key = WORK_KEY.fullmatch(raw_key) if isinstance(raw_key, str) else None
        if (key and isinstance(candidate_title, str) and isinstance(authors, list)
                and normalized_name(candidate_title.split(":", 1)[0]) == normalized_name(title)
                and any(isinstance(value, str) and normalized_name(value) == entry["identity"][1] for value in authors)):
            matches.add(key[1])
    if len(matches) != 1:
        return entry

    # Open Library's public API allows one unidentified request per second.
    time.sleep(max(0, 1.05 - (time.monotonic() - started)))
    work_url = f"{OPEN_LIBRARY}/works/{matches.pop()}"
    work = fetch_catalog_json(f"{work_url}.json")
    work_title = work.get("title")
    if not isinstance(work_title, str) or normalized_name(work_title.split(":", 1)[0]) != normalized_name(title):
        return entry
    description = work.get("description")
    if isinstance(description, dict):
        description = description.get("value")
    if isinstance(description, str):
        synopsis = " ".join(description.split()[:25])
        if synopsis:
            entry.update(reference=work_url, synopsis=synopsis)
    return entry
