from unittest.mock import patch

import httpx
import pytest

from backend import watch


def offer(url="https://www.netflix.com/title/70305903", access="FLATRATE"):
    return {"standardWebURL": url, "monetizationType": access, "package": {"clearName": "Netflix"}}


def node(title, year, imdb, kind="Movie"):
    return dict(
        __typename=kind,
        content=dict(
            title=title, originalReleaseYear=year, externalIds={"imdbId": imdb}, fullPath="/in/movie/film"
        ),
        offers=[offer()],
    )


def test_offer_links():
    assert [
        r["access"] for r in watch.links([offer(access="BUY"), offer(), offer(), offer(access="RENT")])
    ] == ["Subscription", "Rent", "Buy"]
    for url in [
        "javascript:alert(1)",
        "https://netflix.com.invalid/title/1",
        "https://evil@netflix.com/title/1",
        "http://netflix.com/title/1",
        "https://www.netflix.com/",
        "https://bad.test\\@netflix.com/movie",
    ]:
        assert not watch.links([offer(url)])


def test_identity_and_seasons():
    movie = node("Attack on Titan", 2015, "tt1")
    show = node("Shingeki no Kyojin", 2013, "tt2", "Show")
    assert not watch.resolve([movie], "anime", "Attack on Titan", 2013, None, None, "Show")
    assert watch.resolve([movie, show], "anime", "Shingeki no Kyojin", 2013, None, None, "Show")["offers"]
    assert not watch.resolve([movie], "cinema", "Attack on Titan", 2015, "tt999", None, None)
    show["seasons"] = [dict(content={"seasonNumber": 2}, offers=[offer(access="ADS")])]
    assert (
        watch.resolve([show], "series", "Any localized title", 2020, "tt2", 2, None)["offers"][0]["access"]
        == "Free with ads"
    )
    assert not watch.resolve([show], "series", "Any", 2020, "tt2", 3, None)["offers"]


@pytest.mark.parametrize("status", [200, 503])
def test_india_offers(client, status):
    endpoint = "/api/v1/watch/films/157336?title=Interstellar&year=2014"
    data = {"data": {"popularTitles": {"edges": [{"node": node("Interstellar", 2014, "tt0816692")}]}}}
    with (
        patch.object(watch.cache, "read", return_value=None),
        patch.object(watch.cache, "write") as write,
        patch.object(watch.httpx.AsyncClient, "post") as post,
    ):
        post.return_value = httpx.Response(
            status, json=data, request=httpx.Request("POST", "https://example.org")
        )
        r = client.get(endpoint)
        assert r.status_code == status
        assert "country:IN" in post.call_args.kwargs["json"]["query"]
        if status == 200:
            assert r.json()["offers"][0]["url"].endswith("/70305903")
            assert "s-maxage" in r.headers["cache-control"]
        else:
            write.assert_not_called()
