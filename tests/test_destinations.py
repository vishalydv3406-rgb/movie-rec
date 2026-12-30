import json
from unittest.mock import patch

import httpx

from backend import destinations as links


def test_edition_ids():
    rows = [
        {"physical_format": "Audible eAudiobook", "identifiers": {"amazon": ["B08GB58KD5"]}},
        {"physical_format": "paperback", "identifiers": {"amazon": ["B08FFJS3YW"]}},
        {"physical_format": "eBook", "identifiers": {"amazon": ["B08FHBV4ZX"], "google": ["-Ff2DwAAQBAJ"]}},
    ]
    assert links.edition_links(rows) == {
        "Amazon Kindle": links.KINDLE + "B08FHBV4ZX",
        "Google Books": links.GOOGLE + "?id=-Ff2DwAAQBAJ",
    }
    assert not links.edition_links(rows[:2])
    row = '<div data-asin="B08FFJS3YW" data-component-type="s-search-result"><h2 aria-label="Project Hail Mary: A novel">Project Hail Mary</h2>Andy Weir<a href="/dp/B08FFJS3YW">Kindle Edition</a></div>'
    assert links.india_edition(row, "Project Hail Mary", "Andy Weir")["Amazon Kindle"].endswith("B08FFJS3YW")
    assert not links.india_edition(row, "Other book", "Andy Weir")
    assert not links.india_edition(row, "Project Hail Mary", "Other Author")


def test_book_lookup_outage(client):
    with (
        patch.object(links.cache, "read", return_value=None),
        patch.object(links.cache, "write"),
        patch.object(links.httpx.AsyncClient, "get", side_effect=httpx.ReadTimeout("timeout")),
    ):
        path = "/api/v1/destinations/novels/"
        book, google = client.get(path + "OL27482W?title=The+Hobbit").json()["links"]
        assert book["direct"] and book["url"] == links.KINDLE + "B002RI9ZY0"
        assert not google["direct"]
        unknown = client.get(path + "OL999999999W?title=Other").json()["links"]
        assert not any(item["direct"] for item in unknown)
        assert client.get(path + "bad?title=Other").status_code == 422


def test_recording():
    def page(name, owner):
        return json.dumps(
            {
                "videoRenderer": dict(
                    videoId="1234567890A",
                    title=dict(runs=[dict(text=name)]),
                    ownerText=dict(runs=[dict(text=owner)]),
                    lengthText=dict(simpleText="4:15"),
                )
            },
            separators=(",", ":"),
        )

    assert links.video_match(page("Hello", "Adele"), "Hello", "Adele", 255)["YouTube Music"].endswith(
        "1234567890A"
    )
    assert not links.video_match(page("Hello", "Lionel Richie"), "Hello", "Adele", 255)
    assert not links.video_match(page("Hello remix", "Adele"), "Hello", "Adele", 255)
    assert not links.video_match(page("Hello", "Adele"), "Hello", "Adele", 110)


def test_direct_track(client):
    url = "/api/v1/destinations/music/123?title=Hello&creator=Adele"

    def response(*args, **kwargs):
        data = {
            "result": {
                "structuredContent": {
                    "type": "track",
                    "matches": [
                        dict(
                            kind="direct",
                            url="https://open.spotify.com/track/6GUq9y0Iy5QrAuPYxTrFp2",
                            confidence=100,
                        ),
                        dict(
                            kind="direct",
                            url="https://music.youtube.com.invalid/watch?v=1234567890A",
                            confidence=100,
                        ),
                    ],
                }
            }
        }
        return httpx.Response(
            200, text="data: " + json.dumps(data), request=httpx.Request("POST", "https://example.org")
        )

    with (
        patch.object(links.cache, "read", return_value=None),
        patch.object(links.cache, "write"),
        patch.object(links.httpx.AsyncClient, "post", side_effect=response),
        patch.object(links.httpx.AsyncClient, "get", side_effect=httpx.ReadTimeout("timeout")),
    ):
        data = client.get(url).json()["links"]
        assert [x["direct"] for x in data] == [True, False, True]
        assert data[-1]["url"] == "https://music.apple.com/in/song/123"
        assert data[1]["url"].startswith("https://music.youtube.com/search?")
        assert client.get(url.replace("123", "bogus")).status_code == 422


def test_sample_requires_permission_and_matching_work(client):
    def get(url, **kwargs):
        request = httpx.Request("GET", url)
        if "openlibrary.org" in url:
            return httpx.Response(
                200,
                request=request,
                json={"docs": [{"key": "/works/OL123W", "id_google": ["abcdefgh", "ijklmnop"]}]},
            )
        data = {
            "abcdefgh": {
                "preview": "partial",
                "embeddable": False,
                "preview_url": "https://books.google.com/books?id=abcdefgh",
            },
            "ijklmnop": {
                "preview": "partial",
                "embeddable": True,
                "preview_url": "https://books.google.com/books?id=ijklmnop&source=test",
            },
        }
        return httpx.Response(200, request=request, text="preview(" + json.dumps(data) + ");")

    with (
        patch.object(links.cache, "read", return_value=None),
        patch.object(links.cache, "write"),
        patch.object(links.httpx.AsyncClient, "get", side_effect=get),
    ):
        assert client.get("/api/v1/sample/OL123W").json() == {"volume": "ijklmnop"}
        assert client.get("/api/v1/sample/OL124W").json() == {"volume": None}
        assert client.get("/api/v1/sample/bad").status_code == 422


def test_public_domain_clip_manifest():
    from pathlib import Path

    assets = Path(links.__file__).parent / "assets"
    data = (assets / "previews.js").read_text(encoding="utf8")
    clips = json.loads(data.removeprefix("window.bachClips = ").strip().removesuffix(";"))
    assert clips["1162186112"]["number"] == 1
    assert len({clip["page"] for clip in clips.values()}) == len(clips)
    for track, clip in clips.items():
        assert track.isdigit()
        title = clip["title"].split(": ", 1)[1]
        movement = clip["number"]
        if movement in (1, 32):
            assert title.lower() == ("aria" if movement == 1 else "aria da capo")
        else:
            assert title.split()[:2] == ["Variatio", str(movement - 1)]
        path = assets / "clips" / f"{movement:02}.mp3"
        assert 359000 < path.stat().st_size < 363000
