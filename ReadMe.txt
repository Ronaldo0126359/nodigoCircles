NODIGO CIRCLES — PROJECT README AND TROUBLESHOOTING NOTES
=======================================================
Document purpose
----------------
This document consolidates the Nodigo Circles Flask/PostgreSQL implementation notes and the troubleshooting work discussed through 28 October 2026. Keep it with the project so future development sessions have the important routes, table names, assumptions, changes, verification queries, and known issues in one place.

IMPORTANT STATUS NOTE
--------------------
Some files and code patches were prepared during the conversation, but they have not all been verified against the user's live database or full current app.py. Treat anything labelled “proposed”, “assumed”, or “verify” as a setup/integration task, not proof that it is already installed. Always back up app.py, templates, and database data before changing them.

1. PROJECT OVERVIEW
-------------------
Nodigo Circles is a Flask-based social/community web app with PostgreSQL storage. The project has a social feed, original posts and reposts/shares, Moments/stories, profile cards, and a presence indicator. It uses Jinja templates and front-end JavaScript.

Known application conventions:
- Flask app object: `app`
- Database helper: `get_db()`
- PostgreSQL driver: `psycopg2`
- Templates are under `templates/`; the Nodigo Circles pages discussed here are under `templates/nc/`.
- Static assets are under `static/`, including `static/js/nodigo_circles.js` and the optional `static/js/nc_presence.js`.
- The logged-in user's ID is stored in `session["user_id"]`; username is stored in `session["username"]`.
- The homepage endpoint is `nodigocircles_home_feed`. The earlier implementation was associated with `/nodigo-circles`; confirm the decorator in the current app.py before assuming a URL. Some newer UI links and patches use `/nodigo-circles/...` routes.
- The project may contain older routes for non-social features (for example `/home`). Do not overwrite those routes or reuse their endpoint names.

Recommended database pattern based on code shared:
    db = get_db()
    cur = db.cursor()
    ...
    db.commit()      # after successful writes
    ...
    db.rollback()    # if a transaction fails
    cur.close()      # in finally

The shared get_db() was described as using psycopg2 and a RealDictCursor-style cursor so rows can be accessed as `row["id"]` or `row.get("display_name")`. Confirm the current get_db() implementation in app.py before relying on this behavior.

2. CURRENTLY DISCUSSED FILES / PURPOSES
--------------------------------------
- `app.py`
  Main Flask routes, authentication checks, PostgreSQL statements, feed data retrieval, posting, sharing, Moments cleanup, introduction saving, and presence heartbeat.

- `templates/nc/base.html`
  Shared Nodigo Circles page layout. Contains the mini profile card, avatar initials, display name/username, introduction, three profile stats, online/offline pill, navigation, and shared scripts.

- `templates/nc/home.html`
  Community home feed, post composer, feed rendering, category filters, empty state, Moments display, and share actions. A previous copy had duplicated `postFeed` containers and leftover Jinja `{% else %}` / `{% endfor %}` markup; a fixed copy was produced. Replace the actual project template only after confirming the fixed file contains any local customizations you need.

- `static/js/nodigo_circles.js`
  Main social UI JavaScript. A demo composer had displayed hardcoded “Rae Santos” behavior instead of saving a real post. Ensure the live project has no test/demo code that creates fake posts or reports success without a successful server save.

- `static/js/nc_presence.js`
  Optional live-presence heartbeat JavaScript, paired with the `/nodigo-circles/presence/heartbeat` Flask route and `public.nc_user_presence` table.

- `nc_presence_backend_patch.txt`
  Previous patch containing the heartbeat endpoint and `inject_nc_presence_status()` context processor.

- `create_nc_user_presence.sql`
  SQL to create the live presence table and index.

- `nc_profile_stats_intro_migration.sql`
  Previously prepared SQL to add `users.introduction`, create `nc_friendships` and `nc_projects`, and add indexes. This script was reported as blocked by a PostgreSQL lock. The last verification query for `public.users.introduction` returned zero rows, so do NOT assume the introduction column has been created successfully yet.

- `nc_profile_stats_intro_backend_patch.txt`
  Previous patch for dynamic friend/project/post counts, `nc_introduction` template variable, and the introduction update route.

