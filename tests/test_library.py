from .conftest import headers, signup


def test_isolation(client):
    a = headers(signup(client))
    b = headers(signup(client, "bob"))
    api = "/api/v1/"
    for path, data in [
        ("ratings", {"score": 4, "favourite": True}),
        ("ratings", {"reaction": "love"}),
        ("reviews", {"body": "My notes"}),
        ("users/me/history", {}),
        ("watchlists", {}),
        ("watchlists", {}),
    ]:
        assert client.post(api + path, headers=a, json={"movie_id": 1, **data}).status_code == 200
    assert (
        client.post(api + "plans", headers=a, json={"movie_ids": [1, 2], "intermission": 5}).status_code
        == 201
    )
    assert client.delete(api + "watchlists/1", headers=b).is_success
    for path in ["ratings", "watchlists", "users/me/history", "plans"]:
        assert len(client.get(api + path, headers=a).json()["items"]) == 1
        assert client.get(api + path, headers=b).json()["items"] == []
        assert client.get(api + path).status_code == 401
    r = client.get(api + "ratings/1", headers=a).json()
    assert r["favourite"] and r["score"] == 4 and r["reaction"] == "love" and r["review"] == "My notes"
    assert client.get(api + "ratings/1", headers=b).json()["review"] == ""
    assert client.post(api + "ratings", headers=a, json={"movie_id": 1, "score": 7}).status_code == 422
    assert client.post(api + "watchlists", headers=a, json={"movie_id": 9999}).status_code == 404
    assert client.patch(api + "users/me", headers=a, json={"admin": True}).status_code == 422
    settings = {"preferences": {"genres": ["Comedy"], "max_minutes": 100}}
    assert client.patch(api + "users/me", headers=a, json=settings).is_success
    assert client.get(api + "users/me", headers=b).json()["preferences"]["genres"] == []
    assert client.get(api + "movies/1").json()["genres"] == ["Comedy"]
    assert client.get(api + "movies/search?query=film&limit=1").json()["more"]
