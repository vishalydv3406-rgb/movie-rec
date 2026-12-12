"""Explicit public sharing, private progress and invite-only ballots."""

import secrets
from collections import Counter
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field
from sqlalchemy import delete, select

from .archive_page import searchable
from .auth import Payload
from .db import Follow, Journal, Post, Room, SocialProfile, User, Vote, now
from .discovery import profile_card
from .library import DB, Owner
from .media import image_url

router = APIRouter(prefix="/api/v1/club", tags=["Club"])


def cards(ids):
    films = searchable()[0]
    if any(i not in films for i in ids):
        raise HTTPException(422, "Unknown film")
    return [profile_card(films[i]) for i in ids]


class Progress(Payload):
    kind: Literal["films", "series", "cinema", "anime", "music", "novels"]
    id: str = Field(pattern=r"^[\w-]{1,64}$")
    title: str = Field(min_length=1, max_length=500)
    subtitle: str = Field("", max_length=320)
    poster: str = Field("", max_length=1024)
    minutes: float | None = Field(None, ge=0, le=100000)
    director: str = Field("", max_length=500)
    progress: int = Field(ge=0, le=100)
    season: int = Field(0, ge=0, le=999)
    episode: int = Field(0, ge=0, le=99999)
    collection: str = Field("", max_length=48)
    done: int | None = Field(None, ge=0, le=9999999999999)


@router.post("/progress")
def progress(body: Progress, user: Owner, db: DB):
    item = body.model_dump(include={"id", "title", "kind", "subtitle", "poster", "minutes", "director"})
    if body.kind == "films":
        if not body.id.isdigit() or not body.id.isascii():
            raise HTTPException(422, "Invalid film")
        item.update(cards([int(body.id)])[0])
    else:
        item["poster"] = image_url(body.poster)
    uid = item["kind"] + ":" + item["id"]
    data = dict(
        item=item,
        progress=body.progress,
        season=body.season,
        episode=body.episode,
        list=body.collection,
        done=body.done if body.progress == 100 else None,
    )
    db.merge(Journal(user_id=user.id, media_key=uid, data=data))
    db.commit()
    return data


@router.get("/progress")
def journal(user: Owner, db: DB):
    return {
        "items": [
            [r.media_key, r.data] for r in db.scalars(select(Journal).where(Journal.user_id == user.id))
        ]
    }


class Profile(Payload):
    avatar: Literal["🎬", "🎭", "🎧", "📚", "🍿", "🌌"]
    public: bool
    playlist: list[int] = Field(default_factory=list, max_length=40)


@router.post("/profile")
def publish(body: Profile, user: Owner, db: DB):
    cards(body.playlist)
    db.merge(SocialProfile(user_id=user.id, **body.model_dump()))
    if not body.public:
        db.execute(delete(Follow).where(Follow.target == user.id))
    db.commit()
    return body


@router.get("/profile")
def profile(user: Owner, db: DB):
    p = db.get(SocialProfile, user.id)
    following = list(
        db.scalars(
            select(User.username).join(Follow, Follow.target == User.id).where(Follow.user_id == user.id)
        )
    )
    return dict(
        avatar=p.avatar if p else "🎬",
        public=bool(p and p.public),
        playlist=p.playlist if p else [],
        following=following,
    )


def public_profile(db, name):
    row = db.execute(
        select(User, SocialProfile)
        .join(SocialProfile)
        .where(User.username == name.lower(), SocialProfile.public.is_(True))
    ).first()
    if not row:
        raise HTTPException(404, "Profile unavailable")
    return row


@router.get("/members/{name}")
def member(name: str, user: Owner, db: DB):
    other, p = public_profile(db, name)
    return dict(
        avatar=p.avatar,
        name=other.display_name,
        username=other.username,
        items=cards(p.playlist),
        following=bool(db.get(Follow, (user.id, other.id))),
    )


@router.post("/members/{name}")
def follow(name: str, user: Owner, db: DB, enabled: bool):
    other, _ = public_profile(db, name)
    if other.id == user.id:
        raise HTTPException(422, "Cannot follow yourself")
    if enabled:
        db.merge(Follow(user_id=user.id, target=other.id))
    else:
        db.execute(delete(Follow).where(Follow.user_id == user.id, Follow.target == other.id))
    db.commit()
    return {"following": enabled}


class Comment(Payload):
    body: str = Field(min_length=1, max_length=1200)
    spoiler: bool = False


@router.post("/discussion/{mid}")
def post(mid: int, body: Comment, db: DB, user: Owner):
    cards([mid])
    if not body.body.strip():
        raise HTTPException(422, "Empty post")
    uid = str(uuid4())
    db.add(Post(id=uid, user_id=user.id, film=mid, body=body.body.strip(), spoiler=body.spoiler))
    db.commit()
    return {"id": uid}


@router.get("/discussion/{mid}")
def discussion(mid: int, db: DB, user: Owner):
    rows = db.execute(
        select(Post, User.username)
        .join(User)
        .where(Post.film == mid)
        .order_by(Post.created.desc(), Post.id)
        .limit(60)
    )
    return {
        "items": [
            dict(id=p.id, body=p.body, spoiler=p.spoiler, username=name, mine=p.user_id == user.id)
            for p, name in rows
        ]
    }


@router.delete("/post/{uid}")
def remove(uid: str, db: DB, user: Owner):
    post = db.get(Post, uid)
    if not post or (post.user_id != user.id and not user.admin):
        raise HTTPException(404, "Post unavailable")
    db.delete(post)
    db.commit()
    return {"removed": True}


class Choices(Payload):
    ids: list[int] = Field(min_length=2, max_length=8)


@router.post("/rooms")
def start(body: Choices, user: Owner, db: DB):
    cards(body.ids)
    if len(set(body.ids)) != len(body.ids):
        raise HTTPException(422, "Duplicate options")
    code = secrets.token_urlsafe(24)
    db.execute(delete(Room).where(Room.expires <= now()))
    db.add(Room(id=code, user_id=user.id, choices=body.ids, expires=now() + 86400))
    db.commit()
    return {"code": code}


def room(db, code):
    r = db.get(Room, code)
    if not r or r.expires <= now():
        raise HTTPException(404, "Room expired")
    return r


@router.get("/rooms/{code}")
def tally(code: str, db: DB, user: Owner):
    r = room(db, code)
    votes = Counter(db.scalars(select(Vote.choice).where(Vote.room == code)))
    mine = db.get(Vote, (code, user.id))
    return dict(
        items=[dict(**f, votes=votes[int(f["id"])]) for f in cards(r.choices)],
        mine=mine.choice if mine else None,
        expires=r.expires,
    )


@router.post("/rooms/{code}/{mid}")
def ballot(code: str, mid: int, db: DB, user: Owner):
    if mid not in room(db, code).choices:
        raise HTTPException(422, "Unknown option")
    db.merge(Vote(room=code, user_id=user.id, choice=mid))
    db.commit()
    return tally(code, db, user)


@router.delete("/account")
def close_account(user: Owner, db: DB, confirm: str):
    if confirm != user.username:
        raise HTTPException(422, "Confirm your username")
    db.delete(user)
    db.commit()
    return dict(deleted=True)
