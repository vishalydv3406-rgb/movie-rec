"""Optional Google sign-in and grounded chat. Credentials stay server-side."""

import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import secrets
import time
from functools import lru_cache
from threading import Lock
from typing import Literal
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import Field
from sqlalchemy import inspect, select
from starlette.concurrency import run_in_threadpool

from . import auth, media
from .bootstrap import initialize
from .community import cards
from .db import Movie, Preference, User
from .library import DB, Owner

router = APIRouter(prefix="/api/v1")
callback = "/api/v1/google/callback"


def configured(*names):
    return all(os.getenv(n) for n in names)


def ai_config(request: Request):
    # Do not automatically consume a paid gateway just because Vercel provides credentials.
    if os.getenv("AI_PROVIDER", "free") == "free":
        return "https://api.apiaifree.com/v1", "", "free-ai"
    if configured("OPENAI_API_KEY", "OPENAI_MODEL"):
        return "https://api.openai.com/v1", os.environ["OPENAI_API_KEY"], os.environ["OPENAI_MODEL"]
    if os.getenv("AI_PROVIDER") == "neon" and configured("NEON_AI_GATEWAY_TOKEN", "NEON_AI_GATEWAY_BASE_URL"):
        url = os.environ["NEON_AI_GATEWAY_BASE_URL"].rstrip("/").removesuffix("/v1")
        if url.startswith("https://"):
            return url + "/v1", os.environ["NEON_AI_GATEWAY_TOKEN"], "gpt-5-4-nano"
    # Vercel rotates the deployed credential per invocation. Never cache or log it.
    oidc = (
        request.headers.get("x-vercel-oidc-token") if os.getenv("VERCEL") else os.getenv("VERCEL_OIDC_TOKEN")
    )
    token = os.getenv("AI_GATEWAY_API_KEY") or oidc
    if token:
        return "https://ai-gateway.vercel.sh/v1", token, "openai/gpt-4.1-nano"
    return None


# Short per-account and aggregate windows per warm worker, in addition to IP limits.
_ai_lock = Lock()
_ai_calls = []


def limit_ai(uid):
    now = time.monotonic()
    with _ai_lock:
        _ai_calls[:] = [(t, u) for t, u in _ai_calls if t > now - 60]
        if len(_ai_calls) >= 30 or sum(u == uid for _, u in _ai_calls) >= 5:
            raise HTTPException(429, "Wait a minute before asking again")
        _ai_calls.append((now, uid))


def origin():
    domain = os.getenv("VERCEL_PROJECT_PRODUCTION_URL", "")
    url = os.getenv("PUBLIC_ORIGIN", "").strip().rstrip("/") or ("https://" + domain if domain else "")
    return url if re.fullmatch(r"https://[a-zA-Z0-9.-]+", url) else ""


def google_ready():
    return configured("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET") and bool(origin())


@lru_cache(maxsize=4)
def schema(engine):
    if not {"progress", "social_profiles", "discussion", "ballots", "follows", "voting_rooms"}.issubset(
        inspect(engine).get_table_names()
    ):
        raise ValueError("Migration needed")
    with engine.connect() as db:
        if db.scalar(select(Movie.id).limit(1)) is None:
            raise ValueError("Catalog required")
    return True


@router.get("/features")
def features(request: Request):
    ready = False
    engine = request.app.state.engine
    production = os.getenv("VERCEL_ENV") == "production"
    postgres = engine.dialect.name == "postgresql"
    if not os.getenv("VERCEL") or postgres:
        try:
            ready = initialize(engine) if production and postgres else schema(engine)
        except Exception as exc:
            logging.getLogger("matinee").warning("Account setup unavailable (%s)", type(exc).__name__)
    cloud = ready and (not os.getenv("VERCEL") or bool(request.app.state.secret) or production)
    return dict(
        cloud=cloud,
        database=ready,
        google=cloud and google_ready(),
        origin=origin(),
        ai=cloud and bool(ai_config(request)),
        free_ai=os.getenv("AI_PROVIDER", "free") == "free",
        calendar=True,
    )


@router.get("/google/start")
def google(request: Request):
    if not features(request)["google"]:
        raise HTTPException(503, "Google login unavailable")
    if request.url.hostname != origin().split("//")[1]:
        return RedirectResponse(origin() + "/api/v1/google/start")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    query = urlencode(
        dict(
            client_id=os.environ["GOOGLE_CLIENT_ID"],
            redirect_uri=origin() + callback,
            response_type="code",
            scope="openid profile",
            state=state,
            code_challenge=challenge,
            code_challenge_method="S256",
        )
    )
    response = RedirectResponse("https://accounts.google.com/o/oauth2/v2/auth?" + query)
    response.set_cookie(
        "vr_oauth",
        state + "." + verifier,
        max_age=600,
        path=callback,
        secure=True,
        httponly=True,
        samesite="lax",
    )
    return response


