import csv
from dataclasses import replace

import pytest

from catalog import DATA_FILE, Catalog, Movie, get_catalog, read_movies
from watchlist import export_watchlist, import_watchlist


def movie(movie_id, title, review="", genres=("Drama",), year=2005, **kwargs):
    return Movie(
        movie_id,
        title,
        title,
        f"{year}-01-01",
        year,
        genres,
        review,
        "",
        "en",
        kwargs.get("rating", 7),
        kwargs.get("votes", 100),
        10,
        90,
        None,
    )


def test_title_search_accents_and_exact_match():
    titles = [
        movie(1, "Le Fabuleux Destin d’Amélie"),
        movie(2, "Amélie"),
        movie(3, "Different film"),
    ]
    hits, total = Catalog(titles).search("amelie")
    assert total == 2
    assert [m.id for m in hits] == [2, 1]


def test_filters_are_intersected_and_pagination_keeps_total():
    movies = [
        movie(1, "Space One", genres=("Drama", "Science Fiction"), year=2001),
        movie(2, "Space Two", genres=("Drama", "Science Fiction"), year=2004),
        movie(3, "Space Three", genres=("Science Fiction",), year=2003),
        movie(4, "Space Four", genres=("Drama", "Science Fiction"), year=1995),
    ]
    result, total = Catalog(movies).search(
        "space",
        genres=["Drama", "Science Fiction"],
        year_from=2000,
        sort="newest",
        offset=1,
        limit=1,
    )
    assert total == 2
    assert [m.id for m in result] == [1]


def test_rating_sort_uses_vote_count():
    movies = [
        movie(1, "One", rating=10, votes=1),
        movie(2, "Two", rating=8.5, votes=1500),
    ]
    result, _ = Catalog(movies).search(sort="rating")
    assert [m.id for m in result] == [2, 1]


def test_recommendations_are_explained_and_filterable():
    seed = movie(1, "Seed", "astronaut rescue mission", ("Science Fiction",))
    similar = movie(2, "Second", "astronaut rescue journey", ("Science Fiction",), 2020)
    remake = movie(3, "Seed", "astronaut rescue mission", ("Science Fiction",))
    other = movie(4, "Fourth", "cake shop family business", ("Comedy",))
    c = Catalog([seed, similar, remake, other])
    result = c.recommend(1, year_from=2010, mode="story")
    assert [x.movie.id for x in result] == [2]
    assert result[0].shared_genres == ("Science Fiction",)
    assert any("astronaut" in term for term in result[0].shared_terms)


def test_no_vocabulary_still_supports_genre_matches():
    c = Catalog([movie(1, "A"), movie(2, "I")])
    assert [rec.movie.id for rec in c.recommend(1)] == [2]
    assert c.recommend(1)[0].shared_terms == ()


def test_csv_ignores_bad_rows_and_keeps_best_duplicate(tmp_path):
    p = tmp_path / "sample.csv"
    with p.open("w", newline="", encoding="utf8") as f:
        w = csv.writer(f)
        w.writerow(["id", "title", "adult", "genres", "vote_count", "poster_path"])
        w.writerow([42, "First", "False", "bad genres", 2, ""])
        w.writerow([42, "Better", "False", "[{'name': 'Comedy'}]", 50, "/abc.jpg"])
        w.writerow(["unknown", "Missing ID", "False", "", 0, ""])
        w.writerow([43, "Excluded", "True", "", 0, ""])
    [m] = read_movies(p)
    assert (m.title, m.genres, m.poster_url) == (
        "Better",
        ("Comedy",),
        "https://image.tmdb.org/t/p/w342/abc.jpg",
    )


def test_watchlist_csv_round_trip():
    m = movie(9, 'Amélie, "a classic"')
    assert import_watchlist(export_watchlist([m]).encode(), {9}) == [9]
    assert import_watchlist(b"tmdb_id,title\n9,A\n9,A\n10,B\n", {9}) == [9]
    with pytest.raises(ValueError, match="tmdb_id"):
        import_watchlist(b"title,year\nA,2020\n", {9})


def test_bundled_catalog_integration():
    c = get_catalog(DATA_FILE)
    assert len(c.movies) > 40_000
    [toy_story], _ = c.search("Toy Story", limit=1)
    assert toy_story.id == 862
    assert any(rec.movie.id in {863, 10193} for rec in c.recommend(862, limit=4))
    assert (replace(toy_story, votes=0)).weighted_rating == 6.0
