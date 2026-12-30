"""Metadata-only lookups for provider pages. Never request media streams."""

import asyncio
import html
import json
import re
from typing import Literal
from urllib.parse import quote_plus

import httpx
from fastapi import APIRouter, HTTPException, Query
from starlette.concurrency import run_in_threadpool

from . import cache
from .media import normalize_title as norm

router = APIRouter(prefix="/api/v1")
SONG_URL = "https://music.apple.com/in/song/"
GOOGLE = "https://books.google.co.in/books"
KINDLE = "https://www.amazon.in/dp/"
YOUTUBE = "https://music.youtube.com/watch?v="


async def optional(coro):
    try:
        return await asyncio.wait_for(coro, timeout=8)
    except (TimeoutError, httpx.HTTPError, TypeError, ValueError, KeyError, IndexError, AttributeError):
        return {}


async def music_links(client, track_id):
    request = {
        "jsonrpc": "2.0",
        "method": "tools/call",
        "id": 1,
        "params": {
            "name": "convert_music_link",
            "arguments": {"url": "https://music.apple.com/us/song/" + track_id},
        },
    }
    r = await client.post(
        "https://music.lab86.io/mcp", headers={"Accept": "application/json, text/event-stream"}, json=request
    )
    r.raise_for_status()
    raw = next((line[5:].strip() for line in r.text.splitlines() if line.startswith("data:")), r.text)
    data = json.loads(raw)["result"]["structuredContent"]
    if data.get("type") != "track":
        return {}
    result = {}
    for match in data["matches"]:
        if match.get("kind") != "direct" or match.get("confidence", 0) < 85:
            continue
        url = match["url"]
        if m := re.fullmatch(r"https://open\.spotify\.com/track/([A-Za-z0-9]{22})(?:\?.*)?", url):
            result["Spotify"] = "https://open.spotify.com/track/" + m[1]
        if m := re.fullmatch(r"https://(?:music|www)\.youtube\.com/watch\?v=([\w-]{11})(?:&.*)?", url):
            result["YouTube Music"] = YOUTUBE + m[1]
    return result


def video_match(page, title, artist, seconds):
    short = re.split(r"\s+\((?:from|feat\.|with)\b", title, flags=re.I)[0]
    artists = [norm(a) for a in re.split(r",| & | feat\. ", artist) if norm(a)]
    choices = []
    for tag in list(re.finditer('"videoRenderer":', page))[:14]:
        try:
            row, _ = json.JSONDecoder().raw_decode(page, tag.end())
            name = row["title"]["runs"][0]["text"]
            owner = row["ownerText"]["runs"][0]["text"]
            video = row["videoId"]
            minutes, sec = map(int, row["lengthText"]["simpleText"].split(":"))
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        if not re.fullmatch(r"[\w-]{11}", video) or norm(short) not in norm(name):
            continue
        if seconds and abs(minutes * 60 + sec - seconds) > max(12, seconds * 0.08):
            continue
        if any(
            word in norm(name) and word not in norm(title)
            for word in ("karaoke", "cover", "slowed", "spedup", "remix", "reaction", "loop")
        ):
            continue
        official = any(norm(owner) in (a, a + "topic") for a in artists)
        credited = any(a in norm(name) for a in artists)
        label = norm(owner).startswith(
            (
                "tseries",
                "sonymusicindia",
                "zeemusiccompany",
                "watertowermusic",
                "saregamamusic",
                "yrf",
                "adityamusic",
            )
        )
        if not official and not (
            credited
            and (label or norm(owner).endswith("topic") or re.search(r"official|soundtrack", name, re.I))
        ):
            continue
        choices.append(
            (int(official) * 4 + int(norm(name) == norm(short)) * 2 + int("audio" in name.casefold()), video)
        )
    return {"YouTube Music": YOUTUBE + max(choices, key=lambda v: v[0])[1]} if choices else {}


async def video_link(client, title, artist, seconds):
    if not artist:
        return {}
    r = await client.get(
        "https://www.youtube.com/results",
        params={"search_query": f"{title} {artist} official audio", "hl": "en"},
    )
    r.raise_for_status()
    return video_match(r.text, title, artist, seconds)


def edition_links(entries):
    result = {}
    english = [
        e for e in entries if any(lang.get("key") == "/languages/eng" for lang in e.get("languages", []))
    ]
    for e in english or entries:
        ids = e.get("identifiers") or {}
        fmt = norm(e.get("physical_format") or "")
        if fmt in ("ebook", "kindle", "kindleedition", "electronicresource", "digitalbook", "electronicbook"):
            for asin in ids.get("amazon", []):
                if re.fullmatch("B[A-Z0-9]{9}", asin):
                    result.setdefault("Amazon Kindle", KINDLE + asin)
        for gid in ids.get("google", []):
            if re.fullmatch(r"[A-Za-z0-9_-]{8,20}", gid):
                result.setdefault("Google Books", GOOGLE + "?id=" + gid)
    return result


async def editions(client, work):
    r = await client.get(f"https://openlibrary.org/works/{work}/editions.json", params={"limit": 100})
    r.raise_for_status()
    return edition_links(r.json()["entries"])


async def google_edition(client, work):
    r = await client.get(
        "https://openlibrary.org/search.json",
        params={
            "q": f"key:/works/{work} AND language:eng AND id_google:*",
            "limit": 1,
            "fields": "key,editions,editions.title,editions.id_google,editions.language",
        },
    )
    r.raise_for_status()
    for doc in r.json()["docs"]:
        if doc.get("key") != "/works/" + work:
            continue
        for edition in doc["editions"]["docs"]:
            for gid in edition.get("id_google", []):
                if re.fullmatch(r"[A-Za-z0-9_-]{8,20}", gid):
                    return {"Google Books": GOOGLE + "?id=" + gid}
    return {}


