"""Versioned catalog and private library. The authenticated session owns every write."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, model_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, selectinload

from .archive_page import artwork
from .auth import Payload, current_user
from .db import Genre, History, Movie, Plan, Preference, Rating, Review, User, Watchlist, now, session

router = APIRouter(tags=["library"])
DB = Annotated[Session, Depends(session)]
Owner = Annotated[User, Depends(current_user)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=1000000)]


class Settings(Payload):
    genres: list[str] = Field(default_factory=list, max_length=20)
    min_rating: float = Field(0, ge=0, le=10)
    max_minutes: int | None = Field(None, gt=0, le=1440)
    start_year: int | None = Field(None, ge=1800, le=2200)
    end_year: int | None = Field(None, ge=1800, le=2200)
    mode: Literal["Close matches", "Branch out", "Adventurous"] = "Branch out"
    contribute: bool = False

    @model_validator(mode="after")
    def dates(self):
        if self.start_year and self.end_year and self.start_year > self.end_year:
            raise ValueError("Year range reversed")
        return self


class Profile(Payload):
    display_name: str | None = Field(None, min_length=1, max_length=80, pattern=r"\S")
    preferences: Settings | None = None


class FilmID(Payload):
    movie_id: int = Field(gt=0, le=2147483647)


class Feedback(FilmID):
    score: int | None = Field(None, ge=1, le=5)
    reaction: Literal["love", "pass"] | None = None
    favourite: bool = False


class Note(FilmID):
    body: str = Field(min_length=1, max_length=3000, pattern=r"\S")


class Activity(FilmID):
    watched: bool = True


class Programme(Payload):
    movie_ids: list[Annotated[int, Field(gt=0, le=2147483647)]] = Field(min_length=2, max_length=6)
    intermission: int = Field(ge=0, le=90)
    save_to_watchlist: bool = False


def ensure_movie(db: Session, movie_id: int):
    if not 0 < movie_id <= 2147483647 or not db.get(Movie, movie_id):
        raise HTTPException(404, "Movie unavailable")


def commit(db: Session, user: User):
    db.execute(update(User).where(User.id == user.id).values(revision=User.revision + 1))
    db.commit()


def upsert(db: Session, table, user: User, movie_id: int, **values):
    ensure_movie(db, movie_id)
    insert = postgresql_insert if db.bind.dialect.name == "postgresql" else sqlite_insert
    stmt = insert(table).values(user_id=user.id, movie_id=movie_id, updated=now(), **values)
    db.execute(
        stmt.on_conflict_do_update(index_elements=["user_id", "movie_id"], set_={**values, "updated": now()})
    )
    commit(db, user)
    return {"movie_id": movie_id, **values}


def movie_dict(movie: Movie) -> dict:
    images = artwork(movie.id, movie.poster)
    return dict(
        tmdb_id=movie.id,
        title=movie.title,
        poster_url=images["poster"],
        backup=images["backup"],
        runtime=movie.runtime,
        vote_average=movie.rating,
        release_date=str(movie.year or ""),
        source="archive",
        genres=[g.name for g in movie.genres],
        language=movie.language,
        overview=movie.overview,
    )


@router.get("/movies")
@router.get("/movies/search")
def movies(
    db: DB,
    query: str = Query("", max_length=160),
    genre: str | None = None,
    min_rating: float = Query(0, ge=0, le=10),
    max_minutes: int | None = Query(None, gt=0, le=1440),
    year_from: int | None = Query(None, ge=1800, le=2200),
    year_to: int | None = Query(None, ge=1800, le=2200),
    sort: Literal["votes", "rating", "year", "title"] = "votes",
    limit: Limit = 20,
    offset: Offset = 0,
) -> dict:
    if year_from and year_to and year_from > year_to:
        raise HTTPException(422, "Invalid date range")
    stmt = select(Movie).options(selectinload(Movie.genres)).where(Movie.rating >= min_rating)
    if query.strip():
        stmt = stmt.where(func.lower(Movie.title).contains(query.strip().lower(), autoescape=True))
    if genre:
        stmt = stmt.where(Movie.genres.any(Genre.name == genre))
    if max_minutes:
        stmt = stmt.where(Movie.runtime.between(1, max_minutes))
    if year_from:
        stmt = stmt.where(Movie.year >= year_from)
    if year_to:
        stmt = stmt.where(Movie.year.between(1, year_to))
    order = Movie.title if sort == "title" else getattr(Movie, sort).desc()
    rows = db.scalars(stmt.order_by(order, Movie.id).limit(limit + 1).offset(offset)).all()
    return {"items": [movie_dict(m) for m in rows[:limit]], "more": len(rows) > limit, "offset": offset}


@router.get("/movies/{movie_id}")
def details(movie_id: int, db: DB) -> dict:
    ensure_movie(db, movie_id)
    return movie_dict(db.get(Movie, movie_id, options=[selectinload(Movie.genres)]))


@router.get("/users/me")
def me(db: DB, user: Owner) -> dict:
    p = db.get(Preference, user.id)
    return {
        "username": user.username,
        "display_name": user.display_name,
        "admin": user.admin,
        "preferences": Settings.model_validate(p, from_attributes=True).model_dump(),
    }


@router.patch("/users/me")
def profile(body: Profile, db: DB, user: Owner) -> dict:
    if body.display_name:
        user.display_name = body.display_name.strip()
    if body.preferences:
        p = db.get(Preference, user.id)
        names = set(db.scalars(select(Genre.name)))
        if not set(body.preferences.genres) <= names:
            raise HTTPException(422, "Unknown genre")
        for key, value in body.preferences.model_dump().items():
            setattr(p, key, value)
    commit(db, user)
    return me(db, user)


@router.post("/ratings")
def rate(body: Feedback, db: DB, user: Owner) -> dict:
    return upsert(
        db, Rating, user, body.movie_id, **body.model_dump(exclude_unset=True, exclude={"movie_id"})
    )


@router.get("/ratings/{movie_id}")
def rating(movie_id: int, db: DB, user: Owner) -> dict:
    ensure_movie(db, movie_id)
    r = db.get(Rating, (user.id, movie_id))
    note = db.get(Review, (user.id, movie_id))
    return {
        "movie_id": movie_id,
        "score": r.score if r else None,
        "reaction": r.reaction if r else None,
        "favourite": bool(r and r.favourite),
        "review": note.body if note else "",
    }


@router.post("/reviews")
def review(body: Note, db: DB, user: Owner) -> dict:
    return upsert(db, Review, user, body.movie_id, body=body.body.strip())


@router.post("/watchlists")
def add(body: FilmID, db: DB, user: Owner) -> dict:
    return upsert(db, Watchlist, user, body.movie_id)


@router.get("/watchlists/ids")
def saved_ids(db: DB, user: Owner) -> dict:
    return {"ids": list(db.scalars(select(Watchlist.movie_id).where(Watchlist.user_id == user.id)))}


@router.delete("/reviews/{movie_id}")
def delete_review(movie_id: int, db: DB, user: Owner) -> dict:
    ensure_movie(db, movie_id)
    db.execute(delete(Review).where(Review.user_id == user.id, Review.movie_id == movie_id))
    db.commit()
    return {"movie_id": movie_id, "review": ""}


@router.delete("/watchlists/{movie_id}")
def remove(movie_id: int, db: DB, user: Owner) -> dict:
    db.execute(delete(Watchlist).where(Watchlist.user_id == user.id, Watchlist.movie_id == movie_id))
    commit(db, user)
    return {"movie_id": movie_id, "saved": False}


@router.post("/users/me/history")
def record(body: Activity, db: DB, user: Owner) -> dict:
    field = "watched_at" if body.watched else "viewed_at"
    return upsert(db, History, user, body.movie_id, **{field: now()})


def shelf(db: Session, user: User, model, limit: int, offset: int, conditions=()) -> dict:
    query = (
        select(Movie, model)
        .join(model, model.movie_id == Movie.id)
        .options(selectinload(Movie.genres))
        .where(model.user_id == user.id, *conditions)
        .order_by(model.updated.desc(), Movie.id)
        .limit(limit + 1)
        .offset(offset)
    )
    rows = db.execute(query).all()
    return {
        "items": [
            {
                **movie_dict(m),
                **{
                    c.name: getattr(row, c.name)
                    for c in model.__table__.columns
                    if c.name not in ("user_id", "movie_id")
                },
            }
            for m, row in rows[:limit]
        ],
        "more": len(rows) > limit,
    }


@router.get("/watchlists")
def watchlist(db: DB, user: Owner, limit: Limit = 20, offset: Offset = 0) -> dict:
    return shelf(db, user, Watchlist, limit, offset)


@router.get("/ratings")
def ratings(
    db: DB, user: Owner, limit: Limit = 20, offset: Offset = 0, liked: bool = False, favourites: bool = False
) -> dict:
    conditions = []
    if favourites:
        conditions.append(Rating.favourite.is_(True))
    if liked:
        conditions.extend(
            [
                Rating.reaction.is_distinct_from("pass"),
                (Rating.reaction == "love") | Rating.favourite | (Rating.score >= 4),
            ]
        )
    return shelf(db, user, Rating, limit, offset, conditions)


@router.get("/users/me/history")
def history(
    db: DB,
    user: Owner,
    limit: Limit = 20,
    offset: Offset = 0,
    watched: bool | None = None,
    viewed: bool = False,
) -> dict:
    filters = (
        []
        if watched is None
        else [History.watched_at.is_not(None) if watched else History.watched_at.is_(None)]
    )
    if viewed:
        filters.append(History.viewed_at.is_not(None))
    return shelf(db, user, History, limit, offset, filters)


@router.post("/plans", status_code=201)
def save_plan(body: Programme, db: DB, user: Owner) -> dict:
    found = set(db.scalars(select(Movie.id).where(Movie.id.in_(body.movie_ids), Movie.runtime > 0)))
    if len(found) != len(body.movie_ids):
        raise HTTPException(422, "Select distinct films with a runtime")
    plan = Plan(user_id=user.id, movie_ids=body.movie_ids, intermission=body.intermission)
    db.add(plan)
    if body.save_to_watchlist:
        insert = postgresql_insert if db.bind.dialect.name == "postgresql" else sqlite_insert
        db.execute(
            insert(Watchlist.__table__).on_conflict_do_nothing(index_elements=["user_id", "movie_id"]),
            [{"user_id": user.id, "movie_id": mid, "updated": now()} for mid in body.movie_ids],
        )
    commit(db, user)
    return {"id": plan.id, **body.model_dump()}


@router.get("/plans")
def plans(db: DB, user: Owner, limit: Limit = 20, offset: Offset = 0) -> dict:
    rows = db.scalars(
        select(Plan).where(Plan.user_id == user.id).order_by(Plan.id.desc()).limit(limit + 1).offset(offset)
    ).all()
    return {
        "items": [
            {"id": r.id, "movie_ids": r.movie_ids, "intermission": r.intermission} for r in rows[:limit]
        ],
        "more": len(rows) > limit,
    }