@router.get("/google/callback")
def complete(request: Request, db: DB, code: str = "", state: str = ""):
    expected, _, verifier = request.cookies.get("vr_oauth", "").partition(".")
    if (
        not google_ready()
        or not verifier
        or not code
        or not secrets.compare_digest(state.encode(), expected.encode())
    ):
        raise HTTPException(400, "Restart Google login")
    try:
        with httpx.Client(timeout=8) as client:
            token = client.post(
                "https://oauth2.googleapis.com/token",
                data=dict(
                    code=code,
                    client_id=os.environ["GOOGLE_CLIENT_ID"],
                    client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
                    code_verifier=verifier,
                    grant_type="authorization_code",
                    redirect_uri=origin() + callback,
                ),
            )
            token.raise_for_status()
            info = client.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": "Bearer " + token.json()["access_token"]},
            )
            info.raise_for_status()
            identity = info.json()
            sub = identity["sub"]
            if not isinstance(sub, str) or not sub:
                raise ValueError()
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        raise HTTPException(502, "Google sign-in failed. Start again.") from None
    # Colon cannot appear in password registrations. Never link accounts by display name.
    name = "g:" + auth.digest(sub)[:32]
    user = db.scalar(select(User).where(User.username == name))
    if not user:
        user = User(
            username=name,
            display_name=(identity.get("name") or "Google member")[:80],
            password_hash=auth.hasher.hash(secrets.token_urlsafe(48)),
        )
        db.add(user)
        db.flush()
        db.add(Preference(user_id=user.id))
    response = RedirectResponse("/#signed-in", status_code=303, headers={"Referrer-Policy": "no-referrer"})
    response.delete_cookie("vr_oauth", path=callback, secure=True, httponly=True, samesite="lax")
    media.set_tokens(response, auth.create_session(user, request, db), request)
    return response


class Chat(auth.Payload):
    turns: list[str] = Field(min_length=1, max_length=6)
    ids: list[int] = Field(min_length=1, max_length=8)


@router.post("/assistant")
def assistant(body: Chat, user: Owner, request: Request):
    config = ai_config(request)
    if not config:
        raise HTTPException(503, "AI unavailable")
    if any(len(t) > 600 for t in body.turns):
        raise HTTPException(422, "Shorten conversation")
    shortlist = [
        {k: f[k] for k in ("title", "subtitle", "genres", "minutes", "language")} for f in cards(body.ids)
    ]
    limit_ai(user.id)
    return explain(config, body.turns[-1], shortlist, "movie")


def explain(config, question, shortlist, category, anchor=None):
    base, token, model = config
    from .discovery import GENRES, intent

    query = question.casefold().replace("comedies", "comedy").replace("sci-fi", "science fiction")
    mood, minutes, language = intent(query)
    genres = [g for g in GENRES if re.search(r"\b" + re.escape(g.casefold()) + r"s?\b", query)]
    # No raw chat, identifiers, credentials or account history in the third-party payload.
    preferences = dict(mood=mood, genres=genres, max_minutes=minutes or None, language=language)
    if anchor:
        preferences["liked_movie"] = anchor
    messages = [
        dict(
            role="system",
            content=f"Choose ONE {category} from the supplied ranked shortlist. When a liked_movie is supplied, explain its connection to your selection. Use preferences when available, otherwise favor the first film. Copy the selected title exactly, including punctuation, and explain why it fits in two short spoiler-free sentences. Only use the supplied details. No links.",
        ),
        dict(role="user", content=json.dumps(dict(preferences=preferences, shortlist=shortlist))),
    ]
    params = dict(model=model, messages=messages, max_completion_tokens=320, store=False)
    if not token:
        params = dict(model=model, messages=messages, max_tokens=250)
    if model == "gpt-5-4-nano":
        params = dict(model=model, messages=messages, max_completion_tokens=600, reasoning_effort="none")
    try:
        response = httpx.post(
            base + "/chat/completions",
            headers={"Authorization": "Bearer " + token} if token else {},
            json=params,
            timeout=18,
        )
        if response.status_code == 429:
            raise HTTPException(429, "Cloud AI busy. Try again shortly.")
        if not response.is_success:
            logging.getLogger("matinee").warning(
                "Assistant provider %s returned HTTP %s", model, response.status_code
            )
        response.raise_for_status()
        text = response.json()["choices"][0]["message"]["content"]
        if not isinstance(text, str) or not any(f["title"].casefold() in text.casefold() for f in shortlist):
            raise ValueError()
        return {"answer": text[:2400]}
    except (httpx.HTTPError, ValueError, IndexError, KeyError, TypeError):
        raise HTTPException(502, "AI unavailable") from None


class FreePick(auth.Payload):
    anchor: int | None = None
    kind: Literal["films", "series", "anime", "music", "novels"]
    query: str = Field(min_length=1, max_length=280, pattern=r"\S")
    ids: list[int] = Field(default_factory=list, max_length=5)
    skip: list[str] = Field(default_factory=list, max_length=40)


