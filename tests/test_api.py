from fastapi.testclient import TestClient

from main import app


def test_local_health_and_search_without_a_key(monkeypatch):
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    with TestClient(app) as client:
        assert client.get("/health").json()["live_tmdb"] is False
        res = client.get(
            "/catalog/movies",
            params={"q": "toy story", "genre": "Animation", "limit": 1},
        )
        assert res.status_code == 200
        assert res.json()["items"][0]["id"] == 862
        assert res.json()["total"] > 1
        assert client.get("/catalog/movies/862").json()["title"] == "Toy Story"


def test_recommendations_and_validation():
    with TestClient(app) as client:
        res = client.get("/catalog/movies/862/recommendations", params={"limit": 3})
        assert res.status_code == 200
        assert len(res.json()["items"]) == 3
        assert res.json()["items"][0]["shared_terms"]
        assert client.get("/catalog/movies/0").status_code == 404
        assert (
            client.get("/catalog/movies?year_from=2020&year_to=1990").status_code == 422
        )
        assert (
            client.get("/catalog/movies/862/recommendations?mode=unknown").status_code
            == 422
        )


def test_legacy_route_shapes_and_live_message_without_key(monkeypatch):
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    with TestClient(app) as client:
        assert client.get("/home?category=popular&limit=1").json()[0]["tmdb_id"]
        assert client.get("/home?category=trending").status_code == 503
        hit = client.get("/tmdb/search?query=Toy%20Story").json()["results"][0]
        assert hit["id"] == 862
        assert hit["poster_path"].startswith("/")
        assert isinstance(client.get("/recommend/tfidf?title=Toy%20Story").json(), list)
        assert (
            client.get("/movie/search?query=Toy%20Story").json()["movie_details"][
                "tmdb_id"
            ]
            == 862
        )


def test_live_feed_with_mock_tmdb(monkeypatch):
    async def fake(path, **params):
        assert path == "/trending/movie/day"
        assert params["page"] == 1
        return {"results": [{"id": 77777, "title": "Example live film"}]}

    monkeypatch.setenv("TMDB_API_KEY", "test-only")
    monkeypatch.setattr("main._tmdb", fake)
    with TestClient(app) as client:
        assert (
            client.get("/home?category=trending").json()[0]["title"]
            == "Example live film"
        )


def test_live_details_preserve_cast_trailer_and_runtime(monkeypatch):
    async def fake(path, **params):
        assert path == "/movie/862"
        assert params["append_to_response"] == "credits,videos"
        return {
            "id": 862,
            "title": "Toy Story",
            "runtime": 81,
            "vote_average": 7.8,
            "credits": {"cast": [{"name": "Tom Hanks", "character": "Woody"}]},
            "videos": {
                "results": [
                    {"site": "YouTube", "type": "Trailer", "key": "aBcdefgh123"}
                ]
            },
        }

    monkeypatch.setenv("TMDB_API_KEY", "test-only")
    monkeypatch.setattr("main._tmdb", fake)
    with TestClient(app) as client:
        data = client.get("/movie/id/862").json()
        assert data["runtime"] == 81
        assert data["cast"][0]["character"] == "Woody"
        assert data["trailer_url"] == "https://www.youtube.com/watch?v=aBcdefgh123"
