# Matinée database design

[Full-resolution PNG](database.png) · [Zoomable SVG](database.svg) · [SQLAlchemy models](../backend/db.py) · [Alembic migration](../migrations/versions/862ccac105d3_relational_application_schema.py)

![Matinée entity relationship diagram showing 13 tables and 15 foreign keys](database.png)

## How to read the schema

A film can belong to several genres and a viewer can interact with many films. The database stores the catalog once. A viewer who saves, rates and reviews the same film creates three separate records, each identified by the same user and movie IDs.

| Table | Key | Purpose and constraints |
| --- | --- | --- |
| `users` | `id` | Unique username, display name, password hash, administrator flag and cache revision |
| `sessions` | `id` | Each sign-in has its own expiry and unique refresh token hash |
| `preferences` | `user_id` | At most one row per user, created during registration. Stores genre choices, runtime, rating, years, discovery mode and consent |
| `movies` | `id` | Stable TMDB identifier, title and optional metadata. The audience rating is separate from personal scores |
| `genres` | `id` | One unique name per genre |
| `media_entries` | `user_id, kind, external_id` | Saved titles and personal ratings in additional catalogs, with a display snapshot and owner foreign key |
| `movie_genres` | `movie_id, genre_id` | Many-to-many join that prevents duplicate genre assignments |
| `ratings` | `user_id, movie_id` | Optional 1–5 score, optional love or pass reaction and a favourite flag |
| `reviews` | `user_id, movie_id` | One editable private review per viewer and film |
| `watchlists` | `user_id, movie_id` | One saved entry per viewer and film |
| `history` | `user_id, movie_id` | Latest viewed and watched timestamps for each viewer and film |
| `plans` | `id` | Ordered movie IDs, intermission in minutes and creation time |
| `recommendation_logs` | `id` | Ordered recommendation IDs for one viewer and generation time |

## Integrity and ownership

- Every viewer activity row references exactly one user and one film. A composite primary key prevents duplicate rows for the same pair within each activity table.
- The API derives the owner from the authenticated session. Deleting a user cascades to their sessions, preferences, activity, plans and recommendation logs.
- Deleting a film removes its genre links. Existing ratings, reviews, watchlist entries or history prevent deletion until those references are addressed.
- The API validates preferred genre names and checks that a plan contains two to six distinct archive films with known runtimes. Saving a plan and adding its films to the watchlist can share one transaction.
- JSON preserves order in `plans.movie_ids` and `recommendation_logs.movie_ids`. PostgreSQL does not enforce foreign keys inside these arrays or `preferences.genres`. If individual plan entries need database-level integrity, a future `plan_movies(plan_id, position, movie_id)` table could preserve order and reference each film.

## Query paths

The catalog indexes title, year, audience rating and collection. The genre join has a reverse index for finding films by genre. Ratings have a movie-first index for collaborative queries. Watchlists and history use owner and update time for recent activity. Session expiry and log creation indexes support scheduled cleanup. Time fields store Unix seconds.

This diagram represents migration [961d3287a46f](../migrations/versions/961d3287a46f_media_entries.py). To check schema drift against a configured database, run `python -m alembic check` after applying migrations.