- `nodigo_circles_base_profile_dynamic.html` / `nodigo_circles_base_presence_fixed.html`
  These are generated template drafts stored in the working environment. Compare a draft with the current `templates/nc/base.html` before copying it, and preserve any local customizations. A generated draft does not automatically update the file in your local project.

Generated artifacts were created in the ChatGPT working environment. The project folder on your PC does not update automatically when a downloadable file is created. You must explicitly download/copy the intended file into the correct project path.

3. AUTHENTICATION AND USER PROFILE DATA
---------------------------------------
Relevant existing user data includes `public.users.id`, `username`, `display_name`, and password/login fields. The code retrieves the current user with:

    SELECT id, username, display_name
    FROM public.users
    WHERE id = %s

The profile name should use the saved display name when present and otherwise fall back to username:

    display_name = (current_user.get("display_name") or current_user["username"]).strip()
    username = current_user["username"]
    name_parts = display_name.split()
    avatar_initials = "".join(part[0] for part in name_parts[:2]).upper() or username[:2].upper()

Check that `session["user_id"]` is set during login. Unauthenticated users should be redirected to `url_for("login")`. When the session user ID no longer exists, clear the session and send the user back to login.

Do not show database exception details to visitors. Use `app.logger.exception(...)` for diagnostics and a safe flash message in the UI.

4. POSTS AND COMMUNITY FEED
---------------------------
The intended primary post table is `public.nc_posts`.