def india_edition(page, title, author):
    surname = norm(author.split(",")[0].split()[-1]) if author.strip() else ""
    if not surname or surname.isnumeric():
        return {}
    for part in re.split('(?=data-asin="B[A-Z0-9]{9}")', page):
        if 'data-component-type="s-search-result"' not in part:
            continue
        asin = re.match('data-asin="(B[A-Z0-9]{9})"', part)
        heading = re.search('<h2[^>]*aria-label="([^"]+)"', part)
        if not asin or not heading or "/dp/" + asin[1] not in part:
            continue
        name = html.unescape(heading[1])
        if norm(title) not in (norm(name), norm(re.split(r":| \(| - ", name)[0])):
            continue
        text = html.unescape(re.sub("<[^>]*>", " ", part))
        if "Kindle" in text and surname in norm(text):
            return {"Amazon Kindle": KINDLE + asin[1]}
    return {}


# Verified Amazon India ebooks keyed by Open Library work, independent of spelling.
INDIA_KINDLE = {
    "OL5735363W": "B002MQYOFW",  # The Hunger Games
    "OL29983W": "B083QBL6L8",  # Little Women
    "OL85892W": "B002RI9HRK",  # Dracula
    "OL166894W": "B0HX3WVKTQ",  # Crime and Punishment
    "OL8721462W": "B0HS8JKD8Y",  # Great Expectations
    "OL82563W": "B019PIOJYU",  # Harry Potter and the Philosopher's Stone
    "OL27482W": "B002RI9ZY0",  # The Hobbit
    "OL21745884W": "B08FFJS3YW",  # Project Hail Mary
}


async def kindle(client, title, author, work):
    if work in INDIA_KINDLE:
        return {"Amazon Kindle": KINDLE + INDIA_KINDLE[work]}
    r = await client.get("https://www.amazon.in/s", params={"i": "digital-text", "k": title + " " + author})
    r.raise_for_status()
    return india_edition(r.text, title, author)


@router.get("/destinations/{kind}/{identifier}")
async def destinations(
    kind: Literal["music", "novels"],
    identifier: str,
    title: str = Query(min_length=1, max_length=500),
    creator: str = Query("", max_length=320),
    seconds: int = Query(0, ge=0, le=86400),
):
    music = kind == "music"
    if not re.fullmatch(r"[0-9]{1,16}" if music else r"OL[0-9]{1,15}W", identifier):
        raise HTTPException(422, "Invalid catalog identifier")
    key = cache.key("destinations", "v2", kind, identifier, title, creator, seconds)
    hit = await run_in_threadpool(cache.read, key)
    if hit:
        return hit
    query = quote_plus((title + " " + creator).strip())
    async with httpx.AsyncClient(timeout=7, follow_redirects=True) as client:
        if music:
            matches, video = await asyncio.gather(
                optional(music_links(client, identifier)),
                optional(video_link(client, title, creator, seconds)),
            )
            direct = {"Apple Music": SONG_URL + identifier, **video, **matches}
            searches = {
                "Spotify": "https://open.spotify.com/search/" + query.replace("+", "%20"),
                "YouTube Music": "https://music.youtube.com/search?q=" + query,
                "Apple Music": "",
            }
        else:
            books, local, google = await asyncio.gather(
                optional(editions(client, identifier)),
                optional(kindle(client, title, creator, identifier)),
                optional(google_edition(client, identifier)),
            )
            direct = {**google, **books, **local}
            searches = {
                "Amazon Kindle": "https://www.amazon.in/s?i=digital-text&k=" + query,
                "Google Books": GOOGLE + "?q=" + query,
            }
    result = {
        "links": [
            dict(name=k, url=direct.get(k, fallback), direct=k in direct) for k, fallback in searches.items()
        ]
    }
    await run_in_threadpool(cache.write, key, result, 86400 if len(direct) == len(searches) else 300)
    return result


async def book_volume(client, work):
    r = await client.get(
        "https://openlibrary.org/search.json",
        params={
            "q": f"key:/works/{work} AND language:eng",
            "fields": "key,isbn,id_google",
            "limit": 1,
        },
    )
    r.raise_for_status()
    doc = r.json()["docs"][0]
    if doc["key"] != f"/works/{work}":
        return {}
    keys = [g for g in doc.get("id_google", []) if re.fullmatch(r"[\w-]{8,20}", g, re.ASCII)][:18]
    keys.extend("ISBN:" + i for i in doc.get("isbn", []) if re.fullmatch(r"978[01]\d{9}", i))
    if not keys:
        return {}
    r = await client.get(
        "https://books.google.com/books",
        params={"jscmd": "viewapi", "bibkeys": ",".join(keys[:45]), "callback": "preview"},
    )
    r.raise_for_status()
    records = json.loads(r.text.strip().removeprefix("preview(").removesuffix(";").removesuffix(")"))
    for key in keys[:45]:
        record = records.get(key, {})
        if record.get("embeddable") is True and record.get("preview") in ("partial", "full"):
            match = re.search(r"[?&]id=([A-Za-z0-9_-]{8,20})(?:&|$)", record.get("preview_url", ""))
            if match:
                return {"volume": match[1]}
    return {}


@router.get("/sample/{work}")
async def sample(work: str):
    if not re.fullmatch(r"OL[0-9]{1,15}W", work):
        raise HTTPException(422, "Invalid work")
    key = cache.key("sample", "v1", work)
    hit = await run_in_threadpool(cache.read, key)
    if hit:
        return hit
    async with httpx.AsyncClient(timeout=5, follow_redirects=True) as client:
        data = await optional(book_volume(client, work)) or {"volume": None}
    await run_in_threadpool(cache.write, key, data, 3600 if data["volume"] else 300)
    return data
