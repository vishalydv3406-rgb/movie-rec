import pytest
from fastapi import HTTPException

from backend.discovery import Explore, Taste, details, explore, taste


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
    group = ["Toy Story", "Interstellar"]
    data = explore(Explore(people=group))
    assert data["participants"] == group and data["items"]
    assert not any(item["title"] in group for item in data["items"])
    with pytest.raises(HTTPException):
        explore(Explore(people=["unknown abc123", "Toy Story"]))
