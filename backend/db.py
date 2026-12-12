"""Database ownership and relational schema. All personal keys include the owner."""

import os
from collections.abc import Iterator
from time import time

from fastapi import Request
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    create_engine,
    event,
)
from sqlalchemy.orm import DeclarativeBase, Session, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(40), unique=True, nullable=False)
    display_name = Column(String(80), nullable=False)
    password_hash = Column(String(256), nullable=False)
    admin = Column(Boolean, nullable=False, default=False)
    revision = Column(Integer, default=0, nullable=False)


class Login(Base):
    __tablename__ = "sessions"
    id = Column(String(36), primary_key=True)
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    refresh_hash = Column(String(64), unique=True, nullable=False)
    access_hash = Column(String(64), unique=True, index=True)
    access_expires = Column(Integer)
    expires = Column(Integer, index=True, nullable=False)


movie_genres = Table(
    "movie_genres",
    Base.metadata,
    Column("movie_id", ForeignKey("movies.id", ondelete="CASCADE"), primary_key=True),
    Column("genre_id", ForeignKey("genres.id"), primary_key=True),
    Index("ix_genre_movie", "genre_id", "movie_id"),
)


class Genre(Base):
    __tablename__ = "genres"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False, unique=True)


class Movie(Base):
    __tablename__ = "movies"
    id = Column(Integer, primary_key=True, autoincrement=False)
    title = Column(Text, nullable=False, index=True)
    year = Column(Integer, index=True)
    runtime = Column(Integer)
    overview = Column(Text)
    poster = Column(Text)
    language = Column(String(16))
    rating = Column(Float, index=True)
    votes = Column(Integer)
    collection = Column(Integer, index=True)
    genres = relationship(Genre, secondary=movie_genres, lazy="raise")


class Preference(Base):
    __tablename__ = "preferences"
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    genres = Column(JSON, nullable=False, default=list)
    max_minutes = Column(Integer)
    min_rating = Column(Float, default=0, nullable=False)
    start_year = Column(Integer)
    end_year = Column(Integer)
    mode = Column(String(24), default="Branch out", nullable=False)
    contribute = Column(Boolean, default=False, nullable=False)


def now() -> int:
    return int(time())


class OwnedFilm:
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    movie_id = Column(ForeignKey("movies.id"), primary_key=True)
    updated = Column(Integer, nullable=False, default=now, onupdate=now)


class Rating(OwnedFilm, Base):
    __tablename__ = "ratings"
    score = Column(Integer)
    reaction = Column(String(8))
    favourite = Column(Boolean, default=False, nullable=False)
    __table_args__ = (
        CheckConstraint("score BETWEEN 1 AND 5"),
        CheckConstraint("reaction IN ('love','pass')"),
        Index("ix_rating_movie_user", "movie_id", "user_id"),
    )


class Review(OwnedFilm, Base):
    __tablename__ = "reviews"
    body = Column(Text, nullable=False)


class Watchlist(OwnedFilm, Base):
    __tablename__ = "watchlists"
    __table_args__ = (Index("ix_list_time", "user_id", "updated"),)


class History(OwnedFilm, Base):
    __tablename__ = "history"
    watched_at = Column(Integer)
    viewed_at = Column(Integer)
    __table_args__ = (Index("ix_history_time", "user_id", "updated"),)


class MediaEntry(Base):
    """A viewer's rating or saved item for content outside the film archive."""

    __tablename__ = "media_entries"
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    kind = Column(String(16), primary_key=True)
    external_id = Column(String(64), primary_key=True)
    title = Column(String(500), nullable=False)
    subtitle = Column(String(320), nullable=False)
    poster = Column(String(1024), nullable=False)
    score = Column(Integer)
    saved = Column(Boolean, nullable=False)
    updated = Column(Integer, nullable=False, default=now)
    __table_args__ = (
        CheckConstraint("score BETWEEN 1 AND 5"),
        Index("ix_media_owner_time", "user_id", "updated"),
    )


class Plan(Base):
    __tablename__ = "plans"
    id = Column(Integer, primary_key=True)
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    movie_ids = Column(JSON, nullable=False)
    intermission = Column(Integer, nullable=False)
    created = Column(Integer, default=now, nullable=False)


class RecommendationLog(Base):
    __tablename__ = "recommendation_logs"
    id = Column(Integer, primary_key=True)
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    movie_ids = Column(JSON, nullable=False)
    created = Column(Integer, default=now, index=True, nullable=False)
    __table_args__ = (Index("ix_recs_user_time", "user_id", "created"),)


class Journal(Base):
    __tablename__ = "progress"
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    media_key = Column(String(96), primary_key=True)
    data = Column(JSON, nullable=False)


class SocialProfile(Base):
    __tablename__ = "social_profiles"
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    avatar = Column(String(16), nullable=False, default="🎬")
    public = Column(Boolean, nullable=False, default=False)
    playlist = Column(JSON, nullable=False, default=list)


class Follow(Base):
    __tablename__ = "follows"
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    target = Column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)


class Post(Base):
    __tablename__ = "discussion"
    id = Column(String(36), primary_key=True)
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    film = Column(Integer, index=True, nullable=False)
    body = Column(String(1200), nullable=False)
    spoiler = Column(Boolean, nullable=False)
    created = Column(Integer, nullable=False, default=now)


class Room(Base):
    __tablename__ = "voting_rooms"
    id = Column(String(48), primary_key=True)
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    choices = Column(JSON, nullable=False)
    expires = Column(Integer, nullable=False)


class Vote(Base):
    __tablename__ = "ballots"
    room = Column(ForeignKey("voting_rooms.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    choice = Column(Integer, nullable=False)


def database_url() -> str:
    return (
        (os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or "sqlite:///matinee.db")
        .strip()
        .replace("postgres://", "postgresql://", 1)
        .replace("postgresql://", "postgresql+psycopg://", 1)
    )


def make_engine(url: str):
    opts = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        opts["connect_args"] = {"check_same_thread": False, "timeout": 15}
    else:
        opts.update(
            pool_size=5,
            max_overflow=5,
            pool_timeout=5,
            connect_args={"connect_timeout": 6, "prepare_threshold": None},
        )
    engine = create_engine(url, **opts)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def enable_constraints(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

    return engine


def session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine, expire_on_commit=False) as db:
        yield db
