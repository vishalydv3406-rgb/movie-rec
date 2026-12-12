"""Production-only initial setup for a dedicated Vercel PostgreSQL database."""

from functools import lru_cache
from pathlib import Path

from sqlalchemy import inspect, select, text
from sqlalchemy.exc import ProgrammingError

from .archive_page import searchable
from .db import Movie
from .discovery import facets, profile_card

HEAD = "e50df34d143e"


def migrate(conn):
    from alembic import command
    from alembic.config import Config

    tables = set(inspect(conn).get_table_names())
    if tables:
        if "alembic_version" not in tables:
            raise ValueError("Unrecognized schema")
        version = conn.scalar(text("SELECT version_num FROM alembic_version"))
        if version == HEAD:
            return
        if version not in {"862ccac105d3", "961d3287a46f", "c77c3b55155b"}:
            raise ValueError("Unrecognized version")
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
    config.attributes["connection"] = conn
    command.upgrade(config, HEAD)


def populate(conn):
    # Empty catalogs only. Never replace a user-managed import.
    films = searchable()[0]
    meta = facets()
    with conn.connection.driver_connection.cursor() as cur:
        with cur.copy(
            "COPY movies (id,title,year,runtime,poster,language,rating,votes) FROM STDIN"
        ) as output:
            for i, f in films.items():
                runtime, language, _, _, _, votes = meta[i]
                output.write_row(
                    (i, f.title, f.year, runtime, profile_card(f)["poster"], language, f.rating, votes)
                )
        names = sorted({g for i in films for g in meta[i][2]})
        conn.execute(
            text("INSERT INTO genres(name) SELECT unnest(CAST(:names AS text[])) ON CONFLICT DO NOTHING"),
            {"names": names},
        )
        keys = dict(conn.execute(text("SELECT name,id FROM genres")).all())
        with cur.copy("COPY movie_genres (movie_id,genre_id) FROM STDIN") as output:
            for i in films:
                for genre in set(meta[i][2]):
                    output.write_row((i, keys[genre]))


@lru_cache(maxsize=2)
def initialize(engine):
    # Normal cold starts need a single check, without migration locks or table enumeration.
    try:
        with engine.connect() as conn:
            if (
                conn.scalar(
                    text("SELECT version_num FROM alembic_version WHERE EXISTS (SELECT 1 FROM movies)")
                )
                == HEAD
            ):
                return True
    except ProgrammingError as exc:
        if getattr(exc.orig, "sqlstate", None) != "42P01":
            raise
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(1825143186)"))
        migrate(conn)
        if conn.scalar(select(Movie.id).limit(1)) is None:
            populate(conn)
    return True
