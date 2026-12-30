# Vishal Rangmanch 3.0

A film archive, personal recommendation engine and movie-night planner built on [movie-rec](https://github.com/master-temp/movie-rec). Search **45,421 films** from a bundled historical snapshot, discover a mystery screening, or fit up to six films and their intermissions into one evening.

![Vishal Rangmanch film archive](docs/screenshots/archive.png)

[Personalized picks](docs/screenshots/personal.png) · [Planner](docs/screenshots/planner.png) · [Engineering log](DEVELOPMENT_STATUS.md) · [Ranking results](docs/evaluation.json) · [Deployment](docs/deployment.md)

## Discover with विशाल रंगमंच

- Ask Rangmanch for “Hindi comedies under 2 hours” or “I just watched Interstellar. Suggest something similar.” Use Refine for mood, country, language, time, rating and novelty. The family filter uses genre tags and cannot guarantee age suitability.
- Group picks accepts 2–6 exact archive titles. The semantic group score blends mean similarity (55%) and the lowest member similarity (45%), alongside genre overlap, audience quality and novelty.
- Open a film to follow curated genre links into other catalogs. Use Progress & collections to log a completed title. My DNA shows weighted genre shares from saved and highly rated archive films, collections and monthly or yearly totals. Only completed films with known runtimes contribute hours.
- Cloud accounts sync progress. Use My DNA to import older browser progress. Device profiles encrypt progress with the library. Guest saves use local storage. Shared links contain up to 40 archive film IDs. JSON exports are unencrypted.
- Club offers opt-in member profiles, playlists, following, film discussions and 24-hour votes with four-second refresh. Chat uses the server's archive search by default.
- In Ask Rangmanch → Start a conversation, select on-device AI to generate a short English explanation for the first archive match. The first send fetches about 390 MB from Hugging Face and jsDelivr. The runtime is integrity-checked and the model revision is pinned. Browser storage limits can require a repeat download. Close chat to release the worker. Generated text can be inaccurate.
- In auto-detect, say “I liked Interstellar” to get a movie, series, anime, song and novel in one response. The film archive and a curated set of TVmaze, Kitsu, Apple and Open Library entries supply the picks. Ratings of four or five stars influence ranking. Saved and rated items are deprioritized. Each pick has an explanation, with an additional cloud comparison for the movie when available.
- Song details offer Spotify, YouTube Music and Apple Music links. Novel details offer Amazon Kindle India and Google Books links. Matching uses public catalog IDs, Lab86 Music, Open Library and provider listings. When an exact match cannot be identified, the button says Search. Access depends on region, edition and provider account.
- Open a movie, series or anime and select Where to watch. India offers load automatically from [JustWatch India](https://www.justwatch.com/in) and link to the provider. Subscription, ad-supported, free, rent and buy offers are labeled separately. Availability may change and individual platforms may require sign-in. If the catalog cannot verify the title, use the JustWatch search link. You can also play available YouTube trailers or save personal HTTPS streaming links per profile in this browser. Encrypted profiles keep links only until the detail view closes. Availability and embedding depend on the provider.
- Ask Rangmanch opens in Free cloud AI mode for guests and members. Choose Movies, Series, Anime, Music or Novels, or name the media type in the question. Use Advanced movie filters for the archive form. Only public catalog metadata and extracted preferences are sent to [APIAIFree](https://apiaifree.com/). External catalogs receive title or artist search terms. Free requests never use paid gateway credentials. Availability depends on provider quotas.
- Profile → Release calendar lists upcoming films and US TV episodes with downloadable reminders. Sources include [Hindi](https://en.wikipedia.org/wiki/List_of_Hindi_films_of_2027) and [US](https://en.wikipedia.org/wiki/List_of_American_films_of_2027) film release dates from Wikipedia contributors, Cinemeta, optional TMDB, and TVmaze. Saved listings use a dated subset of those tables if the upstream schedule fails. Verify dates locally before making plans.

### Vercel accounts

Production Vercel deployments without a signing key use random server-backed access tokens, storing only hashes in PostgreSQL. Adding a signing key switches new access tokens to JWT. Both modes use revocable sessions with rotating refresh tokens.

Use a dedicated PostgreSQL DATABASE_URL and a stable random JWT_SECRET of at least 32 characters. The production feature check applies Alembic migrations on an empty or recognized schema under a transaction lock. It loads basic archive metadata and genres when the movie table is empty. Other environments use the manual migration and import commands below. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET for web OAuth and register the production HTTPS origin followed by `/api/v1/google/callback`. PUBLIC_ORIGIN overrides Vercel’s project production URL. Google accounts are separate from password and device profiles. Check `/api/v1/features` after deployment.
- Install the web app from a supporting browser. Offline mode supplies a reconnect screen. Searches and accounts need a connection.

The API loads the 96-dimensional latent semantic index on first discovery request. Run `python -m scripts.build_discovery` after changing the archive. It projects TF-IDF features with truncated SVD and stores quantized film vectors, token weights and filter metadata. Natural language filters use rules. Cross-media suggestions use curated themes. Trailer embeds load on request where a YouTube ID is available.

## Try it

The [web interface](http://localhost:8000/) runs on the FastAPI port. **All** searches the archive plus newer films, series, anime, songs and fiction in parallel. An explicit multi-catalog search sends your query to Cinemeta, TVmaze, Kitsu, Apple and Open Library. Choose **Film archive** for local-only title searches, spelling suggestions, audience filters and pagination. Open a result to rate it out of five, save it, or follow a YouTube trailer or search link. **Surprise me** picks a result from the current selection.

Sign in for an account library when PostgreSQL and a stable signing secret are configured. Apply `python -m alembic upgrade head` before updating existing installations. Browser sessions use HttpOnly cookies. The new `media_entries` table stores non-archive saves and scores separately from archive recommendation signals. On Vercel without a PostgreSQL URL and signing secret, the web interface offers encrypted device profiles limited to one browser. Reloading locks a device profile. Losing the password or clearing site data makes those saves unrecoverable. Guest saves are separate and unencrypted. Run `python -m scripts.build_imdb` when refreshing the archive to update trailer lookups.

```bash
git clone https://github.com/vishalydv3406-rgb/movie-rec.git
cd movie-rec
docker compose up --build
```

Open [Vishal Rangmanch](http://localhost:8501) or the [interactive API](http://localhost:8000/docs). The first launch downloads the images, generates installation-specific secrets, migrates PostgreSQL, imports the archive and builds the sparse search index. Wait for the API readiness check. Run `docker compose down` to stop services. Keep the database and keys volumes together across restarts. Deleting them loses accounts or database access.

- **Guest** — open **For you**, love a film, then choose Close matches, Branch out or Adventurous. Reveal a mystery screening from clues. Browser storage holds guest reactions and discovery mode. The guest watchlist lasts for the Streamlit session.
- **Account** — create a username and password, set preferred genres, years, rating and runtime, and save. Use film details to rate, love, pass, favourite, write a private review or mark watched. **My library** keeps saved archive films and movie nights across sign-ins. Live-only titles outside the archive can be saved for the session.
- **Privacy** — sign-in state stays in the server-side Streamlit session. A new session can require signing in again. Recording opened films is optional and defaults off. Only opted-in accounts contribute to other viewers’ recommendations. Guest activity stays separate.
- **Movie night** — find an opening film under **Double features**. Use the classic pairing list or **Optimized programme** for more films, decades, genres, franchise grouping and a complete time calculation.
- **Live listings** — configure a TMDB API key for current trending, popular, upcoming, now-playing and top-rated feeds, cast, trailers and search suggestions. The historical archive, account features and planner work without it. Posters use TMDB when reachable and locally styled covers otherwise.

## Architecture

```mermaid
flowchart LR
  Client[Browser] --> Web[Streamlit]
  Web --> CSV[Bundled archive]
  Web --> API[FastAPI]
  API --> PG[(PostgreSQL)]
  API --> Redis[(Redis)]
  API --> TMDB[TMDB]
  API --> Index[Sparse TF-IDF index]
  Beat[Celery beat] --> Redis
  Redis --> Worker[Celery worker]
  Worker --> PG
  Worker --> Index
  Worker --> TMDB
  Prom[Prometheus] --> API
  Grafana --> Prom
```

| Path | Responsibility |
| --- | --- |
| `app.py`, `frontend/`, `programme.css` | Streamlit navigation, account client, forms, programme and poster components |
| `catalog.py`, `taste.py`, `profile_state.py`, `taste_storage/` | Historical metadata, guest ranking and browser storage |
| `main.py`, `backend/` | ASGI entry point, Pydantic schemas, auth, SQLAlchemy, recommendations, TMDB, tasks and telemetry |
| `planner.py` | Pure shared planner for Streamlit and HTTP |
| `migrations/`, `scripts/` | Alembic schema, offline evaluation, load tests, screenshots and release tools |
| `tests/`, `monitoring/`, `.github/workflows/` | Pytest, Grafana, Prometheus and GitHub Actions |

FastAPI uses synchronous SQLAlchemy sessions in worker threads with bounded PostgreSQL pools. Asynchronous TMDB calls keep network waits off the event loop. Request IDs, redacted validation errors, aggregate metrics and JSON request logs avoid raw inputs. A per-process rate limiter protects login and general traffic. Use an edge limiter for multiple replicas.

## Python development

### Vercel

The public archive uses a compact, precomputed snapshot in `backend/archive.json.gz`. The homepage reads only the first twelve cards. Search and similar-film links use the remaining index without fitting a model during the request. Refresh it with `python -m scripts.build_archive` whenever the bundled CSV or TF-IDF features change, then commit the generated file. The authenticated recommendation API continues to use live account activity.

Deploy the repository root with the FastAPI preset and default install and build settings. Python 3.12, `pyproject.toml` and `uv.lock` define the API environment. After editing API dependencies, run `uv lock` and commit both files. The entry point is `main:app`. The root page serves a lightweight archive with search and similar films directly from the CSV. Check `/health` and `/docs`.

For accounts, set `DATABASE_URL` to a managed PostgreSQL database, set a strong `JWT_SECRET` and `APP_ENV=production`, then run migrations and the importer against that database from the full environment below. Use `/ready` to verify the imported catalog. Serverless local storage cannot persist accounts. Host the full Streamlit interface and Celery services separately or run Compose. The existing requirements files cover the full stack.

### Full stack

Use Python 3.11 and a fresh virtual environment. Activate with `.\\.venv\\Scripts\\Activate.ps1` in PowerShell or `source .venv/bin/activate` on Unix.

```bash
python -m venv .venv
# Activate the environment here
python -m pip install --upgrade pip wheel "setuptools>=84.1.0"
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m backend.importer
python -m backend.ml
python -m uvicorn main:app --no-access-log --port 8000
```

In a second activated terminal run `python -m streamlit run app.py`. For a frontend-only guest preview, install production requirements and run Streamlit directly. For manual Celery operation on Linux set Redis first and run `celery -A backend.tasks:queue worker -l INFO` and one `celery -A backend.tasks:queue beat -l INFO`. Compose handles both automatically.

Copy `.env.example` to an ignored `.env` for local overrides. Compose supplies internal URLs and generated credentials. Native Python uses SQLite by default for development. The hosted legacy URL is used only for public listings if no override is defined.

| Variable | Meaning |
| --- | --- |
| `DATABASE_URL` | Native SQLAlchemy URL, preferably `postgresql+psycopg://…`. Defaults to `sqlite:///matinee.db` |
| `APP_ENV`, `JWT_SECRET` | Set production and a random secret of at least 32 characters. Development generates a temporary key if omitted |
| `REDIS_URL` | Cache, broker and job results. Omit for uncached API operation |
| `MODEL_DIR` | Shared writable model directory. Native default `.local/models` |
| `MATINEE_API_URL` | Trusted account API origin, default loopback port 8000. Use a private network or HTTPS |
| `MOVIE_API_URL`, `TMDB_API_KEY` | Public listings endpoint and optional backend key. The sample points to loopback |
| `CORS_ORIGINS` | Comma-separated allowed origins, empty by default |
| `CONTENT_WEIGHT`, `COLLAB_WEIGHT`, `POPULARITY_WEIGHT` | Nonnegative weights with positive sum. Defaults 0.55, 0.30 and 0.15 |
| `NOTIFY_ADDRESS`, `SMTP_HOST`, `SMTP_FROM`, `SMTP_USER`, `SMTP_PASSWORD` | Optional operator digest via TLS on port 465. Inject into the worker only |
| `GRAFANA_PASSWORD` | Required only for the monitoring overlay |

## API and data model

[Database design and table reference](docs/database.md) · [Full-size ER diagram](docs/database.png) · [Zoomable SVG](docs/database.svg)

![Vishal Rangmanch database schema and entity relationships](docs/database.png)

[Swagger](http://localhost:8000/docs) and [OpenAPI JSON](http://localhost:8000/openapi.json) document request formats. Prefix these routes with `/api/v1`. Send an access token as `Authorization: Bearer <token>`. Rotate the single-use refresh token on renewal. Logout revokes the session. Access tokens last 15 minutes. Session lifetime is 30 days.

| Method | Routes |
| --- | --- |
| POST | `/auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout` |
| GET, PATCH | `/users/me` |
| GET | `/movies`, `/movies/search`, `/movies/{id}`, `/recommendations/personalized`, `/recommendations/similar/{id}`, `/recommendations/trending` |
| GET, POST | `/ratings`, `/users/me/history`, `/watchlists`, `/plans` |
| GET | `/ratings/{id}`, `/watchlists/ids` |
| POST, DELETE | Write with `POST /reviews`. Remove with `DELETE /reviews/{id}` or `DELETE /watchlists/{id}` |
| POST | `/double-features/plan`, `/double-features/optimize` |
| GET • admin | `/admin/metrics`, `/admin/recommendation-evaluation` |

Lists use `items`. Paged shelves accept `limit` and `offset` and return `more`. Error bodies contain `detail`. Use the response’s `X-Request-ID` for debugging. Legacy GET routes remain at `/health`, `/home`, `/tmdb/search`, `/movie/id/{tmdb_id}`, `/recommend/genre`, `/recommend/tfidf` and `/movie/search`. Readiness uses `/ready`. Restrict `/metrics` to internal scrapers.

Movies use TMDB IDs. A join table connects movies and genres. Each user owns one preferences row, multiple revoked-or-active sessions and timestamped plans and recommendation logs. Ratings, reviews, history and watchlists use composite owner and movie keys. History stores latest viewed and watched timestamps per film. Plans store ordered IDs validated at save time. Recommendation logs expire after 30 days. See [schema](backend/db.py) and [migration](migrations/versions/) for foreign keys, constraints and indexes. Administrator status is granted via a trusted database operator only.

## Engineering notes

Read [Algorithms and evaluation](docs/algorithms.md) for model design, comparative results, planner complexity and reproducibility. [Operations](docs/deployment.md) covers caching, scheduled work, monitoring, costs and AWS release controls. See the [validation record](DEVELOPMENT_STATUS.md) for measured performance and outstanding checks.

```bash
python -m ruff format --check .
python -m ruff check .
python -m pytest -q
python -m pip_audit --strict
docker compose exec -T api python -m scripts.smoke
docker compose --profile test run --rm --no-deps load
```

Use `MATINEE_TEST_URL` only for an empty, disposable PostgreSQL database ending in `_test`. Tests create and remove their tables. Omit the variable for isolated SQLite tests. Screenshots were taken with headless Chrome using the fallback artwork. Install Playwright separately and run `python -m scripts.screenshots` against a local preview to reproduce them.

## Limitations and next steps

The bundled data is historical. Live-only movies are outside the current training and persistence catalog. The scheduled metadata job refreshes existing popular films in SQL, while ranking uses the versioned snapshot. Next steps include incremental catalog ingestion, precomputed sparse neighbour indexes as interaction volume grows, and a consent-based online comparison of discovery settings. External feeds, alert delivery and cloud deployment need separate credentials.

This project uses TMDB data and is not endorsed or certified by TMDB. The upstream notebook and pickle files remain for provenance. The server rebuilds an ID-aligned index and never executes the pickle files.



### In-page music previews

Open Search → Music → Browse 30-second previews. Select a movement and press Play. The player loads a short, locally served MP3 on demand. The same catalog IDs get previews in normal search and saved items.

The first collection uses J. S. Bach’s Goldberg Variations (BWV 988, first edition 1741), performed by Kimiko Ishizaka for [Open Goldberg](https://commons.wikimedia.org/wiki/File:Goldberg_Variations_01_Aria.ogg). Each clip links to its source. The optional build tool `scripts/build_previews.py` uses the free Wikimedia Commons API for recording metadata and public-domain files and Apple lookup for catalog IDs only. Run in a development environment with httpx and imageio-ffmpeg. No API key or converter is needed at runtime. Other tracks retain provider links and the local file option.
