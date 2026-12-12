from itertools import combinations
from random import Random

import pytest

from catalog import Film
from planner import Options, plan, quality


def film(i, runtime, stars=7, genres=("Drama",)):
    return Film(i, str(i), 1980, runtime, stars, 500, genres, "en", "", "")


@pytest.mark.parametrize("optimal", [True, False])
def test_limits(optimal):
    rows = {1: film(1, 80), 2: film(2, 0), 3: film(3, 70), 4: film(4, 60, genres=("Comedy",))}
    opts = Options(opening_id=1, budget=160)
    result = plan(rows, opts, optimal)
    assert result["total"] == 160 and result["breaks"] == 10
    assert [c["tmdb_id"] for c in result["items"]] == [1, 3]
    assert plan(rows, opts.model_copy(update={"budget": 159}), optimal) is None
    assert plan(rows, opts.model_copy(update={"count": 3}), optimal) is None
    assert plan(rows, opts.model_copy(update={"decades": [1990]}), optimal) is None
    assert plan({}, opts, optimal) is None


def test_optimum_against_brute_force():
    rng = Random(42)
    for _ in range(35):
        rows = {i: film(i, rng.randint(60, 120), rng.randint(1, 10)) for i in range(1, 13)}
        opts = Options(opening_id=1, budget=370, count=4)
        scores = [
            sum(quality(f, rows[1], False) for f in subset)
            for subset in combinations(list(rows.values())[1:], 3)
            if sum(f.runtime for f in subset) + rows[1].runtime + 30 <= 370
        ]
        result = plan(rows, opts)
        if not scores:
            assert result is None
        else:
            assert result["score"] == pytest.approx(max(scores), abs=0.0001)
            assert len({m["tmdb_id"] for m in result["items"]}) == 4


def test_planner_api(client):
    url = "/api/v1/double-features/"
    for route in ("plan", "optimize"):
        assert (
            client.post(url + route, json={"opening_id": 862, "budget": 330, "count": 3}).json()["total"]
            <= 330
        )
        assert client.post(url + route, json={"opening_id": 862, "budget": 1}).status_code == 404
        assert (
            client.post(url + route, json={"opening_id": 862, "budget": 330, "count": 100}).status_code == 422
        )