Expected schema used in earlier code:
    CREATE TABLE IF NOT EXISTS public.nc_posts (
        id BIGSERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
        content TEXT NOT NULL CHECK (char_length(btrim(content)) BETWEEN 1 AND 1600),
        post_type VARCHAR(20) NOT NULL DEFAULT 'update'
            CHECK (post_type IN ('update', 'project', 'question')),
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

This is a reference schema. Check the live table before running a new CREATE TABLE statement. `CREATE TABLE IF NOT EXISTS` will not update the columns or constraints of an existing table.

The feed composer must INSERT a post before reporting that it was saved. The earlier bug was identified in `nodigocircles_home_feed()`: the POST branch validated `content` and `post_type`, but then ran a `WITH feed_items AS (...) SELECT ...` query that merely read posts and shares. It did not insert the submitted content into `public.nc_posts`; it then committed and displayed a success message. A SELECT followed by COMMIT does not save a new post.

The POST branch should generally do the following in this order:
1. Read and validate `content` and `post_type`.
2. Validate `post_type` against `update`, `project`, and `question`.
3. INSERT the new content using the currently authenticated `user_id`.
4. Call `RETURNING id` and `db.commit()`.
5. Only after the commit succeeds, show a success flash and redirect (Post/Redirect/Get).
6. If anything fails, `db.rollback()`, write the full error to the server log, and show a safe error message.

Reference insert for the POST branch (adapt to the existing function's `db`, `cur`, and `user_id` names; do not add a duplicate route):

    cur.execute(
        """
        INSERT INTO public.nc_posts (user_id, content, post_type)
        VALUES (%s, %s, %s)
        RETURNING id
        """,
        (user_id, content, post_type),
    )
    saved_post = cur.fetchone()
    db.commit()
    app.logger.info(
        "Nodigo Circles post saved: post_id=%s, user_id=%s",
        saved_post["id"], user_id,
    )

Do not display “post saved” before the INSERT and COMMIT succeed. Do not let demo JavaScript create a fake post in the browser. The UI should submit a real form to Flask.

Post verification query:
    SELECT p.id, p.user_id, u.username, u.display_name,
           p.content, p.post_type, p.created_at
    FROM public.nc_posts AS p
    JOIN public.users AS u ON u.id = p.user_id
    ORDER BY p.id DESC
    LIMIT 20;

If the row appears in PostgreSQL but not in the feed, investigate the SELECT/template/rendering path. If it does not appear, inspect the form action/method, browser Network tab, Flask terminal, route POST branch, transaction handling, and whether Flask and pgAdmin are connected to the same database.

5. POSTS/REPOSTS (SHARES)
-------------------------
The sharing system uses `public.nc_post_shares`. It represents a repost activity that references an existing original post; it does not create a new `nc_posts` row for the same content.

Expected columns used by the feed query:
- `id` (share activity ID)
- `user_id` (the person who shared)
- `post_id` (the original post)
- `created_at`
- A unique constraint on `(user_id, post_id)` to avoid duplicate shares by the same user for the same post.

The feed query uses a CTE named `feed_items` with a `UNION ALL`:
- `feed_kind = 'post'` for original posts.
- `feed_kind = 'share'` for shares joined back to `nc_posts`.

It distinguishes the actor who created the feed activity from the original author, and retrieves `share_count` and `shared_by_me`. Keep the sharing route at module level and only once. The template has used `url_for('nc_share_post', post_id=post.post_id)` in its share form. Confirm that the live route endpoint name matches before installing a template.

Important distinction:
- New post: INSERT into `public.nc_posts`.
- Share/repost: INSERT into `public.nc_post_shares` referencing an existing `nc_posts.id`.
- Never substitute one operation for the other.

6. FEED EMPTY STATES AND TEMPLATE FIXES
---------------------------------------
The community feed should not look broken when there are no records.

Expected user experience:
- If no posts exist, show a friendly “No posts yet” message and invite the user to create the first post.
- If a filter (Updates, Projects, Questions, etc.) has no matching posts, show a filter-specific empty message and allow switching back to All posts.
- Filters should operate on the feed content already rendered or use a properly implemented server-side filter. Do not create demo content for empty states.

One provided `home.html` had these template issues:
- Duplicate `<div id="postFeed" class="column">` container.
- An `{% endblock %}` closing the content block too early.
- Obsolete duplicate post actions after the new dynamic feed.
- Extra unmatched Jinja `{% endif %}`, `{% else %}`, and `{% endfor %}` tags.

A corrected template was created and parsed successfully as Jinja in the working environment. That check only proves the template syntax parses; runtime behavior still depends on the live route's variables and the matching JavaScript.

7. MOMENTS / STORIES
--------------------
The home route uses `public.nc_moments` and queries these fields:
- `id`, `user_id`, `content`, `emoji`, `image_path`, `background_theme`, `created_at`, `expires_at`.

The route cleans expired moments with a statement similar to:

    DELETE FROM public.nc_moments
    WHERE expires_at <= CURRENT_TIMESTAMP
    RETURNING image_path;

After the database deletion commits, it calls `_nc_remove_moment_file(...)` for expired images. It also queries only moments with `expires_at > CURRENT_TIMESTAMP` for rendering.

A default of 24 hours was intended for newly created moments. A default timestamp does not delete old rows by itself. The homepage cleanup runs only when a request invokes the route; it does not run while Flask is completely stopped. A database scheduler (if available and configured) is needed for cleanup that must run while the application is offline. PostgreSQL SQL alone cannot remove image files from a local/static directory; application code needs to remove those files.

One earlier attempt to ALTER the Moments expiry default encountered a PostgreSQL lock timeout. Diagnose blockers before reattempting DDL.

8. PROFILE CARD: INTRODUCTION, FRIENDS, PROJECTS, POSTS
-------------------------------------------------------
The profile card was initially demo content. Earlier template content included:
- Hardcoded introduction: “Making things, learning out loud, and finding my people.”
- Hardcoded counts: `128 friends`, `14 projects`, `8 circles`.

The goal is to replace these with database-backed values:
- Friend count: number of distinct accepted friends, not pending requests.
- Project count: number of project records owned by the signed-in user.
- Post count: number of rows in `public.nc_posts` authored by the signed-in user.
- Introduction: saved per-user profile text, editable through a form.

A migration draft `nc_profile_stats_intro_migration.sql` was prepared. It intends to:
1. Add `public.users.introduction TEXT NOT NULL DEFAULT ''`.
2. Create `public.nc_friendships` with requester, recipient, status (`pending`, `accepted`, `rejected`, `blocked`), timestamps, a no-self-friendship constraint, and a unique requester/recipient pair constraint.
3. Create `public.nc_projects` with `user_id`, title, description, and timestamps.
4. Add indexes for friendship lookup and project/post counting.

WARNING: Creating `nc_friendships` or `nc_projects` is only appropriate if the application does not already have friendship/project tables. If the existing app has those features/tables, adapt the COUNT queries to use the real tables rather than making a duplicate system. The dynamic profile backend currently assumes `public.nc_friendships` and `public.nc_projects`.

The proposed backend context processor exposes:
- `nc_introduction`
- `nc_friend_count`
- `nc_project_count`
- `nc_post_count`

The introduction update endpoint proposed in the patch is:
- `POST /nodigo-circles/profile/introduction`
- Endpoint name: `nc_update_introduction`
- Maximum introduction length: 240 characters
- Updates `public.users.introduction` for the signed-in user, commits, and flashes a success message.

The template form and Flask route must agree on the action URL, field name (`introduction`), and HTTP method (`POST`). The displayed introduction must use the database-provided `nc_introduction` variable, not fixed demo text. The context processor should not be duplicated under the same function name; the existing presence context processor can remain as a separate processor.

Dynamic count SQL concept:
- `nc_post_count` counts `nc_posts` WHERE `user_id = current_user.id`.
- `nc_project_count` counts `nc_projects` WHERE `user_id = current_user.id`.
- `nc_friend_count` counts distinct IDs linked to the current user by accepted friendships in either direction.

If the counts stay zero, confirm the application's post/project/friendship creation code writes to the same tables being counted.

9. ONLINE/OFFLINE PRESENCE
--------------------------
The proposed presence table is `public.nc_user_presence`:

    CREATE TABLE IF NOT EXISTS public.nc_user_presence (
        user_id INTEGER PRIMARY KEY
            REFERENCES public.users(id) ON DELETE CASCADE,
        last_seen TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

It also has an index on `last_seen`.

Backend endpoint proposed in `nc_presence_backend_patch.txt`:
- `POST /nodigo-circles/presence/heartbeat`
- Endpoint name: `nc_presence_heartbeat`
- Requires `session["user_id"]`.
- Upserts `last_seen = CURRENT_TIMESTAMP` and commits.

The presence context processor `inject_nc_presence_status()` considers the user online when `last_seen` is within the previous 90 seconds. The associated `static/js/nc_presence.js` sends a heartbeat every 30 seconds while the page is active. Consequently, the displayed offline state can take up to approximately 90 seconds to register after a browser closes or stops sending heartbeats.

UI fixes included bringing the overlapping initials avatar above the cover/banner using `position`/`z-index`, and replacing the static “Here today” badge with an Online/Offline pill.

Implementation checks:
- Run the presence SQL against the same DB as Flask.
- Add the heartbeat route once at app.py module scope.
- Add the presence context processor once.
- Ensure `base.html` points to `url_for('nc_presence_heartbeat')` and loads `static/js/nc_presence.js`.
- Confirm that the logged-in page responds successfully to heartbeat requests in the browser Network tab.

The prepared presence context processor reports status for the currently signed-in user on their profile card. Showing the online state for every other community member requires querying presence for those users as well; the current patch is not a full presence directory.

10. POSTGRESQL TABLES DISCUSSED
-------------------------------
Core/used by current snippets:
- `public.users` — existing account table; should contain the existing app's user fields, including `id`, `username`, and `display_name`. The `introduction` field is pending verification.
- `public.nc_posts` — original posts.
- `public.nc_post_shares` — share/repost activities.
- `public.nc_moments` — temporary stories/Moments.
- `public.nc_user_presence` — presence heartbeat table, if the presence migration was run successfully.

Proposed for dynamic profile stats (verify whether the existing app already has equivalent tables):
- `public.nc_friendships` — friend-request/accepted-friend relationships.
- `public.nc_projects` — a user's projects.

Other interaction tables mentioned in earlier consolidated SQL (not confirmed by this conversation to be installed or used by the live app):
- `public.nc_post_likes`
- `public.nc_post_comments`
- `public.nc_post_bookmarks`
- `public.nc_post_stats`

Do not assume that the presence, profile, or interaction migrations have all been run. Inspect the real schema first.

List Nodigo Circles tables in `public`:
    SELECT table_schema, table_name
    FROM information_schema.tables
    WHERE table_schema = 'public'
      AND table_type = 'BASE TABLE'
      AND left(table_name, 3) = 'nc_'
    ORDER BY table_name;

List columns in existing Nodigo Circles tables:
    SELECT table_name, ordinal_position, column_name, data_type,
           is_nullable, column_default
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND left(table_name, 3) = 'nc_'
    ORDER BY table_name, ordinal_position;

11. POSTGRESQL LOCK / MIGRATION TROUBLESHOOTING
----------------------------------------------
A previous profile migration was left waiting for a relation lock. The diagnostic output showed:
- Waiting PID: `581368`
- Blocking PID: `587097`
- Blocking database user: `dbprod_root_user`
- Blocking client address: `10.198.67.228`
- Blocking state: `idle in transaction`
- Transaction age: approximately 1 hour 31 minutes
- Blocking wait event: `ClientRead`

A call to `SELECT pg_terminate_backend(587097);` returned `true`, indicating PostgreSQL terminated that backend. Afterwards PID 581368 showed `state = idle`, `wait_event_type = Client`, `wait_event = ClientRead`, and `blocking_pids = {}`. This means it was no longer waiting for that blocker; it does NOT prove the migration succeeded.

The subsequent schema check for:
    WHERE table_schema = 'public'
      AND table_name = 'users'
      AND column_name = 'introduction'
returned 0 rows. Therefore the introduction column was not found in that checked schema at that time, and the migration should not be considered complete. It is still necessary to verify the current database and add the column successfully.

General lock diagnosis query (run in a separate Query Tool connected to the same database):

    SELECT
        blocked.pid AS waiting_pid,
        blocked.state AS waiting_state,
        blocked.wait_event_type,
        blocked.wait_event,
        NOW() - blocked.query_start AS waiting_duration,
        LEFT(blocked.query, 250) AS waiting_query,
        blocker.pid AS blocking_pid,
        blocker.usename AS blocking_user,
        blocker.application_name AS blocking_application,
        blocker.state AS blocking_state,
        NOW() - blocker.xact_start AS blocking_transaction_age,
        LEFT(blocker.query, 1000) AS blocking_query
    FROM pg_stat_activity AS blocked
    CROSS JOIN LATERAL
        unnest(pg_blocking_pids(blocked.pid)) AS bp(blocker_pid)
    JOIN pg_stat_activity AS blocker
        ON blocker.pid = bp.blocker_pid
    WHERE blocked.datname = current_database()
      AND blocked.pid <> pg_backend_pid()
    ORDER BY blocked.query_start;

Inspect one known blocker:

    SELECT
        pid, usename, application_name, client_addr, client_port,
        backend_start, xact_start, state_change, state,
        wait_event_type, wait_event, query AS last_query,
        backend_xid, backend_xmin
    FROM pg_stat_activity
    WHERE pid = 587097;

Inspect held/waited locks:

    SELECT
        locktype, mode, granted,
        relation::regclass AS table_name,
        transactionid
    FROM pg_locks
    WHERE pid = 587097
    ORDER BY granted, locktype;

Check whether a waiting query still has blockers:

    SELECT pid, state, wait_event_type, wait_event,
           pg_blocking_pids(pid) AS blocking_pids,
           LEFT(query, 200) AS query
    FROM pg_stat_activity
    WHERE pid = 581368;

Safe procedure when a migration locks up:
1. Cancel the waiting migration in the Query Tool that is executing it. Do not start duplicate copies of the same migration.
2. Open a separate Query Tool and run the blocker diagnostic.
3. Inspect the blocker, its client/application, transaction age, and query. `idle in transaction` often means an open transaction has not been committed or rolled back.
4. If it is a known pgAdmin session that you control, switch to the appropriate tab and commit/rollback deliberately if safe.
5. Terminate a backend only after identifying it and deciding uncommitted work can be rolled back. `pg_terminate_backend(pid)` disconnects the session and rolls back its open transaction. A return value of `true` means the termination request succeeded, not that the waiting SQL finished successfully.
6. Once there is no blocker, retry only the failed/uncompleted statement or migration section. Check which earlier DDL statements may already have committed; do not assume a partially executed multi-statement file was atomic unless it was explicitly inside a transaction.
7. Verify each schema change in `information_schema` after running it.

For a lock-sensitive ALTER, a short session timeout can prevent indefinite waiting:

    SET lock_timeout = '3s';
    ALTER TABLE public.users
        ADD COLUMN IF NOT EXISTS introduction TEXT NOT NULL DEFAULT '';
    RESET lock_timeout;

Run the SET and ALTER in the same connection. If ALTER returns a lock timeout, it did not apply that statement. Reset the setting in that session before leaving it. A timeout controls how long the statement waits; it does not remove the lock. The `ADD COLUMN IF NOT EXISTS` form is safe to retry if the column already exists, but still requires the database to obtain the necessary lock.

First verify the connection/database:

    SELECT current_database() AS database_name,
           current_user AS database_user,
           current_schema() AS current_schema;

Then verify the introduction field:

    SELECT column_name, data_type, character_maximum_length,
           column_default, is_nullable
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'users'
      AND column_name = 'introduction';

Expected after success: one row, `column_name = introduction`, `data_type = text`, `column_default` representing an empty string, and `is_nullable = NO`.

If the verification query returns zero rows, either the column has not been created in that database/schema or the app/pgAdmin connection is pointed at a different database. Verify current_database() and the exact table/schema before retrying DDL.

12. POST SAVING TROUBLESHOOTING CHECKLIST
-----------------------------------------
If the frontend shows a “posted/saved” toast but the database contains no row:
1. Search `static/js/nodigo_circles.js` and other JS assets for hardcoded names such as “Rae Santos”, demo data arrays, or code that appends posts directly into the DOM.
2. Open browser Developer Tools → Network. Submit the form and inspect whether a POST request is sent, which URL it uses, its response status, and any response body.
3. Confirm the form uses `method="POST"`, the input has `name="content"`, the post type field has `name="post_type"`, and the form action reaches the actual `nodigocircles_home_feed` route.
4. Confirm the POST branch in the route runs an INSERT into `public.nc_posts`; a SELECT-only query is not saving the submission.
5. Check that `db.commit()` is called after successful INSERT and before the success flash/redirect.
6. Check the Flask terminal for the logged exception. Make sure an error path rolls back the transaction.
7. Query `public.nc_posts` to see if the row exists and whether `user_id` is the logged-in user's ID.
8. Verify Flask and pgAdmin are connected to the same database (`SELECT current_database();`).
9. After changing JavaScript, use Ctrl+F5 or change the script URL version to avoid browser cache issues.

Post test:
    INSERT INTO ... RETURNING id;
    -- Then query:
    SELECT id, user_id, content, post_type, created_at
    FROM public.nc_posts
    ORDER BY id DESC
    LIMIT 10;

13. EMPTY FEED / CLEAN TEST DATA
--------------------------------
To test the empty-feed state, deleting posts also deletes dependent data only if foreign keys are configured with `ON DELETE CASCADE`. It is destructive. Back up first, verify the database, and only run it when you really intend to clear all posts:

    BEGIN;
    DELETE FROM public.nc_posts;
    COMMIT;

This deletes all original posts. Share/like/comment/bookmark rows referencing these posts will cascade only if those foreign keys were defined with `ON DELETE CASCADE`. It does not automatically remove local image files, nor Moments, unless application logic explicitly does so.

After clearing, refresh the app with Ctrl+F5 and verify that the empty-feed text is displayed. The empty-state message is a template/UI behavior and does not create a post or change persistence.

14. SAFE MIGRATION WORKFLOW
---------------------------
Before any schema changes:
- Back up the database or at minimum export the affected tables.
- Confirm `current_database()` matches the DATABASE_URL used by Flask.
- Inspect existing columns/tables; do not run setup SQL blindly over an established application.
- Check whether the app already has friendship or project tables before creating `nc_friendships` and `nc_projects`.
- Keep migration statements small; prefer one operation at a time when debugging lock issues.
- Use `lock_timeout` while testing lock-sensitive `ALTER TABLE` operations.
- Inspect `pg_stat_activity` and `pg_blocking_pids()` rather than repeatedly launching copies of a stuck query.
- Verify every change with `information_schema` after execution.
- Keep a copy of the exact SQL you ran and the success/error output in project notes.

15. FUNCTIONAL TEST CHECKLIST
-----------------------------
Database and authentication:
[ ] Flask and pgAdmin use the same PostgreSQL database.
[ ] `public.users.id`, `username`, and `display_name` match the code assumptions.
[ ] `public.users.introduction` exists and can be updated.

Post creation:
[ ] Submitting a valid post adds one row to `public.nc_posts`.
[ ] The inserted `user_id` matches the logged-in user.
[ ] Post type is one of `update`, `project`, or `question`.
[ ] Empty/oversized invalid posts show an error, not a false success.
[ ] If DB insert fails, the UI does not claim it saved.

Feed and shares:
[ ] Feed shows original posts with the correct author.
[ ] Reposts show the sharing actor and original author correctly.
[ ] Share totals and `shared_by_me` state are accurate.
[ ] Empty feed shows a friendly message.
[ ] Empty category filters show a category-specific message.
[ ] No JavaScript demo user such as Rae Santos is injected into live posts.

Profile:
[ ] Avatar initials remain above the cover/banner.
[ ] Introduction is loaded from `public.users.introduction`.
[ ] Editing and saving introduction persists after a page refresh.
[ ] Friend count uses real accepted friendships, not pending requests.
[ ] Project count uses the table where project creation actually saves projects.
[ ] Post count uses `public.nc_posts` for the signed-in user.

Presence:
[ ] `public.nc_user_presence` exists.
[ ] Heartbeat endpoint returns success for an authenticated user.
[ ] Last-seen value changes on heartbeat.
[ ] Online state appears while heartbeats are received.
[ ] Offline state appears once the heartbeat is stale (nominally after 90 seconds).

PostgreSQL locks:
[ ] No duplicate migration is running.
[ ] The introduction-column verification returns exactly one row.
[ ] All new/altered tables and indexes have been checked in `information_schema`.

16. COMMON PITFALLS / DO NOT DO THESE
-------------------------------------
- Do not assume a success notification proves a database write occurred.
- Do not use a feed SELECT query as a substitute for the post INSERT.
- Do not mix original post creation with repost/share creation.
- Do not add a second `nodigocircles_home_feed()` or `nc_share_post()` route just to fix an issue; patch the existing route.
- Do not replace the whole app.py with a partial patch. Add/revise only the specified sections and preserve existing imports and unrelated routes.
- Do not create a duplicate friendship/project table without checking the existing app schema.
- Do not assume a generated downloadable file has already changed your local project.
- Do not keep rerunning a migration while it is blocked. Cancel the waiting query, identify the blocker, then retry after the lock issue is understood.
- Do not terminate an unidentified PostgreSQL backend. Termination disconnects that client and rolls back open work.
- Do not assume a backend returning `idle` proves a migration succeeded.
- Do not assume table creation/DDL scripts alter pre-existing tables just because they use `CREATE TABLE IF NOT EXISTS`.

17. LAST KNOWN STATE AT DOCUMENT CREATION
-----------------------------------------
Confirmed from the conversation:
- The post-saving bug was identified: the current POST branch shown earlier ran a feed SELECT rather than inserting the new post.
- `public.nc_post_shares` is the repost table and is distinct from `public.nc_posts`.
- An old duplicate-feed/Jinja markup issue was fixed in a generated template and the template parsed as Jinja in the working environment.
- The profile card had hardcoded demo stats and introduction; dynamic stats/introduction patch files were prepared.
- Presence table SQL, backend heartbeat/context processor code, and JavaScript were prepared.
- PostgreSQL migration session PID 581368 was blocked by PID 587097; terminating PID 587097 returned `true`.
- After termination, PID 581368 had no listed blocking PIDs and was idle, but that does not establish that the migration completed.
- The last check against `information_schema.columns` for `public.users.introduction` returned zero rows. Therefore introduction column creation remained unresolved and still needs to be applied/verified.

Before considering the feature complete, verify the current live app.py, actual template paths, actual friendship/project schema, `public.users.introduction`, and all functional tests above.