# Related searches use the same themes as the cross-media graph.
THEMES = {
    "space": r"space|sci[ -]?fi|science fiction|interstellar|time travel|steins;gate|dark",
    "crime": r"crime|detective|mirzapur|breaking bad|death note|gangster",
    "mystery": r"mystery|suspense|thrillers?|mind.bending|twists?|sherlock|psychological",
    "romance": r"romantic|romance|love|emotional|sad|heartbreak",
    "action": r"action|survival|naruto|attack on titan|adrenaline",
    "adventure": r"adventure|magic|fantasy|one piece|harry potter|quests?",
    "family": r"family|comedy|comedies|funny|relaxing|happy|feel.good|friends",
    "horror": r"horror|scary|spooky|creepy",
    "drama": r"drama|dramatic|inspiring|motivational",
}
CATEGORY = {"films": "movie", "series": "TV series", "anime": "anime", "music": "song", "novels": "novel"}


def catalog_terms(kind, query):
    from .discovery import TOPICS

    index = ("series", "anime", "novels", "music").index(kind) + 1
    q = query.strip(" .?!")
    # Keep title and artist searches separate from free-form recommendation requests.
    direct = re.sub(
        r"^(?:please |can you |recommend |suggest |find |show |give |me |some |a |an |best |good |great |top |movies? |songs? |music |series |tv shows? |anime |novels? |books? |by |from |for |called |named )+",
        "",
        q,
        flags=re.I,
    )
    direct = re.sub(r"\s+(?:songs?|music|series|anime|novels?|books?)$", "", direct, flags=re.I)
    theme = next(
        (key for key, pattern in THEMES.items() if re.search(r"\b(?:" + pattern + r")\b", q, re.I)), None
    )
    similar = re.search(r"\b(?:like|similar to|inspired by)\s+(.+)", q, re.I)
    if (
        direct
        and len(direct) <= 100
        and not re.fullmatch(r"series|anime|music|songs?|novels?|books?|shows?", direct, re.I)
        and not similar
        and not re.search(
            r"[@:/]|\b(?:my|i|want|looking|please|something|watch|read|listen|under|with|recommend|suggest)\b",
            direct,
            re.I,
        )
    ):
        if (
            not theme
            or (
                not re.fullmatch(THEMES[theme], direct, re.I)
                and not re.search(
                    r"\b(?:romantic|feel.good|thriller|comedy|fantasy|action|mystery|horror|sci.fi)\b",
                    direct,
                    re.I,
                )
            )
            or direct.casefold()
            in (
                "dark",
                "friends",
                "sherlock",
                "naruto",
                "death note",
                "one piece",
                "mirzapur",
                "breaking bad",
                "harry potter",
                "attack on titan",
                "steins;gate",
            )
        ):
            return [direct]
    key = theme or "drama"
    related = {
        "space": ("mystery", "adventure"),
        "romance": ("drama", "family"),
        "family": ("adventure", "drama"),
        "crime": ("mystery", "action"),
        "action": ("adventure", "crime"),
        "adventure": ("action", "space"),
        "horror": ("mystery", "crime"),
        "mystery": ("crime", "space"),
        "drama": ("romance", "family"),
    }
    terms = [TOPICS[t][index] for t in (key, *related[key])]
    if similar:
        terms = [t for t in terms if t.casefold() != similar[1].casefold()]
    return terms


async def media_picks(body):
    terms = catalog_terms(body.kind, body.query)

    async def matches(term):
        try:
            return (await media.discover_external(body.kind, term))["items"]
        except HTTPException:
            return None

    batches = await asyncio.gather(*(matches(term) for term in terms))
    if all(b is None for b in batches):
        raise HTTPException(503, "Catalog temporarily unavailable")
    seen = set(body.skip)
    result = []
    for batch in batches:
        for item in batch or []:
            if item["id"] not in seen:
                seen.add(item["id"])
                result.append(item)
                if len(terms) > 1 or len(result) == 5:
                    break
    return result


@router.post("/assistant/free")
async def free_pick(body: FreePick, request: Request):
    # Guest requests can never use an authenticated or billable gateway.
    if os.getenv("AI_PROVIDER", "free") != "free":
        raise HTTPException(503, "Free provider disabled")
    if body.kind == "films" and not body.ids:
        raise HTTPException(422, "Select films first")
    limit_ai(("free", request.client.host if request.client else "local"))
    picks = await run_in_threadpool(cards, body.ids) if body.kind == "films" else await media_picks(body)
    if not picks:
        return {"items": [], "answer": ""}
    shortlist = [{k: f.get(k) for k in ("title", "subtitle", "genres", "minutes", "language")} for f in picks]
    try:
        response = await run_in_threadpool(
            explain,
            ("https://api.apiaifree.com/v1", "", "free-ai"),
            body.query,
            shortlist,
            CATEGORY[body.kind],
            cards([body.anchor])[0]["title"] if body.anchor else None,
        )
    except HTTPException as exc:
        return {"items": picks, "answer": "", "busy": exc.status_code == 429}
    return dict(items=picks, **response)
