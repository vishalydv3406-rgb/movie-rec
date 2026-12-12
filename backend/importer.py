"""Import the archive using batched statements in one transaction."""

from dotenv import load_dotenv
from sqlalchemy import delete, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from catalog import load_catalog

from .db import Genre, Movie, database_url, make_engine, movie_genres


def import_catalog(db: Session, films: dict) -> int:
    factory = pg_insert if db.bind.dialect.name == "postgresql" else sqlite_insert
    names = sorted({g for f in films.values() for g in f.genres})
    if names:
        db.execute(
            factory(Genre.__table__).on_conflict_do_nothing(index_elements=["name"]),
            [{"name": n} for n in names],
        )
    ids = {name: i for i, name in db.execute(select(Genre.id, Genre.name))}
    rows = list(films.values())
    for i in range(0, len(rows), 500):
        batch = rows[i : i + 500]
        stmt = factory(Movie.__table__)
        stmt = stmt.on_conflict_do_update(
            index_elements=["id"],
            set_={col.name: stmt.excluded[col.name] for col in Movie.__table__.columns if col.name != "id"},
        )
        db.execute(
            stmt,
            [
                dict(
                    id=f.id,
                    title=f.title,
                    year=f.year,
                    runtime=f.runtime,
                    overview=f.overview,
                    poster=f.poster,
                    language=f.language,
                    rating=f.rating,
                    votes=f.votes,
                    collection=f.collection,
                )
                for f in batch
            ],
        )
        db.execute(delete(movie_genres).where(movie_genres.c.movie_id.in_([f.id for f in batch])))
        links = [dict(movie_id=f.id, genre_id=ids[g]) for f in batch for g in set(f.genres)]
        if links:
            db.execute(insert(movie_genres), links)
    return len(rows)


def populate() -> int:
    load_dotenv()
    with Session(make_engine(database_url())) as db, db.begin():
        return import_catalog(db, load_catalog())


if __name__ == "__main__":
    print("Movies imported", populate())
