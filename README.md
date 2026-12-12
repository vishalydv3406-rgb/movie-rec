# Movie Recommender

A movie discovery app with a Streamlit interface and a FastAPI backend. It combines TMDB movie data with local TF-IDF recommendations.

## Features

- Browse trending, popular, top-rated, now-playing, and upcoming movies.
- Search TMDB titles and open a detail page from the results.
- See movie ratings, runtime, genres, synopsis, cast, and an available YouTube trailer.
- Save movies to a session watchlist while browsing.
- Get content-similarity recommendations from the included TF-IDF model and genre recommendations from TMDB.
- Configure the API URL for local development or a hosted backend.

## Requirements

- Python 3.11
- A TMDB API key for the FastAPI backend

## Run locally

1. Create and activate a virtual environment, then install dependencies:

   ```bash
   python -m venv .venv
   # Windows: .venv\Scripts\activate
   # macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. Create `.env` from `.env.example` and add your TMDB API key.

3. Start the API in one terminal:

   ```bash
   uvicorn main:app --reload --port 8000
   ```

4. In another terminal, point the Streamlit app at the local API and start it:

   ```bash
   # Windows PowerShell
   $env:MOVIE_API_URL = "http://127.0.0.1:8000"
   streamlit run app.py
   ```

   On macOS/Linux, use `MOVIE_API_URL=http://127.0.0.1:8000 streamlit run app.py`.

The frontend defaults to the hosted API at `https://movie-rec-466x.onrender.com`. Set `MOVIE_API_URL` to override it.

## API routes

- `GET /health` — health status
- `GET /home?category=trending&limit=24` — movie feed
- `GET /tmdb/search?query=batman` — title search
- `GET /movie/id/{tmdb_id}` — details, cast, and trailer metadata
- `GET /recommend/genre?tmdb_id={id}` — genre recommendations
- `GET /recommend/tfidf?title={title}` — local similarity results
- `GET /movie/search?query={title}` — combined details and recommendations

## Data and secrets

The backend loads `df.pkl`, `indices.pkl`, `tfidf_matrix.pkl`, and `tfidf.pkl` at startup. Keep `.env` and API credentials private; `.env` is ignored by Git. The included model and metadata files are large and are required by the local recommendation routes.


