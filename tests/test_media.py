from unittest.mock import patch

import httpx

from backend.media import parse

from .conftest import headers, signup


def test_cover_alternates():
    book = {"key": "/works/OL1W", "title": "Novel", "isbn": ["invalid", "9781647221911"]}
    item = parse("novels", {"docs": [book]})[0]
    assert item["poster"].startswith("https://books.google.com/books/content?vid=ISBN9781647221911")
    book["cover_i"] = 12
    with_cover = parse("novels", {"docs": [book]})[0]
    assert with_cover["backup"] == item["poster"]
    assert "/id/12-M.jpg" in with_cover["poster"]
    anime = {
        "id": 1,
        "attributes": {
            "canonicalTitle": "Anime",
            "posterImage": {"small": "https://media.kitsu.app/small.jpg"},
        },
    }
    assert parse("anime", {"data": [anime]})[0]["poster"].endswith("small.jpg")
    track = {"trackId": 1, "trackName": "Title", "artworkUrl60": "https://is1-ssl.mzstatic.com/cover.jpg"}
    assert parse("music", {"results": [track]})[0]["poster"] == track["artworkUrl60"]


def test_media_accounts(client):
    alice = headers(signup(client))
    bob = headers(signup(client, "bob"))
    data = dict(kind="anime", id="1555", title="Naruto", score=4, saved=True)
    path = "/api/v1/media"
    assert client.post(path, json=data).status_code == 401
    assert client.post(path, json=data, headers=alice).is_success
    assert client.post(path, json={**data, "score": 5}, headers=alice).is_success
    assert client.get(path, headers=bob).json()["items"] == []
    rows = client.get(path, headers=alice).json()["items"]
    assert len(rows) == 1 and rows[0]["score"] == 5
    for change in [{"score": 10}, {"kind": "films"}, {"poster": "https://example.com/not-allowed"}]:
        assert client.post(path, json={**data, **change}, headers=alice).status_code == 422
    assert client.post(path, json={**data, "score": None, "saved": False}, headers=alice).is_success
    assert not client.get(path, headers=alice).json()["items"]


def test_cookie_login(client):
    prefix = "/api/v1/browser/"
    data = {"username": "viewer", "password": "long test password 567"}
    h = {"X-Matinee": "browser"}
    assert client.post("/api/v1/auth/register", json=data).is_success
    assert client.post(prefix + "login", json=data).status_code == 403
    result = client.post(prefix + "login", json=data, headers=h)
    assert result.json() == {"authenticated": True}
    assert "HttpOnly" in result.headers["set-cookie"]
    assert client.get("/api/v1/users/me").status_code == 401
    assert client.get("/api/v1/users/me", headers=h).json()["username"] == "viewer"
    assert client.post(prefix + "refresh", headers=h).is_success
    assert client.post(prefix + "logout", headers=h).is_success
    assert client.get("/api/v1/users/me", headers=h).status_code == 401


def test_discovery(client):
    for term, expected in [
        ("interstelar", "Interstellar"),
        ("spider man", "Spider-Man"),
        ("amelie", "Amélie"),
    ]:
        found = client.get("/api/v1/discover/films", params={"q": term}).json()
        assert expected in [row["title"] for row in found["items"]]
        if term == "interstelar":
            assert found["approximate"]
    base = "/api/v1/discover/"
    page = client.get(base + "films?limit=24&offset=24&minimum=7").json()
    assert len(page["items"]) == 24 and all(row["rating"] >= 7 for row in page["items"])
    assert client.get(base + "films?q=Toy%20Story").json()["items"][0]["id"] == "862"
    assert client.get(base + "unknown?q=x").status_code == 422
    assert not parse("anime", {"data": [{"attributes": {"nsfw": True}}]})
    assert parse("music", {"results": [{"trackName": "Music", "trackId": 1}]})[0]["title"] == "Music"
    assert parse("novels", {"docs": [{"title": "Novel", "key": "/works/OL1W"}]})[0]["id"] == "OL1W"
    assert parse("cinema", {"metas": [{"name": "Dune", "id": "tt1160419"}]})[0]["title"] == "Dune"

    async def get(self, url, **kwargs):
        return httpx.Response(
            200,
            request=httpx.Request("GET", url),
            json={"meta": {"trailers": [{"source": "abcdefghijk", "type": "Trailer"}]}}
            if "/meta/" in url
            else [{"show": {"name": "Dark", "id": 21}}],
        )

    with patch.object(httpx.AsyncClient, "get", get):
        assert client.get(base + "series?q=dark").json()["items"][0]["title"] == "Dark"
        assert client.get("/api/v1/trailer/films/862").json()["video"] == "abcdefghijk"


def test_numbered_series(client):
    async def get(self, url, **kwargs):
        if url.endswith("/39868/seasons"):
            payload = [{"number": 2, "premiereDate": "2020-10-23", "episodeOrder": 10}]
        else:
            name = kwargs["params"]["q"].lower()
            titles = {"mirzapur": "Mirzapur", "station 19": "Station 19", "station": "Station"}
            payload = (
                [{"show": {"name": titles[name], "id": 39868, "externals": {"imdb": "tt6473300"}}}]
                if name in titles
                else []
            )
        return httpx.Response(200, request=httpx.Request("GET", url), json=payload)

    def search(q):
        return client.get("/api/v1/discover/series", params={"q": q}).json()["items"][0]

    with patch.object(httpx.AsyncClient, "get", get):
        for query in ["mirzapur 2", "Mirzapur season 2", "Mirzapur S02", "mirzapur s 2"]:
            result = search(query)
            assert result["title"] == "Mirzapur" and result["season"] == 2
            assert result["subtitle"] == "Season 2 · 2020 · 10 episodes"
        assert search("Station 19")["title"] == "Station 19"
        assert "isn't listed" in search("Mirzapur 9")["why"]
        assert "season" not in search("Mirzapur")


def test_device_mode(client, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    assert 'data-device="true"' in client.get("/").text
    for path in ["/assets/cinema.css", "/assets/discover.js"]:
        assert client.get(path).is_success
