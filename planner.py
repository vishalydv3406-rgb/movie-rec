"""Build a fixed-length programme starting with a given film."""

from collections import defaultdict
from heapq import nlargest

from pydantic import BaseModel, ConfigDict, Field

from catalog import Film


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opening_id: int = Field(gt=0, le=2147483647)
    budget: int = Field(ge=1, le=1440)
    intermission: int = Field(default=10, ge=0, le=90)
    count: int = Field(default=2, ge=2, le=6)
    genres: list[str] = Field(default_factory=list, max_length=20)
    decades: list[int] = Field(default_factory=list, max_length=30)
    min_rating: float = Field(default=0, ge=0, le=10)
    max_minutes: int = Field(default=1440, ge=1, le=1440)
    shared: bool = True
    franchises: bool = False


def quality(f: Film, opening: Film, group: bool) -> float:
    related = len(set(f.genres).intersection(opening.genres))
    sequel = group and opening.collection and f.collection == opening.collection
    return round(f.rank + 0.15 * related + int(bool(sequel)), 5)


def select_films(rows: list, slots: int, remaining: int, optimal: bool):
    """Eliminate dominated films before solving exact-cardinality 0/1 knapsack."""
    by_time = defaultdict(list)
    for value, film in rows:
        by_time[film.runtime].append((value, film.id, film))
    shortlist = []
    best = []
    for minutes in sorted(by_time):
        for row in nlargest(slots, by_time[minutes]):
            # At most slots-1 of the cheaper, better films can already be in a solution.
            if len(best) == slots and row[0] <= best[-1]:
                break
            shortlist.append(row)
            best = nlargest(slots, best + [row[0]])
    if not optimal:
        budget = remaining
        chosen = []
        for _, _, film in sorted(shortlist, reverse=True):
            if film.runtime <= remaining:
                chosen.append(film)
                remaining -= film.runtime
                if len(chosen) == slots:
                    return chosen
        shortest = [f for _, _, f in shortlist[:slots]]
        return shortest if len(shortest) == slots and sum(f.runtime for f in shortest) <= budget else []
    dp = [{} for _ in range(slots + 1)]
    dp[0][0] = (0, [])
    for value, _, film in shortlist:
        for n in range(slots, 0, -1):
            for used, (score, chosen) in dp[n - 1].items():
                length = used + film.runtime
                if length <= remaining and score + value > dp[n].get(length, (-1,))[0]:
                    dp[n][length] = (score + value, chosen + [film])
    return max(dp[-1].values(), key=lambda item: item[0], default=(0, []))[1]


def edge(a: Film, b: Film, group: bool):
    union = set(a.genres).union(b.genres)
    similarity = len(set(a.genres).intersection(b.genres)) / max(len(union), 1)
    return (bool(group and a.collection and a.collection == b.collection), similarity, b.rank, -b.id)


def plan(films: dict[int, Film], options: Options, optimal: bool = True) -> dict | None:
    first = films.get(options.opening_id)
    slots = options.count - 1
    breaks = options.intermission * slots
    if not first or not 0 < first.runtime <= options.max_minutes:
        return None
    remaining = options.budget - breaks - first.runtime
    if remaining < slots:
        return None
    groups = first.genres if options.shared else (None,)
    buckets = {g: [] for g in groups}
    wanted = set(options.genres)
    for film in films.values():
        if film.id == first.id or not 0 < film.runtime <= min(options.max_minutes, remaining):
            continue
        if film.rating < options.min_rating or (wanted and not wanted.intersection(film.genres)):
            continue
        if options.decades and film.year // 10 * 10 not in options.decades:
            continue
        for genre in groups:
            if not genre or genre in film.genres:
                buckets[genre].append((quality(film, first, options.franchises), film))

    def objective(items):
        return sum(quality(f, first, options.franchises) for f in items)

    others = max(
        (select_films(rows, slots, remaining, optimal) for rows in buckets.values()),
        key=objective,
        default=[],
    )
    if not others:
        return None
    score = objective(others)
    sequence = [first]
    while others:
        nxt = max(others, key=lambda f: edge(sequence[-1], f, options.franchises))
        sequence.append(nxt)
        others.remove(nxt)
    runtime = sum(f.runtime for f in sequence)
    result = []
    for f in sequence:
        reasons = ["Your opening film"] if f == first else [f"Vote-weighted rating {f.rank:.2f}"]
        if f != first:
            shared = sorted(set(f.genres).intersection(first.genres))
            if shared:
                reasons.append("Shares " + ", ".join(shared))
            if options.franchises and f.collection and f.collection == first.collection:
                reasons.append("Same franchise")
        result.append({**f.card(), "why": reasons})
    return dict(
        items=result,
        runtime=runtime,
        breaks=breaks,
        total=runtime + breaks,
        spare=options.budget - runtime - breaks,
        score=round(score, 4),
        algorithm="optimal" if optimal else "greedy",
    )
