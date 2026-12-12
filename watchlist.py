"""Portable watchlists. Only known IDs are imported; labels come from the catalog."""

import csv
import io
import re

MAX_ITEMS = 300
MAX_UPLOAD = 256 * 1024


def _spreadsheet_text(value: str) -> str:
    return "'" + value if value.lstrip()[:1] in ("=", "+", "-", "@") else value


def export_watchlist(movies) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["tmdb_id", "title", "year", "genres"])
    for movie in movies:
        writer.writerow(
            [
                movie.id,
                _spreadsheet_text(movie.title),
                movie.year or "",
                _spreadsheet_text(", ".join(movie.genres)),
            ]
        )
    return output.getvalue()


def import_watchlist(data: bytes, known_ids) -> list[int]:
    if len(data) > MAX_UPLOAD:
        raise ValueError("Watchlist CSV must be 256 KB or smaller.")
    try:
        text = data.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text), strict=True)
        if "tmdb_id" not in (reader.fieldnames or []):
            raise ValueError("The CSV needs a tmdb_id column.")
        result = {}
        for row in reader:
            value = (row.get("tmdb_id") or "").strip()
            if re.fullmatch(r"[0-9]{1,12}", value):
                movie_id = int(value)
                if movie_id in known_ids:
                    result[movie_id] = None
            if len(result) >= MAX_ITEMS:
                break
        return list(result)
    except (UnicodeError, csv.Error) as error:
        raise ValueError("Watchlist is not a valid UTF-8 CSV.") from error
