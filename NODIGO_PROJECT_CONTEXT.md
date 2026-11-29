# Nodigo Circles — Project Context (for development, fixes, optimization, new features)

Upload this file at the start of any new chat together with the file(s) you want changed.
Last reviewed against: app.py (5,271 lines), db_queries.txt, ReadMe.txt, SQL_fix_queries.txt, requirements.txt, _env (keys only).

## 1. Stack
- Python / Flask + Flask-SocketIO (+ simple-websocket, gunicorn), Flask-Session
- PostgreSQL via psycopg2 (RealDictCursor, `sslmode=require`), hosted on Render (per _env comments)
- Jinja templates (`templates/nc/...`), static JS (`static/js/nodigo_circles.js`, `nc_presence.js`)
- Other requirements present: oracledb, mysql-connector-python, JPype1, pandas, lxml, ollama, beautifulsoup4, black, jsbeautifier, cssbeautifier, netifaces, tzdata
  (the app also has non-social features: quiz results, chat rooms, AI conversations)

## 2. Conventions in app.py
- `get_db()` stores one connection per request in `g.db`; closed in `@app.teardown_appcontext close_db`.
- `query_one(sql, params)` helper for single-row reads.
- Session keys: `session["user_id"]`, `session["username"]`.
- Pattern for writes: `db.commit()` on success, `db.rollback()` on failure, `cur.close()` in `finally`.
- Log real errors with `app.logger.exception(...)`; show only safe flash messages to users.
- Patch existing routes. Never add a duplicate route or endpoint name (e.g. `nodigocircles_home_feed`, `nc_share_post`).

## 3. Route map (current app.py, by line)
| Area | Routes |
|---|---|
| Auth | `/` (login), `/logout`, `/register` |
| Settings / profile | `/nc/settings`, `/nc/update-introduction`, `/nc/profile[/<username>]` |
| Presence | `POST /nc/presence/heartbeat` |
| Friends | `/nc/friends/request/<id>`, `accept/<id>`, `decline/<id>`, `cancel/<id>`, `remove/<id>`, `GET /nc/friends[/<username>]` |
| Search | `GET /nc/search` |
| Feed / posts | `/nc/home` (GET+POST, `nodigocircles_home_feed`), `POST /nc/moments`, `/nc/posts/<id>/share`, `/edit`, `/delete`, `GET /nc/posts/<id>`, `POST|DELETE /nc/posts/<id>/save` |
| Comments | `GET|POST /nc/posts/<id>/comments`, `PATCH|DELETE /nc/comments/<id>`, `GET /nc/comments/counts` |
| Notifications | `/nc/notifications`, `/<id>/open`, `/<id>/read`, `/read-all`, `/unread-count` |
| Direct messages | `/nc/messages`, `/start`, `/<conv_id>`, `/<conv_id>/history`, `/<conv_id>/send`, `/unread-count`, `/sidebar-data`, `/search-people`, `/presence` |
| Socket.IO events | `nc_dm_sidebar_join`, `nc_dm_join`, `nc_dm_typing` |
| Context processors | saved theme, presence status, profile card data, notification unread count, messages sidebar data |

IMPORTANT: ReadMe.txt mentions `/nodigo-circles/...` URLs, but the real code uses `/nc/...`. Treat app.py as the source of truth; the ReadMe is partly outdated.

## 4. Database tables (see db_queries.txt for full DDL)
Core app: `users`, `results`, `chat_rooms`, `chat_messages`, `message_reactions`, `ai_conversations`, `ai_messages`, `notifications`
Nodigo Circles (`public.nc_*`): `nc_posts`, `nc_post_shares`, `nc_post_likes`, `nc_post_comments`, `nc_post_bookmarks`, `nc_saved_posts`, `nc_post_stats`, `nc_moments`, `nc_user_presence`, `nc_friendships`, `nc_projects`, `nc_notifications`, `nc_dm_conversations`, `nc_dm_messages`, `nc_user_settings`

Rule: new post = INSERT into `nc_posts`; repost = INSERT into `nc_post_shares` (references an existing post). Never mix them.

## 5. Known issues / open items
1. `users.introduction` column: README says verification returned 0 rows after a lock problem. app.py has `/nc/update-introduction`, so confirm the column exists on the live DB before relying on it.
2. Lock troubleshooting: use `SET lock_timeout = '3s'` before ALTER TABLE; diagnose with the queries in SQL_fix_queries.txt (`pg_locks`, `pg_blocking_pids`). Never terminate a backend you haven't identified.
3. Moments cleanup runs only when `/nc/home` is requested (not while the app is stopped).
4. Presence is "online" if `last_seen` is within 90 s (heartbeat every 30 s).
5. Demo JS (e.g. "Rae Santos") must not create fake posts; posts must be saved server-side first.

## 6. Security and production checklist (found during review)
- **Credentials:** `_env` contains real-looking secrets (DB password, DATABASE_URL, SECRET_KEY). Rotate them if this file was shared anywhere, never upload it again (share key names only), and make sure `.env` is in `.gitignore`.
- `app.secret_key = os.getenv("SECRET_KEY") or os.urandom(24)`: if SECRET_KEY is missing, every restart/worker logs everyone out. Fail loudly instead.
- `socketio.run(..., debug=True)` at the bottom: debug must be off in production (use gunicorn with an eventlet/gevent or threading worker for Socket.IO).
- No CSRF protection visible on the many POST/PATCH/DELETE routes: consider Flask-WTF `CSRFProtect` (send token in fetch headers).
- Check upload validation (images in posts/moments), file size limits (`MAX_CONTENT_LENGTH`), and per-user authorization on edit/delete routes.
- `sslmode=require` with a new connection per request: consider a connection pool (`psycopg2.pool.ThreadedConnectionPool`) to reduce latency on Render.

## 7. Optimization ideas (candidates, not yet done)
- Connection pooling (above).
- Replace per-request context processors that run several queries (profile card, notifications, messages sidebar) with one combined query or short-lived cache.
- Verify indexes against real query patterns (`EXPLAIN ANALYZE` on the `/nc/home` feed CTE, comments, DM history).
- Paginate feed, comments, and DM history (keyset pagination on `id`/`created_at`).
- Use `nc_post_stats` counters (or triggers) instead of COUNT(*) per post in the feed.
- app.py is a 5k-line single file: split into Blueprints (`auth`, `profile`, `friends`, `feed`, `comments`, `notifications`, `messages`) with a shared `db.py`.

## 8. How to ask for changes in a new chat
1. Upload this file + the current `app.py` (and template/JS involved).
2. Say: goal (fix / optimize / new feature), the route or file, the exact error or behavior, and the DB state if relevant (`current_database()`, `information_schema` output).
3. Ask for patches to specific functions only, not a full app.py rewrite.
