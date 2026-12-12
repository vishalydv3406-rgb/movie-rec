# Movie Rec

A Streamlit movie discovery app with a FastAPI backend. The bundled historical catalog contains more than 45,000 titles. Search, film details, recommendations, and watchlists run locally without a TMDB key or a separate backend. Poster images require an internet connection and can be disabled in the sidebar.

## What changed in this fork

- **Explore:** Search display or original titles, filter by year, genres, language, rating, and vote count, and browse paginated results. Top-rated sorting weights the number of votes.
- **Recommendations:** Pick Balanced, Similar story, or Similar genres. Each result shows the genres or story terms it shares with the selected film. Recommendations are rebuilt from the CSV with TF-IDF and sparse cosine similarity; no serialized model is loaded.
- **Watchlist:** Save films in the current session, then export or restore the list as a CSV. Detail pages have shareable URLs such as `?movie=862`.
- **Live TMDB:** Trending, popular, top-rated, now-playing, and upcoming lists remain optional. Search current titles and view live cast, ratings, and available trailers. Live results may include releases not present in the historical catalog.

## Run locally

Requires Python 3.12. From the repository root:

```bash
python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows PowerShell instead: .\.venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open Streamlit at `http://localhost:8501`. Try **Toy Story** or use Explore without entering a title. No `.env` file is needed.

Run the JSON API in another terminal with the same environment active:

```bash
python -m uvicorn main:app
```

API docs: `http://127.0.0.1:8000/docs`

| Endpoint | Example |
| --- | --- |
| Health | `/health` |
| Filter options | `/catalog/filters` |
| Search | `/catalog/movies?q=toy+story&genre=Animation&limit=12` |
| Movie details | `/catalog/movies/862` |
| Recommendations | `/catalog/movies/862/recommendations?mode=story&limit=8` |

### Enable live data

Copy `.env.example` to `.env`, set your own `TMDB_API_KEY`, and restart the API. Leave `MOVIE_REC_API_URL` unchanged for local use. For a remote deployment, set it to your own API URL in the Streamlit environment. Keep the key in the API environment, not in the repository. The app does not contact the original project's API.

The local catalog is a historical snapshot, not a current release listing. Catalog ratings, votes, and popularity are values from that snapshot. Similarity scores rank suggestions; they are not confidence percentages.

## Verify changes

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check app.py main.py catalog.py watchlist.py tests
```

Tests exercise the dataset and ranking, API contracts, watchlist CSV, and Streamlit search-to-watchlist journey. The live feed is tested with a mock, not a real token.

## Credits

Forked from [master-temp/movie-rec](https://github.com/master-temp/movie-rec), which supplied the historical catalog and original Streamlit/FastAPI project. The upstream repository does not include a license file; this fork does not relicense upstream code or assets. The legacy notebook and model artifacts are retained for reference and are not needed to run the app.

This product uses the TMDB API but is not endorsed or certified by TMDB.
