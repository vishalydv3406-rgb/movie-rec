import pytest

from backend.library import Settings
from backend.ml import Ranker, fit, neighbors, weights
from catalog import Film

from .conftest import headers, signup


def test_ranker(monkeypatch):
    movies = {
        i: Film(i, name, year, 100, 7, 200, ("Adventure",), "en", overview, "")
        for i, name, year, overview in [
            (1, "North", 1990, "snow glacier winter"),
            (2, "South", 1991, "glacier winter"),
            (3, "Sea", 1991, "dolphins dolphins ocean"),
            (4, "Forest", 2010, "trees"),
        ]
    }
    model = Ranker(movies, fit(movies.values()))
    assert model.similarity({1: 1})[1] > model.similarity({1: 1})[2]
    profiles = {1: {1: 1}, 2: {1: 1, 3: 1}, 3: {1: -1, 2: 1}}
    assert neighbors(profiles, 1)[3] > 0
    assert model.rank(profiles, 1, set(), Settings(), blend=(0, 1, 0))[0]["tmdb_id"] == 3
    assert model.rank(profiles, 1, {3}, Settings(end_year=1999))[0]["tmdb_id"] == 2
    assert model.rank({}, 1, set(), Settings(max_minutes=80)) == []
    assert Ranker({}, fit([])).rank({}, 1, set(), Settings()) == []
    empty = Film(1, "A", 0, 0, 0, 0, (), "", "", "")
    assert Ranker({1: empty}, fit([empty])).similarity({1: 1}).tolist() == [0]
    monkeypatch.setenv("CONTENT_WEIGHT", "-1")
    with pytest.raises(ValueError):
        weights()


def test_endpoints(client):
    assert "Toy Story" in client.get("/", params={"q": "Toy Story"}).text
    assert "More like Toy Story" in client.get("/?similar=862").text
    assert "<script>" not in client.get("/", params={"q": "<script>"}).text
    h = headers(signup(client))
    assert client.get("/recommend/tfidf", params={"title": "Toy Story"}).json()[0]["score"] > 0
    assert client.get("/api/v1/recommendations/similar/862").json()["items"][0]["tmdb_id"] != 862
    result = client.get("/api/v1/recommendations/personalized?limit=4", headers=h)
    assert len(result.json()["items"]) == 4 and result.json()["items"][0]["why"]
    assert client.get("/home").status_code == 503
