"""India-only public watch offers. No profile, credentials or search history."""

import re
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Query, Response
from starlette.concurrency import run_in_threadpool

from . import cache
from .archive_page import imdb_ids
from .media import normalize_title

router = APIRouter(prefix="/api/v1")
TYPES = {"FLATRATE": "Subscription", "FREE": "Free", "ADS": "Free with ads", "RENT": "Rent", "BUY": "Buy"}
HOSTS = set(
    """
netflix.com primevideo.com amazon.in hotstar.com sonyliv.com zee5.com crunchyroll.com
tv.apple.com disneyplus.com jiocinema.com mxplayer.in mubi.com youtube.com play.google.com
myvi.in jio.com sunnxt.com aha.video erosnow.com hoichoi.tv manoramamax.com tataplay.com
airtelxstream.in lionsgateplay.com filmzie.com plex.tv hungama.com chaupal.tv shemaroome.com
ottplay.com ultrajhakaas.com watcho.com discoveryplus.in stage.in fancode.com ullu.app
bookmyshow.com tentkotta.com shorts.tv etvwin.com movietickets.com tubitv.com
""".split()
)
OFFERS = """offers(country:IN,platform:WEB){monetizationType standardWebURL package{clearName}}"""
TITLE = """content(country:IN,language:"en"){title originalTitle originalReleaseYear fullPath externalIds{imdbId}}"""
SEARCH = """query Search($query:String!){
 popularTitles(country:IN,first:8,filter:{searchQuery:$query}){
  edges{node{__typename
   ... on Movie{TITLE OFFERS}
   ... on Show{TITLE SEASONS}
  }}
 }
}""".replace("TITLE", TITLE).replace("OFFERS", OFFERS)
SEASONS = 'seasons{content(country:IN,language:"en"){seasonNumber} ' + OFFERS + "}"


def safe_url(url):
    try:
        parts = urlsplit(url)
        host = parts.hostname
        return bool(
            host
            and parts.scheme == "https"
            and parts.netloc == host
            and parts.path.strip("/")
            and not any(c.isspace() or c in "\\<>" for c in url)
            and any(host == h or host.endswith("." + h) for h in HOSTS)
        )
    except (TypeError, ValueError):
        return False


def links(offers):
    result = {}
    for offer in offers or []:
        url = offer.get("standardWebURL") or ""
        label = (offer.get("package") or {}).get("clearName")
        access = TYPES.get(offer.get("monetizationType"))
        if not (access and label and safe_url(url)):
            continue
        label = {
            "Amazon Prime Video": "Prime Video",
            "Amazon Prime Video with Ads": "Prime Video",
            "Sony Liv": "SonyLIV",
        }.get(label, label)
        result.setdefault((label, access), dict(name=label, access=access, url=url))
    return sorted(result.values(), key=lambda r: (list(TYPES.values()).index(r["access"]), r["name"]))


def resolve(nodes, kind, title, year, imdb, season, anime_type):
    expected = {"films": "Movie", "cinema": "Movie", "series": "Show", "anime": anime_type}.get(kind)
    exact = []
    for node in nodes:
        if expected and node["__typename"] != expected:
            continue
        meta = node["content"]
        remote = (meta.get("externalIds") or {}).get("imdbId")
        if imdb and remote:
            if remote == imdb:
                exact = [node]
                break
            continue
        if year and meta.get("originalReleaseYear") != year:
            continue
        norm = normalize_title(title)
        names = [normalize_title(meta.get(k) or "") for k in ("title", "originalTitle")]
        if kind == "anime":
            norm = norm.replace("uu", "u").replace("ou", "o")
            names = [name.replace("uu", "u").replace("ou", "o") for name in names]
        if norm and norm in names:
            exact.append(node)
    if len(exact) != 1:
        return None
    node = exact[0]
    path = node["content"].get("fullPath") or ""
    if season:
        node = next((s for s in node.get("seasons", []) if s["content"]["seasonNumber"] == season), {})
    offers = node.get("offers") or []
    return dict(offers=links(offers), listed=bool(offers), path=path if path.startswith("/in/") else "")


@router.get("/watch/{kind}/{identifier}")
async def watch(
    kind: Literal["films", "cinema", "series", "anime"],
    identifier: str,
    response: Response,
    title: str = Query(min_length=1, max_length=500),
    year: int | None = Query(None, ge=1800, le=2200),
    season: int | None = Query(None, ge=1, le=99),
    alias: str = Query("", max_length=500),
    anime_type: Literal["Movie", "Show"] | None = None,
):
    if not re.fullmatch(r"(?:tt)?[0-9]{1,14}", identifier) or season and kind != "series":
        raise HTTPException(422, "Invalid listing")
    imdb = (
        imdb_ids().get(identifier) if kind == "films" else identifier if identifier.startswith("tt") else None
    )
    key = cache.key("watch", "india1", kind, identifier, title, year, season, alias, anime_type)
    result = await run_in_threadpool(cache.read, key)
    if result is not None:
        return result
    query = SEARCH.replace("SEASONS", SEASONS if season else OFFERS)
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            terms = [title]
            if kind == "anime" and alias and alias != title:
                terms.append(alias)
            for term in terms:
                r = await client.post(
                    "https://apis.justwatch.com/graphql", json={"query": query, "variables": {"query": term}}
                )
                r.raise_for_status()
                data = r.json()
                if data.get("errors"):
                    raise ValueError
                nodes = [e["node"] for e in data["data"]["popularTitles"]["edges"] if e.get("node")]
                result = resolve(nodes, kind, term, year, imdb, season, anime_type)
                if result:
                    break
                if kind == "anime" and term == title and len(terms) == 1 and identifier.isdigit():
                    # Previously saved anime may predate the alias fields.
                    meta = await client.get(
                        f"https://kitsu.app/api/edge/anime/{identifier}", follow_redirects=True
                    )
                    if meta.is_success:
                        attrs = meta.json()["data"]["attributes"]
                        names = attrs.get("titles") or {}
                        if attrs.get("subtype") in ("movie", "TV"):
                            anime_type = "Movie" if attrs["subtype"] == "movie" else "Show"
                        alternative = next(
                            (
                                names[k]
                                for k in ("en", "en_jp", "ja_jp")
                                if names.get(k) and names[k] != title
                            ),
                            None,
                        )
                        if alternative:
                            terms.append(alternative)
    except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError):
        raise HTTPException(503, "India availability temporarily unavailable") from None
    result = result or dict(offers=[], listed=False, path="")
    await run_in_threadpool(cache.write, key, result, 3600 if result["offers"] else 600)
    return result
