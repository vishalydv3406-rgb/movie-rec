import pytest
from fastapi import HTTPException

from backend.discovery import Explore, Taste, details, explore, taste


def test_artwork_and_cache(client):
    from backend.archive_page import artwork

    page = client.get("/")
    assert page.text.count('src="https://images.metahub.space/poster/small/') == 12
    assert page.text.count('data-backup="https://image.tmdb.org/') == 12
    assert "<style>" in page.text and 'rel="stylesheet"' not in page.text
    assert artwork(157336, None)["poster"].endswith("/tt0816692/img")
    assert artwork(-1, "test.jpg")["poster"].endswith("/w185/test.jpg")
    results = client.get("/api/v1/discover/films?q=Interstellar")
    assert results.json()["items"][0]["poster"] == details(157336)["poster"]
    assert "private" in results.headers["Cache-Control"]
    assert client.get("/api/v1/users/me").headers["Cache-Control"] == "no-store"


def test_prompt():
    result = explore(Explore(query="Mind-bending movies under 2 hours with unexpected endings"))
    assert result["items"] and result["mood"] == "Mind bending"
    for item in result["items"]:
        assert 0 < item["minutes"] < 120 and item["why"]
    hindi = explore(Explore(query="Hindi comedies", country="IN", model="genre"))["items"]
    assert hindi and all(x["language"] == "hi" and "Comedy" in x["genres"] for x in hindi)


def test_connections():
    result = details(157336)
    assert len(result["links"]) == 4 and result["similar"]
    assert taste(Taste(ids=[157336, 157336, -1]))["items"][0]["title"] == "Interstellar"
    data = explore(Explore(query="I just watched Interstellar. Suggest something similar."))
    assert data["anchor"] == 157336 and all(x["id"] != "157336" for x in data["items"])


def test_group():
    normalized = explore(Explore(people=["Spider Man (2002)", "Interstellar (2014)"]))
    assert normalized["participants"] == ["Spider-Man", "Interstellar"]
    group = ["Toy Story", "Interstellar"]
    data = explore(Explore(people=group))
    assert data["participants"] == group and data["items"]
    assert not any(item["title"] in group for item in data["items"])
    with pytest.raises(HTTPException):
        explore(Explore(people=["unknown abc123", "Toy Story"]))


def test_new_discovery_flows(client):
    picks = explore(Explore(query="Suggest a Hindi comedy under two hours"))
    assert picks["minutes"] == 119 and picks["items"]
    assert all(
        x["language"] == "hi" and "Comedy" in x["genres"] and 0 < x["minutes"] < 120 for x in picks["items"]
    )
    assert explore(Explore(query="Something like Interstellar but more emotional"))["anchor"] == 157336
    group = explore(Explore(people=["Interstellar (2014)", "Inception (2010)"]))
    assert group["participants"] == ["Interstellar", "Inception"]
    assert "Adventure" in group["sharedGenres"]
    rails = client.get("/api/v1/explore/shelves").json()
    assert rails["Bollywood essentials"] and all(i["language"] == "hi" for i in rails["Bollywood essentials"])
    assert rails["Under 90 minutes"] and all(0 < i["minutes"] < 90 for i in rails["Under 90 minutes"])


def test_personalized_mix(client):
    result = explore(Explore(query="I liked Interstellar"))
    assert result["anchor"] == 157336
    base = dict(anchor=result["anchor"], candidates=[int(i["id"]) for i in result["items"]])
    url = "/api/v1/explore/mix"
    response = client.post(url, json=base)
    assert response.status_code == 200
    items = response.json()["items"]
    assert [i["kind"] for i in items] == ["films", "series", "anime", "music", "novels"]
    assert [i["title"] for i in items] == [
        "The Martian",
        "Dark",
        "Steins;Gate",
        "S.T.A.Y.",
        "Project Hail Mary",
    ]
    assert all(i["reason"] and i["poster"] for i in items)
    seen = [f"{i['kind']}:{i['id']}" for i in items]
    updated = client.post(url, json=dict(**base, seen=seen, favorites=[862])).json()["items"]
    assert all(f"{i['kind']}:{i['id']}" not in seen for i in updated)
    assert client.post(url, json=dict(anchor=157336, candidates=[157336])).status_code == 422
    assert explore(Explore(query="I enjoyed Toy Story"))["anchor"] == 862
