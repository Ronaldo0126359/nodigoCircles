# Import required libraries and Flask components
import os
import psycopg2
import psycopg2.extras
import sys
import netifaces
import re
import uuid
from flask import jsonify
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash
from flask_socketio import SocketIO, join_room as nc_dm_join_room,  rooms as nc_dm_socket_rooms
from flask import Flask, request, render_template, redirect, url_for, session, g, flash

# Load environment variables from .env
load_dotenv()

#Functions DataType
NC_MOMENT_MAX_BYTES = 5 * 1024 * 1024
NC_MOMENT_ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
NC_MOMENT_THEMES = {"plum", "mint", "coral", "blue", "gold"}
NC_MOMENT_EMOJIS = {"✦", "🌱", "☕", "🎨", "💜", "🚀"}

# Get database credentials from .env
DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DATABASE_URL = os.getenv("DATABASE_URL")

# Database connection and queries

# Create or reuse the database connection for the current request
def get_db():
    if "db" not in g:
        g.db = psycopg2.connect(
            DATABASE_URL,
            cursor_factory=psycopg2.extras.RealDictCursor,
            sslmode="require",
        )
    return g.db


# Execute a query and return one record
def query_one(sql, params=()):
    db = get_db()
    cur = db.cursor()
    cur.execute(sql, params)
    row = cur.fetchone()
    cur.close()
    return row



# Locate files in development or a packaged executable
def resource_path(relative_path):
    try:
        base = sys._MEIPASS
    except AttributeError:
        base = os.path.dirname(os.path.abspath(__file__))

    return os.path.join(base, relative_path)


# Initialize Flask with the templates and static folders
app = Flask(
    __name__,
    template_folder=resource_path("templates"),
    static_folder=resource_path("static"),
)

# Enable real-time communication using SocketIO
socketio = SocketIO(
    app,
    cors_allowed_origins="*"
)

#secret key for login for unique login
app.secret_key = os.getenv("SECRET_KEY") or os.urandom(24)


# Handle user login and authentication
@app.route("/", methods=["GET", "POST"])
def login():

    if request.method == "POST":
        # Read and validate the submitted credentials
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            return render_template(
                "nc/login.html",
                error="Enter your username and password.",
            )

        # Find the user and verify the password hash
        user = query_one(
            "SELECT * FROM users WHERE username = %s",
            (username,),
        )

        if user and check_password_hash(user["password_hash"], password):
            # Store user details in the session
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["display_name"] = (user.get("display_name") or user["username"])
            # Save the account creation date in a readable format
            created_at = user["created_at"]
            session["created_at"] = (
                created_at.strftime("%Y-%m-%d %H:%M:%S") if created_at else ""
            )

            # Redirect to the main page after successful login
            #return redirect(url_for("nc_home"))
            return redirect(url_for("nodigocircles_home_feed"))

        # Show an error if the credentials are incorrect
        return render_template(
            "nc/login.html",
            error="Invalid username or password.",
        )

    # Display the login page
    return render_template("nc/login.html")
#End of Login Function

#Logout 
@app.route("/logout", methods=["GET", "POST"])
def logout():
    # Log the user ID before clearing the session.
    user_id = session.get("user_id")
    app.logger.info("Logout requested for user_id=%r", user_id)

    # Clear all session data.
    session.clear()

    # Redirect to the login page.
    response = redirect(url_for("login"))

    # Prevent the browser from reusing cached authenticated pages.
    response.headers["Cache-Control"] = (
        "no-store, no-cache, must-revalidate, max-age=0"
    )
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"

    app.logger.info("Logout completed for user_id=%r", user_id)
    return response
#End of Logout

#Register Social
@app.route("/register", methods=["GET", "POST"])
def register():
    template = "nc/register.html"

    if request.method == "GET":
        return render_template(template)
    display_name = request.form.get("display_name", "").strip()
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password")
    user_type = "user"
    # Read and normalize the username from the registration form.
    #username = request.form.get("username", "").strip().lower()
    
    # Temporary debugging: inspect the actual value received.
    app.logger.warning(
        "Registration username received: %r (length=%d)",
        username,
        len(username),
    )
    
    # Validate display name: 1–60 characters, no whitespace allowed.
    display_name = request.form.get("display_name", "")

    if not re.fullmatch(r"\S{1,60}", display_name):
        return render_template(
            template,
            error=(
                "Display Name must be 1–60 characters "
                "and cannot contain spaces or whitespace."
            ),
            display_name=display_name,
            username=request.form.get("username", ""),
        )   
    
    # Allow 3–30 characters: lowercase letters, numbers, underscores,
    # dots, and hyphens.
    username_pattern = r"[a-z0-9_.-]{3,30}"

    if re.fullmatch(username_pattern, username) is None:
        return render_template(
            template,
            error=(
                "Username must be 3–30 characters using letters, "
                "numbers, dots, underscores, or hyphens."
            ),
            username=username,
            display_name=display_name,
        )
    
    # Validate the password.
    if len(password) < 8:
        return render_template(
            template,
            error="Your password must contain at least 8 characters.",
            username=username,
        )

    if len(password) > 128:
        return render_template(
            template,
            error="Your password must be 128 characters or fewer.",
            username=username,
        )

    # Check confirmation if the form includes that field.
    if confirm_password is not None and password != confirm_password:
        return render_template(
            template,
            error="Your passwords do not match.",
            username=username,
        )

    db = get_db()
    cur = db.cursor()

    try:
        # Prevent usernames that differ only by letter case.
        cur.execute(
            "SELECT id FROM users WHERE LOWER(username) = %s",
            (username,),
        )

        if cur.fetchone():
            return render_template(
                template,
                error="That username is already taken. Try another one.",
                username=username,
            )

        password_hash = generate_password_hash(password)

        # Create the account and retrieve its new ID.
        cur.execute(
            """
            INSERT INTO users (display_name,username, password_hash, user_type)
            VALUES (%s ,%s, %s, %s)
            RETURNING id
            """,
            (display_name, username, password_hash, user_type),
        )

        new_user = cur.fetchone()
        user_id = new_user["id"]

        # Store a welcome notification for the new account.
        cur.execute(
            """
            INSERT INTO public.nc_notifications
                (
                    recipient_user_id,
                    actor_user_id,
                    notification_type,
                    title,
                    message,
                    target_url
                )
            VALUES (%s, NULL, %s, %s, %s, %s)
            """,
            (
                user_id,
                "welcome",
                "Welcome to Nodigo Circles!",
                f"Hey {username}! Your account is ready. "
                "Complete your profile and start connecting with the community.",
                url_for("nc_profile_details", username=username),
            ),
        )

        # Both inserts succeed or both are rolled back.
        db.commit()

        flash(
            "Welcome to Nodigo Circles! Your account has been created successfully.",
            "success",
        )

        return redirect(url_for("login"))

    except psycopg2.errors.UniqueViolation:
        db.rollback()

        return render_template(
            template,
            error="That username is already taken. Try another one.",
            username=username,
        )

    except Exception:
        db.rollback()
        app.logger.exception("Registration failed")

        return render_template(
            template,
            error="We couldn't create your account. Please try again.",
            username=username,
            display_name=display_name,
        )

    finally:
        cur.close()
#End of Register

#Patch for Online and Offline Feature version 0.1 (October 28, 2026)
@app.post("/nodigo-circles/presence/heartbeat")
def nc_presence_heartbeat():
    """Refresh the signed-in user's online heartbeat."""
    user_id = session.get("user_id")
    if user_id is None:
        return "", 401

    db = get_db()
    cur = db.cursor()
    try:
        cur.execute(
            """
            INSERT INTO public.nc_user_presence AS existing
                (user_id, last_seen)
            VALUES (%s, clock_timestamp())
            ON CONFLICT (user_id)
            DO UPDATE SET
                last_seen = GREATEST(
                    existing.last_seen,
                    EXCLUDED.last_seen
                )
            """,
            (user_id,),
        )
        db.commit()
        return "", 204
    except Exception:
        db.rollback()
        app.logger.exception("Failed to refresh Nodigo Circles presence")
        return "", 500
    finally:
        cur.close()


@app.context_processor
def inject_nc_presence_status():
    """Expose a fresh online/offline state to all Nodigo Circles templates."""
    user_id = session.get("user_id")
    is_online = False

    if user_id is not None:
        db = get_db()
        cur = db.cursor()
        try:
            cur.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM public.nc_user_presence
                    WHERE user_id = %s
                    AND last_seen >= CURRENT_TIMESTAMP - INTERVAL '90 seconds'
                ) AS is_online
                """,
                (user_id,),
            )
            row = cur.fetchone()
            is_online = bool(row["is_online"]) if row else False
        except Exception:
            db.rollback()
            app.logger.exception("Failed to read Nodigo Circles presence")
            is_online = False
        finally:
            cur.close()

    return {"nc_is_online": is_online}
#End of Patch for Online and Offline Feature version 0.1 (October 28, 2026)

#Counting dynamically feature of friend//projects/posts  version 0.1 (October 28, 2026)
@app.context_processor
def inject_nc_profile_card_data():
    """Load persisted introduction and dynamic friend/project/post counts."""
    user_id = session.get("user_id")
    defaults = {
        "nc_introduction": "",
        "nc_friend_count": 0,
        "nc_project_count": 0,
        "nc_post_count": 0,
    }
    if user_id is None:
        return defaults

    db = get_db()
    cur = db.cursor()
    try:
        cur.execute(
            """
            SELECT
                COALESCE(u.introduction, '') AS nc_introduction,
                (
                    SELECT COUNT(*)::integer
                    FROM public.nc_posts p
                    WHERE p.user_id = u.id
                ) AS nc_post_count,
                (
                    SELECT COUNT(*)::integer
                    FROM public.nc_projects p
                    WHERE p.user_id = u.id
                ) AS nc_project_count,
                (
                    SELECT COUNT(*)::integer
                    FROM (
                        SELECT f.recipient_id AS friend_id
                        FROM public.nc_friendships f
                        WHERE f.requester_id = u.id
                        AND f.status = 'accepted'
                        UNION
                        SELECT f.requester_id AS friend_id
                        FROM public.nc_friendships f
                        WHERE f.recipient_id = u.id
                        AND f.status = 'accepted'
                    ) accepted_friends
                ) AS nc_friend_count
            FROM public.users u
            WHERE u.id = %s
            """,
            (user_id,),
        )
        row = cur.fetchone()
        if row:
            return {
                "nc_introduction": row.get("nc_introduction") or "",
                "nc_friend_count": row.get("nc_friend_count") or 0,
                "nc_project_count": row.get("nc_project_count") or 0,
                "nc_post_count": row.get("nc_post_count") or 0,
            }
        return defaults
    except Exception:
        # Do not crash unrelated pages if a profile-card migration has not been run.
        db.rollback()
        app.logger.exception("Failed to load Nodigo Circles profile-card data")
        return defaults
    finally:
        cur.close()


@app.post("/nodigo-circles/profile/introduction")
def nc_update_introduction():
    """Save the logged-in user's profile introduction to public.users."""
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    introduction = request.form.get("introduction", "").strip()
    if len(introduction) > 240:
        flash("Your introduction must be 240 characters or fewer.", "error")
        return redirect(url_for("nodigocircles_home_feed"))

    db = get_db()
    cur = db.cursor()
    try:
        cur.execute(
            """
            UPDATE public.users
            SET introduction = %s
            WHERE id = %s
            RETURNING id
            """,
            (introduction, user_id),
        )
        updated_user = cur.fetchone()
        if updated_user is None:
            db.rollback()
            session.clear()
            return redirect(url_for("login"))

        db.commit()
        flash("Your introduction has been saved.", "success")
    except Exception:
        db.rollback()
        app.logger.exception("Failed to save Nodigo Circles introduction")
        flash("Could not save your introduction. Check the Flask terminal.", "error")
    finally:
        cur.close()

    return redirect(url_for("nodigocircles_home_feed"))


# IMPORTANT INTEGRATION NOTES:
# - nc_post_count counts rows in public.nc_posts authored by the signed-in user.
# - nc_project_count counts rows in public.nc_projects authored by the user. Make sure
#   your project creation route inserts into this table, or adjust this query to your
#   existing projects table to avoid a separate/duplicate source of project data.
# - nc_friend_count counts accepted friendships from public.nc_friendships. Pending
#   requests are intentionally not counted. If you already have friend-request logic,
#   adapt that query to its existing table/status values instead of duplicating it.
#End of Counting dynamically feature of friend//projects/posts  version 0.1 (October 28, 2026)

#profile Details Version 0.1 (October 28, 2026)
@app.route("/nodigo-circles/profile", defaults={"username": None}, methods=["GET"])
@app.route("/nodigo-circles/profile/<string:username>", methods=["GET"])
def nc_profile_details(username):
    """Show a member profile and their authored community posts."""
    viewer_id = session.get("user_id")
    if viewer_id is None:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()
    try:
        # Resolve the current user's username when the base nav points to /profile.
        if not username:
            cur.execute(
                "SELECT username FROM public.users WHERE id = %s",
                (viewer_id,),
            )
            viewer = cur.fetchone()
            if viewer is None:
                session.clear()
                return redirect(url_for("login"))
            username = viewer["username"]

        # Load profile identity first. Parameterized SQL keeps usernames safe.
        cur.execute(
            """
            SELECT id, username, display_name
            FROM public.users
            WHERE username = %s
            """,
            (username,),
        )
        profile_user = cur.fetchone()
        if profile_user is None:
            return render_template(
                "nc/profile_details.html",
                profile_user={
                    "display_name": "Member not found",
                    "username": username,
                    "introduction": "",
                },
                profile_initials="?",
                profile_is_online=False,
                is_own_profile=False,
                profile_friend_count=0,
                profile_project_count=0,
                profile_post_count=0,
                profile_projects=[],
                profile_posts=[],
                active_page="profile",
            ), 404

        profile_id = profile_user["id"]
        profile_name = (
            profile_user.get("display_name") or profile_user["username"]
        ).strip()
        profile_user["display_name"] = profile_name
        is_own_profile = profile_id == viewer_id

        # Profile introduction was added separately; don't break this page if that
        # migration has not yet completed in the current database.
        cur.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.columns
                WHERE table_schema = 'public'
                AND table_name = 'users'
                AND column_name = 'introduction'
            ) AS has_introduction
            """
        )
        has_introduction = bool(cur.fetchone()["has_introduction"])
        profile_user["introduction"] = ""
        if has_introduction:
            cur.execute(
                "SELECT COALESCE(introduction, '') AS introduction "
                "FROM public.users WHERE id = %s",
                (profile_id,),
            )
            intro_row = cur.fetchone()
            if intro_row:
                profile_user["introduction"] = intro_row["introduction"] or ""

        # Original posts authored by this user (not repost activities).
        cur.execute(
            "SELECT COUNT(*)::integer AS total FROM public.nc_posts WHERE user_id = %s",
            (profile_id,),
        )
        profile_post_count = int(cur.fetchone()["total"] or 0)

        cur.execute(
            """
            SELECT id, content, post_type, created_at
            FROM public.nc_posts
            WHERE user_id = %s
            ORDER BY created_at DESC, id DESC
            LIMIT 50
            """,
            (profile_id,),
        )
        profile_posts = cur.fetchall()

        # Optional profile statistics: only query these if the proposed tables exist.
        cur.execute(
            """
            SELECT
                to_regclass('public.nc_friendships') IS NOT NULL AS has_friendships,
                to_regclass('public.nc_projects') IS NOT NULL AS has_projects,
                to_regclass('public.nc_user_presence') IS NOT NULL AS has_presence
            """
        )
        table_flags = cur.fetchone()

        profile_friend_count = 0
        if table_flags["has_friendships"]:
            cur.execute(
                """
                SELECT COUNT(*)::integer AS total
                FROM (
                    SELECT f.recipient_id AS friend_id
                    FROM public.nc_friendships AS f
                    WHERE f.requester_id = %s AND f.status = 'accepted'
                    UNION
                    SELECT f.requester_id AS friend_id
                    FROM public.nc_friendships AS f
                    WHERE f.recipient_id = %s AND f.status = 'accepted'
                ) AS accepted_friends
                """,
                (profile_id, profile_id),
            )
            profile_friend_count = int(cur.fetchone()["total"] or 0)

        profile_project_count = 0
        profile_projects = []
        if table_flags["has_projects"]:
            # This matches the schema in nc_profile_stats_intro_migration.sql.
            cur.execute(
                "SELECT COUNT(*)::integer AS total FROM public.nc_projects WHERE user_id = %s",
                (profile_id,),
            )
            profile_project_count = int(cur.fetchone()["total"] or 0)
            cur.execute(
                """
                SELECT id, title, COALESCE(description, '') AS description, created_at
                FROM public.nc_projects
                WHERE user_id = %s
                ORDER BY created_at DESC, id DESC
                LIMIT 6
                """,
                (profile_id,),
            )
            profile_projects = cur.fetchall()

        profile_is_online = False
        if table_flags["has_presence"]:
            cur.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM public.nc_user_presence
                    WHERE user_id = %s
                    AND last_seen >= CURRENT_TIMESTAMP - INTERVAL '90 seconds'
                ) AS is_online
                """,
                (profile_id,),
            )
            profile_is_online = bool(cur.fetchone()["is_online"])

        name_parts = profile_name.split()
        profile_initials = (
            "".join(part[0] for part in name_parts[:2]).upper()
            or profile_user["username"][:2].upper()
        )

        return render_template(
            "nc/profile_details.html",
            profile_user=profile_user,
            profile_initials=profile_initials,
            profile_is_online=profile_is_online,
            is_own_profile=is_own_profile,
            profile_friend_count=profile_friend_count,
            profile_project_count=profile_project_count,
            profile_post_count=profile_post_count,
            profile_projects=profile_projects,
            profile_posts=profile_posts,
            active_page="profile",
        )

    except Exception:
        db.rollback()
        app.logger.exception("Failed to load Nodigo Circles profile for %s", username)
        raise
    finally:
        cur.close()
#End of profile Details Version 0.1 (October 28, 2026)

#Feature Search Version 0.1 (Oct 28, 2026)

@app.get("/nodigo-circles/search")
def nc_search():
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    query = (request.args.get("q") or "").strip()[:100]
    users = []
    posts = []
    projects = []
    project_search_available = False

    if not query:
        return render_template(
            "nc/search.html",
            q="",
            users=users,
            posts=posts,
            projects=projects,
            project_search_available=False,
            active_page="discover",
        )

    pattern = f"%{query}%"
    db = get_db()
    cur = db.cursor()
    try:
        # People: search username and display name.
        cur.execute(
            """
            SELECT
                u.id,
                u.username,
                COALESCE(NULLIF(BTRIM(u.display_name), ''), u.username) AS display_name,
                (SELECT COUNT(*)::integer FROM public.nc_posts p WHERE p.user_id = u.id) AS post_count
            FROM public.users u
            WHERE u.username ILIKE %s
            OR COALESCE(u.display_name, '') ILIKE %s
            ORDER BY
                CASE WHEN u.username ILIKE %s THEN 0 ELSE 1 END,
                COALESCE(NULLIF(BTRIM(u.display_name), ''), u.username) ASC
            LIMIT 20
            """,
            (pattern, pattern, query),
        )
        users = cur.fetchall()

        # Posts: search content and show their author.
        cur.execute(
            """
            SELECT
                p.id,
                p.user_id,
                p.content,
                p.post_type,
                p.created_at,
                u.username,
                COALESCE(NULLIF(BTRIM(u.display_name), ''), u.username) AS display_name
            FROM public.nc_posts p
            JOIN public.users u ON u.id = p.user_id
            WHERE p.content ILIKE %s
            ORDER BY p.created_at DESC, p.id DESC
            LIMIT 30
            """,
            (pattern,),
        )
        posts = cur.fetchall()

        # Optional projects. Inspect columns first so a different projects schema
        # won't break search or the rest of the page.
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'nc_projects'
            """
        )
        project_columns = {row["column_name"] for row in cur.fetchall()}
        title_col = next(
            (name for name in ("title", "name", "project_name") if name in project_columns),
            None,
        )
        description_col = next(
            (name for name in ("description", "summary", "content") if name in project_columns),
            None,
        )

        if "id" in project_columns and "user_id" in project_columns and title_col:
            project_search_available = True
            title_sql = f'p."{title_col}"::text'
            description_sql = f'p."{description_col}"::text' if description_col else "''::text"
            created_sql = "p.created_at" if "created_at" in project_columns else "NULL::timestamptz"

            cur.execute(
                f"""
                SELECT
                    p.id,
                    p.user_id,
                    COALESCE(NULLIF(BTRIM({title_sql}), ''), 'Untitled project') AS title,
                    COALESCE({description_sql}, '') AS description,
                    {created_sql} AS created_at,
                    u.username,
                    COALESCE(NULLIF(BTRIM(u.display_name), ''), u.username) AS display_name
                FROM public.nc_projects p
                JOIN public.users u ON u.id = p.user_id
                WHERE {title_sql} ILIKE %s
                OR {description_sql} ILIKE %s
                ORDER BY {created_sql} DESC NULLS LAST, p.id DESC
                LIMIT 20
                """,
                (pattern, pattern),
            )
            projects = cur.fetchall()

        return render_template(
            "nc/search.html",
            q=query,
            users=users,
            posts=posts,
            projects=projects,
            project_search_available=project_search_available,
            active_page="discover",
        )
    except Exception:
        db.rollback()
        app.logger.exception("Nodigo Circles search failed for query %r", query)
        raise
    finally:
        cur.close()
#End of Feature Search Version 0.1 (Oct 28, 2026)

#Social Media Home page functions
#file Validation
def _nc_validate_image_bytes(extension, data):
    """Check basic file signatures; SVG is intentionally not accepted."""
    if extension in {".jpg", ".jpeg"}:
        return data.startswith(b"\xff\xd8\xff")
    if extension == ".png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if extension == ".gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    if extension == ".webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False
#Removing Moment file
def _nc_remove_moment_file(relative_path):
    """Delete a stored story image only if it stays inside the story upload folder."""
    if not relative_path or not app.static_folder:
        return
    upload_root = os.path.realpath(os.path.join(app.static_folder, "uploads", "nc_moments"))
    target = os.path.realpath(os.path.join(app.static_folder, relative_path))
    try:
        if os.path.commonpath([upload_root, target]) == upload_root and os.path.isfile(target):
            os.remove(target)
    except (OSError, ValueError):
        app.logger.warning("Unable to remove expired Nodigo moment image: %s", relative_path)

#Nodigo Homefeed
@app.route("/nc/home", methods=["GET", "POST"])
def nodigocircles_home_feed():
    user_id = session.get("user_id")

    if user_id is None:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()

    try:
        # Get the logged-in user's information.
        cur.execute(
            """
            SELECT id, username, display_name
            FROM public.users
            WHERE id = %s
            """,
            (user_id,),
        )
        current_user = cur.fetchone()

        if current_user is None:
            session.clear()
            return redirect(url_for("login"))

        display_name = (
            current_user.get("display_name") or current_user["username"]
        ).strip()

        username = current_user["username"]
        name_parts = display_name.split()

        avatar_initials = (
            "".join(part[0] for part in name_parts[:2]).upper()
            or username[:2].upper()
        )

        # CREATE AND SAVE A NEW POST v1.0(Oct 24, 2026)
        if request.method == "POST":
            content = request.form.get("content", "").strip()
            post_type = request.form.get("post_type", "update").strip().lower()

            allowed_types = {"update", "project", "question"}

            if not content:
                flash("Write something before posting.", "error")
                return redirect(url_for("nodigocircles_home_feed"))

            if len(content) > 1600:
                flash(
                    "Your post must be 1,600 characters or fewer.",
                    "error",
                )
                return redirect(url_for("nodigocircles_home_feed"))

            if post_type not in allowed_types:
                flash(
                    "Please choose Update, Project, or Question.",
                    "error",
                )
                return redirect(url_for("nodigocircles_home_feed"))

            # IMPORTANT: Actually insert the new post into PostgreSQL.
            #Update Date Oct 29, 2026

            # 1. Save the post first.
            cur.execute(
                """
                INSERT INTO public.nc_posts
                    (user_id, content, post_type)
                VALUES (%s, %s, %s)
                RETURNING id
                """,
                (user_id, content, post_type),
            )

            saved_post = cur.fetchone()

            if saved_post is None:
                raise RuntimeError(
                    "Post creation failed: PostgreSQL returned no post ID."
                )

            # 2. Commit the post before attempting notifications.
            db.commit()

            app.logger.info(
                "Nodigo post saved: post_id=%s, user_id=%s, type=%s",
                saved_post["id"],
                user_id,
                post_type,
            )

            # 3. Notifications are separate from the post transaction.
            notification_error = False
            notifications_created = 0

            try:
                cur.execute(
                    """
                    SELECT to_regclass('public.nc_friendships') IS NOT NULL
                        AS has_friendships
                    """
                )
                friendship_table_exists = bool(
                    cur.fetchone()["has_friendships"]
                )

                if friendship_table_exists:
                    cur.execute(
                        """
                        SELECT friend_id
                        FROM (
                            SELECT recipient_id AS friend_id
                            FROM public.nc_friendships
                            WHERE requester_id = %s
                            AND status = 'accepted'

                            UNION

                            SELECT requester_id AS friend_id
                            FROM public.nc_friendships
                            WHERE recipient_id = %s
                            AND status = 'accepted'
                        ) AS accepted_friends
                        WHERE friend_id <> %s
                        """,
                        (user_id, user_id, user_id),
                    )

                    friends = cur.fetchall()

                    for friend in friends:
                        notification_id = create_nc_notification(
                            cur,
                            recipient_user_id=friend["friend_id"],
                            actor_user_id=user_id,
                            notification_type="new_post",
                            title=f"{display_name} published a new post",
                            message=(
                                f"{display_name} published a new "
                                f"{post_type}."
                            ),
                            target_url=url_for(
                                "nc_post_detail",
                                post_id=saved_post["id"],
                            ),
                        )

                        if notification_id is not None:
                            notifications_created += 1

                # Commit notifications separately.
                db.commit()

            except Exception:
                # The post is already committed, so it remains saved.
                db.rollback()
                notification_error = True

                app.logger.exception(
                    "Post %s saved, but notification creation failed",
                    saved_post["id"],
                )

            app.logger.info(
                "Post processing complete: post_id=%s, notifications=%s",
                saved_post["id"],
                notifications_created,
            )

            flash(
                f"Your {post_type} has been posted to Nodigo Circles!",
                "success",
            )

            if notification_error:
                flash(
                    "Your post was saved, but notifications could not "
                    "be created. Check the VS Code terminal.",
                    "warning",
                )

            return redirect(url_for("nodigocircles_home_feed"))

        # REMOVE EXPIRED MOMENTS v1.0(Oct 31, 2026)
        cur.execute(
            """
            DELETE FROM public.nc_moments
            WHERE expires_at <= statement_timestamp()
            RETURNING image_path
            """
        )

        expired_rows = cur.fetchall()
        db.commit()

        for old_row in expired_rows:
            _nc_remove_moment_file(old_row.get("image_path"))

         
        # LOAD THE FEED: ORIGINAL POSTS AND SHARES v1.0(Oct 24, 2026)
        
        cur.execute(
            """
            WITH feed_items AS (
                -- Original posts appear under their authors.
                SELECT
                    'post'::text AS feed_kind,
                    p.id AS feed_item_id,
                    p.id AS post_id,
                    p.user_id AS actor_user_id,
                    p.user_id AS original_user_id,
                    p.content,
                    p.post_type,
                    p.created_at AS feed_created_at
                FROM public.nc_posts AS p

                UNION ALL

                -- Shares appear as separate feed activities.
                SELECT
                    'share'::text AS feed_kind,
                    s.id AS feed_item_id,
                    p.id AS post_id,
                    s.user_id AS actor_user_id,
                    p.user_id AS original_user_id,
                    p.content,
                    p.post_type,
                    s.created_at AS feed_created_at
                FROM public.nc_post_shares AS s
                JOIN public.nc_posts AS p
                    ON p.id = s.post_id
            )
            SELECT
                f.feed_kind,
                f.feed_item_id,
                f.post_id,
                f.actor_user_id,
                f.original_user_id,
                f.content,
                f.post_type,
                f.feed_created_at AS created_at,

                COALESCE(
                    NULLIF(BTRIM(actor.display_name), ''),
                    actor.username
                ) AS display_name,

                actor.username,

                COALESCE(
                    NULLIF(BTRIM(original_author.display_name), ''),
                    original_author.username
                ) AS original_display_name,

                original_author.username AS original_username,

                (
                    SELECT COUNT(*)::integer
                    FROM public.nc_post_shares AS total_shares
                    WHERE total_shares.post_id = f.post_id
                ) AS share_count,

                EXISTS (
                    SELECT 1
                    FROM public.nc_post_shares AS mine
                    WHERE mine.post_id = f.post_id
                    AND mine.user_id = %s
                ) AS shared_by_me

            FROM feed_items AS f

            JOIN public.users AS actor
                ON actor.id = f.actor_user_id

            JOIN public.users AS original_author
                ON original_author.id = f.original_user_id

            ORDER BY
                f.feed_created_at DESC,
                f.feed_item_id DESC

            LIMIT 100
            """,
            (user_id,),
        )

        posts = cur.fetchall()

         
        # LOAD UNEXPIRED MOMENTS v1.0(Oct 24, 2026)
         
        cur.execute(
            """
            SELECT
                m.id,
                m.user_id,
                m.content,
                m.emoji,
                m.image_path,
                m.background_theme,
                m.created_at,
                m.expires_at,

                COALESCE(
                    NULLIF(BTRIM(u.display_name), ''),
                    u.username
                ) AS display_name,

                u.username

            FROM public.nc_moments AS m

            JOIN public.users AS u
                ON u.id = m.user_id

            WHERE m.expires_at > CURRENT_TIMESTAMP

            ORDER BY m.created_at DESC, m.id DESC

            LIMIT 50
            """
        )

        moments = cur.fetchall()
        #Additonal feature Notification (Oct 29,2026)
        cur.execute(
                """
                SELECT
                    n.id,
                    n.notification_type,
                    n.title,
                    n.message,
                    n.target_url,
                    n.is_read,
                    n.created_at,
                    COALESCE(
                        NULLIF(BTRIM(actor.display_name), ''),
                        actor.username
                    ) AS actor_display_name,
                    actor.username AS actor_username
                FROM public.nc_notifications AS n
                LEFT JOIN public.users AS actor
                    ON actor.id = n.actor_user_id
                WHERE n.recipient_user_id = %s
                ORDER BY n.created_at DESC, n.id DESC
                LIMIT 5
                """,
                (user_id,),
            )
        recent_notifications = cur.fetchall()
        
        cur.execute(
            """
            SELECT COUNT(*)::integer AS unread_count
            FROM public.nc_notifications
            WHERE recipient_user_id = %s AND is_read = FALSE
            """,
            (user_id,),
        )
        notification_unread_count = cur.fetchone()["unread_count"]
        #End of Additonal feature Notification (Oct 29,2026)
        
        # Render the Homepage  v1.0(Oct 24, 2026)
        return render_template(
            "nc/home.html",
            display_name=display_name,
            username=username,
            avatar_initials=avatar_initials,
            posts=posts,
            moments=moments,
            current_user_id=user_id,
            #Additional feature calling (Oct 29, 2026)
            recent_notifications=recent_notifications,
            notification_unread_count=notification_unread_count,
        )

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to load or update the Nodigo Circles home feed"
        )
        raise

    finally:
        cur.close()

#Nodigo Moment Function
@app.post("/nodigo-circles/moments")
def nc_create_moment():
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    content = (request.form.get("content") or "").strip()
    emoji = request.form.get("emoji", "✦")
    background_theme = request.form.get("background_theme", "plum")
    upload = request.files.get("image")

    if emoji not in NC_MOMENT_EMOJIS:
        emoji = "✦"
    if background_theme not in NC_MOMENT_THEMES:
        background_theme = "plum"
    if len(content) > 500:
        flash("A moment must be 500 characters or fewer.", "error")
        return redirect(url_for("nodigocircles_home_feed"))

    has_upload = bool(upload and upload.filename)
    if not content and not has_upload:
        flash("Write a moment or choose a photo first.", "error")
        return redirect(url_for("nodigocircles_home_feed"))

    image_path = None
    absolute_image_path = None
    if has_upload:
        original_name = upload.filename or ""
        extension = os.path.splitext(original_name)[1].lower()
        if extension not in NC_MOMENT_ALLOWED_EXTENSIONS:
            flash("Use a PNG, JPG, GIF, or WEBP image.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

        image_bytes = upload.stream.read(NC_MOMENT_MAX_BYTES + 1)
        if len(image_bytes) > NC_MOMENT_MAX_BYTES:
            flash("Moment photos must be 5 MB or smaller.", "error")
            return redirect(url_for("nodigocircles_home_feed"))
        if not _nc_validate_image_bytes(extension, image_bytes):
            flash("The uploaded file does not look like a valid supported image.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

        upload_dir = os.path.join(app.static_folder, "uploads", "nc_moments")
        os.makedirs(upload_dir, exist_ok=True)
        safe_name = f"{uuid.uuid4().hex}{extension}"
        absolute_image_path = os.path.join(upload_dir, safe_name)
        relative_path = os.path.relpath(absolute_image_path, app.static_folder)
        image_path = relative_path.replace(os.sep, "/")
        with open(absolute_image_path, "wb") as image_file:
            image_file.write(image_bytes)

    db = get_db()
    cur = db.cursor()
    try:
        cur.execute(
            """
            INSERT INTO public.nc_moments
                (
                    user_id,
                    content,
                    emoji,
                    image_path,
                    background_theme,
                    created_at,
                    expires_at
                )
            VALUES (
                %s, %s, %s, %s, %s,
                statement_timestamp(),
                statement_timestamp() + INTERVAL '24 hours'
            )
            RETURNING id
            """,
            (user_id, content or None, emoji, image_path, background_theme),
        )
        db.commit()
        flash("Your moment is live for the next 24 hours!", "success")
    except Exception:
        db.rollback()
        if image_path:
            _nc_remove_moment_file(image_path)
        app.logger.exception("Failed to create Nodigo Circles moment")
        flash("We couldn't share your moment. Please try again.", "error")
    finally:
        cur.close()

    return redirect(url_for("nodigocircles_home_feed"))


# Pass It On / Share Post
@app.post("/nodigo-circles/posts/<int:post_id>/share")
def nc_share_post(post_id):
    user_id = session.get("user_id")

    if user_id is None:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()

    try:
        # 1. Verify the original post exists before inserting anything.
        cur.execute(
            """
            SELECT id, user_id
            FROM public.nc_posts
            WHERE id = %s
            """,
            (post_id,),
        )
        original_post = cur.fetchone()

        if original_post is None:
            flash("That post is no longer available.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

        # 2. Do not allow users to pass on their own posts.
        if original_post["user_id"] == user_id:
            flash("That's your own post—you don't need to pass it on.", "info")
            return redirect(url_for("nodigocircles_home_feed"))

        # 3. Save the share. A duplicate share will return no row.
        cur.execute(
            """
            INSERT INTO public.nc_post_shares (user_id, post_id)
            VALUES (%s, %s)
            ON CONFLICT (user_id, post_id) DO NOTHING
            RETURNING id
            """,
            (user_id, post_id),
        )
        share = cur.fetchone()

        if share is None:
            # Nothing new was inserted. End this transaction cleanly.
            db.commit()
            flash("You've already shared this post.", "info")
            return redirect(url_for("nodigocircles_home_feed"))

        # 4. Get the name of the person who shared the post.
        cur.execute(
            """
            SELECT COALESCE(
                NULLIF(BTRIM(display_name), ''),
                username
            ) AS display_name
            FROM public.users
            WHERE id = %s
            """,
            (user_id,),
        )
        sharing_actor = cur.fetchone()

        actor_name = (
            sharing_actor["display_name"]
            if sharing_actor and sharing_actor["display_name"]
            else "Someone"
        )

        # 5. Notify the original author.
        create_nc_notification(
            cur,
            recipient_user_id=original_post["user_id"],
            actor_user_id=user_id,
            notification_type="post_shared",
            title="Your post was shared",
            message=f"{actor_name} shared one of your posts.",
            target_url=url_for("nc_post_detail", post_id=post_id),
        )

        # 6. Commit the share AND notification before reporting success.
        db.commit()

        app.logger.info(
            "Nodigo post shared: post_id=%s, sharer_id=%s, share_id=%s",
            post_id,
            user_id,
            share["id"],
        )

        flash("Post shared successfully!", "success")
        return redirect(url_for("nodigocircles_home_feed"))

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to share Nodigo post %s for user %s",
            post_id,
            user_id,
        )
        flash(
            "We couldn't pass this post on. Please check the Flask terminal.",
            "error",
        )
        return redirect(url_for("nodigocircles_home_feed"))

    finally:
        cur.close()

#Additional Feature Oct 29, 2026
# Open the actual post from a notification.
@app.get("/nodigo-circles/posts/<int:post_id>")
def nc_post_detail(post_id):
    user_id = session.get("user_id")

    if user_id is None:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()

    try:
        cur.execute(
            """
            SELECT
                p.id,
                p.user_id,
                p.content,
                p.post_type,
                p.created_at,
                COALESCE(
                    NULLIF(BTRIM(u.display_name), ''),
                    u.username
                ) AS display_name,
                u.username,
                (
                    SELECT COUNT(*)::integer
                    FROM public.nc_post_shares s
                    WHERE s.post_id = p.id
                ) AS share_count,
                EXISTS (
                    SELECT 1
                    FROM public.nc_post_shares mine
                    WHERE mine.post_id = p.id
                    AND mine.user_id = %s
                ) AS shared_by_me
            FROM public.nc_posts p
            JOIN public.users u ON u.id = p.user_id
            WHERE p.id = %s
            """,
            (user_id, post_id),
        )

        post = cur.fetchone()

        if post is None:
            flash("That post could not be found.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

        return render_template(
            "nc/post_detail.html",
            post=post,
            current_user_id=user_id,
            active_page="home",
        )

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to open Nodigo post %s", post_id
        )
        raise

    finally:
        cur.close()

#Feature Notification Clank Clank (Oct 29, 2026)
def create_nc_notification(
    cur,
    recipient_user_id,
    notification_type,
    title,
    message,
    actor_user_id=None,
    target_url=None,
):
    """Insert a notification in the caller's transaction; caller commits."""
    if recipient_user_id is None:
        return None
    if actor_user_id is not None and recipient_user_id == actor_user_id:
        return None  # Do not notify a user about their own action.

    cur.execute(
        """
        INSERT INTO public.nc_notifications
            (recipient_user_id, actor_user_id, notification_type,
            title, message, target_url)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            recipient_user_id,
            actor_user_id,
            notification_type[:40],
            title[:140],
            message[:500],
            target_url,
        ),
    )
    row = cur.fetchone()
    return row["id"] if row else None


def _nc_notification_target(path):
    """Allow only same-site relative paths, never an external redirect."""
    if (
        isinstance(path, str)
        and path.startswith("/")
        and not path.startswith("//")
        and not path.startswith("/\\")
        and "\\" not in path
        and "\r" not in path
        and "\n" not in path
    ):
        return path
    return url_for("nc_notifications_page")


def _nc_fetch_notifications(cur, user_id, limit=100):
    cur.execute(
        """
        SELECT
            n.id,
            n.notification_type,
            n.title,
            n.message,
            n.target_url,
            n.is_read,
            n.created_at,
            COALESCE(NULLIF(BTRIM(actor.display_name), ''), actor.username)
                AS actor_display_name,
            actor.username AS actor_username
        FROM public.nc_notifications AS n
        LEFT JOIN public.users AS actor ON actor.id = n.actor_user_id
        WHERE n.recipient_user_id = %s
        ORDER BY n.created_at DESC, n.id DESC
        LIMIT %s
        """,
        (user_id, limit),
    )
    notifications = cur.fetchall()

    cur.execute(
        """
        SELECT COUNT(*)::integer AS unread_count
        FROM public.nc_notifications
        WHERE recipient_user_id = %s AND is_read = FALSE
        """,
        (user_id,),
    )
    unread_row = cur.fetchone()
    return notifications, (unread_row["unread_count"] if unread_row else 0)


@app.get("/nodigo-circles/notifications")
def nc_notifications_page():
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()
    try:
        notifications, unread_count = _nc_fetch_notifications(cur, user_id, 100)
        return render_template(
            "nc/notifications.html",
            notifications=notifications,
            notification_unread_count=unread_count,
            recent_notifications=notifications[:5],
            active_page="notifications",
        )
    except Exception:
        db.rollback()
        app.logger.exception("Failed to load Nodigo Circles notifications")
        raise
    finally:
        cur.close()



@app.get("/nodigo-circles/notifications/<int:notification_id>/open")
def nc_notification_open(notification_id):
    user_id = session.get("user_id")

    if user_id is None:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()

    try:
        cur.execute(
            """
            UPDATE public.nc_notifications
            SET is_read = TRUE
            WHERE id = %s
            AND recipient_user_id = %s
            RETURNING target_url, notification_type
            """,
            (notification_id, user_id),
        )

        row = cur.fetchone()

        if row is None:
            db.rollback()
            flash("That notification was not found.", "info")
            return redirect(url_for("nc_notifications_page"))

        target_url = row.get("target_url")
        notification_type = row["notification_type"]

        # Give legacy notifications without a target a sensible destination.
        if not target_url:
            if notification_type == "welcome":
                target_url = url_for("nc_profile_details")
            else:
                target_url = url_for("nc_notifications_page")

        db.commit()

        return redirect(_nc_notification_target(target_url))

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to open notification %s", notification_id
        )
        raise

    finally:
        cur.close()


@app.post("/nodigo-circles/notifications/<int:notification_id>/read")
def nc_notification_mark_read(notification_id):
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()
    try:
        cur.execute(
            """
            UPDATE public.nc_notifications
            SET is_read = TRUE
            WHERE id = %s AND recipient_user_id = %s
            """,
            (notification_id, user_id),
        )
        db.commit()
        return redirect(url_for("nc_notifications_page"))
    except Exception:
        db.rollback()
        app.logger.exception("Failed to mark notification %s as read", notification_id)
        raise
    finally:
        cur.close()


@app.post("/nodigo-circles/notifications/read-all")
def nc_notifications_mark_all_read():
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()
    try:
        cur.execute(
            """
            UPDATE public.nc_notifications
            SET is_read = TRUE
            WHERE recipient_user_id = %s AND is_read = FALSE
            """,
            (user_id,),
        )
        db.commit()
        flash("All notifications marked as read.", "success")
        return redirect(url_for("nc_notifications_page"))
    except Exception:
        db.rollback()
        app.logger.exception("Failed to mark all notifications as read")
        raise
    finally:
        cur.close()
#End of Feature Notification Clank Clank (Oct 29, 2026)

#Dynamically Notification count processor Oct 29, 2026

# Global notification badge count (all Nodigo Circles pages)
@app.context_processor
def inject_nc_notification_unread_count():
    user_id = session.get("user_id")

    if user_id is None:
        return {"notification_unread_count": 0}

    db = get_db()
    cur = db.cursor()

    try:
        cur.execute(
            """
            SELECT COUNT(*)::integer AS unread_count
            FROM public.nc_notifications
            WHERE recipient_user_id = %s
            AND is_read = FALSE
            """,
            (user_id,),
        )

        row = cur.fetchone()

        return {
            "notification_unread_count": (
                row["unread_count"] if row else 0
            )
        }

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to load the global notification badge count"
        )
        return {"notification_unread_count": 0}

    finally:
        cur.close()

#Adding read counts live Oct 29, 2026

# Get the current user's unread notification count for JavaScript (Oct 29, 2026)
@app.get("/nodigo-circles/notifications/unread-count")
def nc_notifications_unread_count():
    user_id = session.get("user_id")

    if user_id is None:
        return jsonify({"unread_count": 0}), 401

    db = get_db()
    cur = db.cursor()

    try:
        cur.execute(
            """
            SELECT COUNT(*)::integer AS unread_count
            FROM public.nc_notifications
            WHERE recipient_user_id = %s
            AND is_read = FALSE
            """,
            (user_id,),
        )

        row = cur.fetchone()

        return jsonify({
            "unread_count": int(row["unread_count"]) if row else 0
        })

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to retrieve unread notification count"
        )
        return jsonify({"error": "Unable to retrieve notification count"}), 500

    finally:
        cur.close()


#Private Conversation Messages Feature (Date Added: Oct 31, 2026)

def _nc_dm_list_conversations(cur, user_id, limit=30):
    """Return latest private conversations, including each peer's presence."""
    cur.execute(
        """
        SELECT
            c.id AS conversation_id,
            peer.id AS peer_user_id,
            peer.username AS peer_username,
            COALESCE(NULLIF(BTRIM(peer.display_name), ''), peer.username)
                AS peer_display_name,
            COALESCE(
                presence.last_seen >= CURRENT_TIMESTAMP - INTERVAL '90 seconds',
                FALSE
            ) AS peer_is_online,
            latest.body AS last_message_text,
            latest.sender_user_id AS last_sender_user_id,
            latest.created_at AS last_message_at,
            COALESCE(unread.unread_count, 0)::integer AS unread_count
        FROM public.nc_dm_conversations AS c
        JOIN public.users AS peer
        ON peer.id = CASE
                WHEN c.user_low_id = %s THEN c.user_high_id
                ELSE c.user_low_id
            END
        LEFT JOIN public.nc_user_presence AS presence
        ON presence.user_id = peer.id
        LEFT JOIN LATERAL (
            SELECT m.body, m.sender_user_id, m.created_at
            FROM public.nc_dm_messages AS m
            WHERE m.conversation_id = c.id
            ORDER BY m.id DESC
            LIMIT 1
        ) AS latest ON TRUE
        LEFT JOIN LATERAL (
            SELECT COUNT(*)::integer AS unread_count
            FROM public.nc_dm_messages AS unread
            WHERE unread.conversation_id = c.id
            AND unread.recipient_user_id = %s
            AND unread.read_at IS NULL
        ) AS unread ON TRUE
        WHERE c.user_low_id = %s OR c.user_high_id = %s
        ORDER BY COALESCE(latest.created_at, c.updated_at) DESC, c.id DESC
        LIMIT %s
        """,
        (user_id, user_id, user_id, user_id, limit),
    )
    return cur.fetchall()


def _nc_dm_unread_count(cur, user_id):
    cur.execute(
        """
        SELECT COUNT(*)::integer AS unread_count
        FROM public.nc_dm_messages
        WHERE recipient_user_id = %s
        AND read_at IS NULL
        """,
        (user_id,),
    )
    row = cur.fetchone()
    return int(row["unread_count"] or 0) if row else 0


def _nc_dm_get_conversation(cur, conversation_id, user_id):
    """Return a conversation only when the signed-in user is a participant."""
    cur.execute(
        """
        SELECT id, user_low_id, user_high_id
        FROM public.nc_dm_conversations
        WHERE id = %s
        AND (user_low_id = %s OR user_high_id = %s)
        """,
        (conversation_id, user_id, user_id),
    )
    return cur.fetchone()


@app.context_processor
def inject_nc_messages_sidebar_data():
    """Expose real recent conversations and unread count to the shared layout."""
    user_id = session.get("user_id")
    defaults = {
        "nc_recent_conversations": [],
        "nc_message_unread_count": 0,
    }
    if user_id is None:
        return defaults

    db = get_db()
    cur = db.cursor()
    try:
        conversations = _nc_dm_list_conversations(cur, user_id, limit=5)
        unread_count = _nc_dm_unread_count(cur, user_id)
        return {
            "nc_recent_conversations": conversations,
            "nc_message_unread_count": unread_count,
        }
    except Exception:
        db.rollback()
        app.logger.exception("Failed to load Nodigo Circles DM sidebar data")
        return defaults
    finally:
        cur.close()


@app.get("/nodigo-circles/messages")
def nc_messages_page():
    """Show the inbox and recent direct conversations."""
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()
    try:
        conversations = _nc_dm_list_conversations(cur, user_id, limit=50)
        return render_template(
            "nc/messages.html",
            conversations=conversations,
            active_conversation=None,
            messages=[],
            last_message_id=0,
            active_page="messages",
        )
    except Exception:
        db.rollback()
        app.logger.exception("Failed to open Nodigo Circles inbox")
        raise
    finally:
        cur.close()


@app.post("/nodigo-circles/messages/start")
def nc_messages_start():
    """Create or reuse a private conversation by the recipient's username."""
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    recipient_username = (request.form.get("recipient_username") or "").strip()
    if not recipient_username:
        flash("Enter the username of the person you want to message.", "error")
        return redirect(url_for("nc_messages_page"))

    db = get_db()
    cur = db.cursor()
    try:
        cur.execute(
            """
            SELECT id, username
            FROM public.users
            WHERE LOWER(username) = LOWER(%s)
            LIMIT 1
            """,
            (recipient_username,),
        )
        recipient = cur.fetchone()

        if recipient is None:
            flash("We couldn't find that username.", "error")
            return redirect(url_for("nc_messages_page"))

        recipient_id = recipient["id"]
        if recipient_id == user_id:
            flash("You cannot start a conversation with yourself.", "info")
            return redirect(url_for("nc_messages_page"))

        user_low_id, user_high_id = sorted((int(user_id), int(recipient_id)))
        cur.execute(
            """
            INSERT INTO public.nc_dm_conversations (user_low_id, user_high_id)
            VALUES (%s, %s)
            ON CONFLICT (user_low_id, user_high_id) DO NOTHING
            RETURNING id
            """,
            (user_low_id, user_high_id),
        )
        conversation = cur.fetchone()

        if conversation is None:
            cur.execute(
                """
                SELECT id
                FROM public.nc_dm_conversations
                WHERE user_low_id = %s AND user_high_id = %s
                """,
                (user_low_id, user_high_id),
            )
            conversation = cur.fetchone()

        if conversation is None:
            raise RuntimeError("Conversation could not be created or retrieved.")

        db.commit()
        return redirect(
            url_for(
                "nc_messages_conversation",
                conversation_id=conversation["id"],
            )
        )
    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to start Nodigo DM with username %r", recipient_username
        )
        flash("We couldn't start that conversation. Check the Flask terminal.", "error")
        return redirect(url_for("nc_messages_page"))
    finally:
        cur.close()


@app.get("/nodigo-circles/messages/<int:conversation_id>")
def nc_messages_conversation(conversation_id):
    """Open a conversation after confirming the current user belongs to it."""
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()
    try:
        conversation = _nc_dm_get_conversation(cur, conversation_id, user_id)
        if conversation is None:
            flash("That conversation is not available.", "error")
            return redirect(url_for("nc_messages_page"))

        peer_id = (
            conversation["user_high_id"]
            if conversation["user_low_id"] == user_id
            else conversation["user_low_id"]
        )
        cur.execute(
            """
            SELECT id, username,
                COALESCE(NULLIF(BTRIM(display_name), ''), username)
                    AS display_name,
                COALESCE(
                    EXISTS (
                        SELECT 1
                        FROM public.nc_user_presence AS presence
                        WHERE presence.user_id = public.users.id
                            AND presence.last_seen >=
                                CURRENT_TIMESTAMP - INTERVAL '90 seconds'
                    ),
                    FALSE
                ) AS peer_is_online
            FROM public.users
            WHERE id = %s
            """,
            (peer_id,),
        )

        peer = cur.fetchone()
        if peer is None:
            flash("The other account could not be found.", "error")
            return redirect(url_for("nc_messages_page"))

        # Opening the thread marks incoming messages as read for this user only.
        cur.execute(
            """
            UPDATE public.nc_dm_messages
            SET read_at = CURRENT_TIMESTAMP
            WHERE conversation_id = %s
            AND recipient_user_id = %s
            AND read_at IS NULL
            """,
            (conversation_id, user_id),
        )
        db.commit()
        
        try:
            _nc_dm_emit_sidebar_update(cur, [user_id])
        except Exception:
            app.logger.exception("Could not push Nodigo DM read-state update")
            
        cur.execute(
            """
            SELECT id, conversation_id, sender_user_id,
            recipient_user_id, body, created_at, read_at
            FROM public.nc_dm_messages
            WHERE conversation_id = %s
            ORDER BY id DESC
            LIMIT 100
            """,
            (conversation_id,),
        )
        messages = list(reversed(cur.fetchall()))
        conversations = _nc_dm_list_conversations(cur, user_id, limit=50)
        last_message_id = messages[-1]["id"] if messages else 0

        active_conversation = {
            "conversation_id": conversation["id"],
            "peer_user_id": peer["id"],
            "peer_username": peer["username"],
            "peer_display_name": peer["display_name"],
            "peer_is_online": bool(peer["peer_is_online"]),
        }

        return render_template(
            "nc/messages.html",
            conversations=conversations,
            active_conversation=active_conversation,
            messages=messages,
            last_message_id=last_message_id,
            active_page="messages",
        )
    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to open Nodigo DM conversation %s", conversation_id
        )
        raise
    finally:
        cur.close()


@app.get("/nodigo-circles/messages/<int:conversation_id>/history")
def nc_messages_history(conversation_id):
    user_id = session.get("user_id")
    if user_id is None:
        return jsonify({"error": "Authentication required."}), 401

    try:
        after_id = max(0, int(request.args.get("after_id", "0")))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid after_id."}), 400

    db = get_db()
    cur = db.cursor()
    try:
        conversation = _nc_dm_get_conversation(cur, conversation_id, user_id)
        if conversation is None:
            return jsonify({"error": "Conversation not found."}), 404

        cur.execute(
            """
            UPDATE public.nc_dm_messages
            SET read_at = CURRENT_TIMESTAMP
            WHERE conversation_id = %s
              AND recipient_user_id = %s
              AND read_at IS NULL
            """,
            (conversation_id, user_id),
        )
        newly_read_count = cur.rowcount
        db.commit()

        cur.execute(
            """
            SELECT id, sender_user_id, body, created_at
            FROM public.nc_dm_messages
            WHERE conversation_id = %s AND id > %s
            ORDER BY id ASC
            LIMIT 100
            """,
            (conversation_id, after_id),
        )
        rows = cur.fetchall()
        messages = [
            {
                "id": row["id"],
                "conversation_id": conversation_id,
                "sender_user_id": row["sender_user_id"],
                "body": row["body"],
                "created_at": row["created_at"].isoformat(),
            }
            for row in rows
        ]

        # The DB commit is complete. Broadcast the current read/unread state.
        try:
            if newly_read_count:
                _nc_dm_emit_sidebar_update(cur, [user_id])
            unread_count = _nc_dm_unread_count(cur, user_id)
        except Exception:
            app.logger.exception("Could not refresh Nodigo DM unread count")
            unread_count = 0

        return jsonify({"messages": messages, "unread_count": unread_count})
    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to fetch Nodigo DM history for conversation %s",
            conversation_id,
        )
        return jsonify({"error": "Unable to load messages."}), 500
    finally:
        cur.close()


@app.post("/nodigo-circles/messages/<int:conversation_id>/send")
def nc_messages_send(conversation_id):
    """Save a private message, then push it and fresh sidebar data live."""
    user_id = session.get("user_id")
    if user_id is None:
        return jsonify({"error": "Authentication required."}), 401

    data = request.get_json(silent=True) or {}
    body = (data.get("message") or "").strip()
    if not body:
        return jsonify({"error": "Write a message first."}), 400
    if len(body) > 4000:
        return jsonify({"error": "Messages must be 4,000 characters or fewer."}), 400

    db = get_db()
    cur = db.cursor()
    try:
        conversation = _nc_dm_get_conversation(cur, conversation_id, user_id)
        if conversation is None:
            return jsonify({"error": "Conversation not found."}), 404

        recipient_id = (
            conversation["user_high_id"]
            if conversation["user_low_id"] == user_id
            else conversation["user_low_id"]
        )

        cur.execute(
            """
            INSERT INTO public.nc_dm_messages
                (conversation_id, sender_user_id, recipient_user_id, body)
            VALUES (%s, %s, %s, %s)
            RETURNING id, sender_user_id, body, created_at
            """,
            (conversation_id, user_id, recipient_id, body),
        )
        row = cur.fetchone()

        cur.execute(
            """
            UPDATE public.nc_dm_conversations
            SET updated_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (conversation_id,),
        )
        db.commit()

        message_payload = {
            "id": row["id"],
            "conversation_id": conversation_id,
            "sender_user_id": row["sender_user_id"],
            "body": row["body"],
            "created_at": row["created_at"].isoformat(),
        }

        # Delivery follows the successful commit. The message event updates an
        # open thread; sidebar_update refreshes badges and conversation previews
        # on all pages/tabs belonging to both participants.
        try:
            socketio.emit(
                "nc_dm_new_message",
                message_payload,
                to=f"nc_dm_{conversation_id}",
            )
            _nc_dm_emit_sidebar_update(cur, [user_id, recipient_id])
        except Exception:
            app.logger.exception(
                "DM %s was saved but one or more live events failed", row["id"]
            )

        return jsonify({"message": message_payload}), 201
    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to send Nodigo DM in conversation %s", conversation_id
        )
        return jsonify({"error": "The message could not be sent."}), 500
    finally:
        cur.close()


@app.get("/nodigo-circles/messages/unread-count")
def nc_messages_unread_count():
    """Unread DM count endpoint for the shared sidebar badge."""
    user_id = session.get("user_id")
    if user_id is None:
        return jsonify({"unread_count": 0}), 401

    db = get_db()
    cur = db.cursor()
    try:
        return jsonify({"unread_count": _nc_dm_unread_count(cur, user_id)})
    except Exception:
        db.rollback()
        app.logger.exception("Failed to retrieve unread Nodigo DM count")
        return jsonify({"error": "Unable to retrieve unread count."}), 500
    finally:
        cur.close()
        
        
def _nc_dm_socket_room(conversation_id):
    return f"nc_dm_{int(conversation_id)}"

#Direct Message SocketIO Handler (Date added: Oct 31, 2026)
@socketio.on("nc_dm_sidebar_join")
def handle_nc_dm_sidebar_join(_data=None):
    """Join the current user's private room for site-wide live sidebar updates."""
    user_id = session.get("user_id")
    if user_id is None:
        return
    nc_dm_join_room(f"nc_dm_user_{int(user_id)}")


@socketio.on("nc_dm_join")
def handle_nc_dm_join(data):
    """Authorize conversation membership once before joining its private room."""
    user_id = session.get("user_id")
    if user_id is None:
        socketio.emit(
            "nc_dm_error",
            {"message": "Please sign in again to use messages."},
            to=request.sid,
        )
        return

    try:
        conversation_id = int((data or {}).get("conversation_id", 0))
        if conversation_id <= 0:
            raise ValueError("Invalid conversation ID")
    except (TypeError, ValueError):
        socketio.emit(
            "nc_dm_error",
            {"message": "Invalid conversation."},
            to=request.sid,
        )
        return

    db = get_db()
    cur = db.cursor()
    try:
        conversation = _nc_dm_get_conversation(cur, conversation_id, user_id)
        if conversation is None:
            socketio.emit(
                "nc_dm_error",
                {"message": "You are not allowed to join this conversation."},
                to=request.sid,
            )
            return

        nc_dm_join_room(_nc_dm_socket_room(conversation_id))
        socketio.emit(
            "nc_dm_joined",
            {"conversation_id": conversation_id},
            to=request.sid,
        )
    except Exception:
        app.logger.exception(
            "Socket.IO could not join Nodigo DM conversation %s",
            conversation_id,
        )
        socketio.emit(
            "nc_dm_error",
            {"message": "Unable to join this conversation."},
            to=request.sid,
        )
    finally:
        cur.close()


@socketio.on("nc_dm_typing")
def handle_nc_dm_typing(data):
    """Relay typing without a database query on every keystroke."""
    user_id = session.get("user_id")
    if user_id is None:
        return

    try:
        conversation_id = int((data or {}).get("conversation_id", 0))
        if conversation_id <= 0:
            return
    except (TypeError, ValueError):
        return

    room = _nc_dm_socket_room(conversation_id)
    try:
        # A socket can send typing only after the authenticated nc_dm_join event
        # has already checked that the user belongs to this conversation.
        if room not in nc_dm_socket_rooms():
            return

        display_name = (
            session.get("display_name")
            or session.get("username")
            or "A member"
        )
        socketio.emit(
            "nc_dm_peer_typing",
            {
                "conversation_id": conversation_id,
                "user_id": int(user_id),
                "display_name": display_name,
                "is_typing": bool((data or {}).get("is_typing")),
            },
            to=room,
            skip_sid=request.sid,
        )
    except Exception:
        app.logger.exception(
            "Failed to relay Nodigo DM typing state for conversation %s",
            conversation_id,
        )

def _nc_dm_serialize_conversations(rows):
    """Convert RealDictCursor rows to browser-safe conversation objects."""
    conversations = []
    for row in rows:
        conversation_id = int(row["conversation_id"])
        last_sender = row.get("last_sender_user_id")
        conversations.append({
            "conversation_id": conversation_id,
            "peer_user_id": int(row["peer_user_id"]),
            "peer_username": row["peer_username"],
            "peer_display_name": row["peer_display_name"],
            "last_message_text": row.get("last_message_text") or "",
            "last_sender_user_id": int(last_sender) if last_sender is not None else None,
            "unread_count": int(row.get("unread_count") or 0),
            "url": url_for(
                "nc_messages_conversation",
                conversation_id=conversation_id,
            ),
        })
    return conversations


def _nc_dm_sidebar_payload(cur, user_id, include_inbox=False):
    """Build current sidebar data; load the larger inbox only on Messages page."""
    sidebar_rows = _nc_dm_list_conversations(cur, user_id, limit=6)
    payload = {
        "unread_count": _nc_dm_unread_count(cur, user_id),
        "conversations": _nc_dm_serialize_conversations(sidebar_rows),
    }
    if include_inbox:
        inbox_rows = _nc_dm_list_conversations(cur, user_id, limit=50)
        payload["inbox_conversations"] = _nc_dm_serialize_conversations(inbox_rows)
    return payload


def _nc_dm_emit_sidebar_update(cur, user_ids):
    """Push fresh sidebar data to every currently connected session for users."""
    for target_id in {int(value) for value in user_ids if value is not None}:
        try:
            payload = _nc_dm_sidebar_payload(cur, target_id)
            socketio.emit(
                "nc_dm_sidebar_update",
                payload,
                to=f"nc_dm_user_{target_id}",
            )
        except Exception:
            # A sidebar refresh must never make a message appear to have failed
            # after its database transaction has already committed.
            app.logger.exception(
                "Could not push live DM sidebar update for user %s", target_id
            )


@app.get("/nodigo-circles/messages/sidebar-data")
def nc_messages_sidebar_data():
    """Initial/recovery snapshot used by the shared site-wide sidebar."""
    user_id = session.get("user_id")
    if user_id is None:
        return jsonify({"error": "Authentication required."}), 401

    db = get_db()
    cur = db.cursor()
    try:
        include_inbox = request.args.get("include_inbox") == "1"
        return jsonify(_nc_dm_sidebar_payload(cur, user_id, include_inbox=include_inbox))
    except Exception:
        db.rollback()
        app.logger.exception("Failed to load live Nodigo DM sidebar data")
        return jsonify({"error": "Unable to load messages."}), 500
    finally:
        cur.close()

#Message Filter User Feature Date Added (Nov 2, 2026)
@app.get("/nodigo-circles/messages/search-people")
def nc_messages_search_people():
    """Search registered members by display name or username for direct messages."""
    user_id = session.get("user_id")
    if user_id is None:
        return jsonify({"error": "Authentication required."}), 401

    query = (request.args.get("q") or "").strip()
    if len(query) < 2:
        return jsonify({"results": []})
    if len(query) > 60:
        query = query[:60]

    pattern = f"%{query}%"
    db = get_db()
    cur = db.cursor()
    try:
        cur.execute(
            """
            SELECT
                u.username,
                COALESCE(NULLIF(BTRIM(u.display_name), ''), u.username)
                    AS display_name,
                EXISTS (
                    SELECT 1
                    FROM public.nc_user_presence AS p
                    WHERE p.user_id = u.id
                    AND p.last_seen >= CURRENT_TIMESTAMP - INTERVAL '90 seconds'
                ) AS is_online
            FROM public.users AS u
            WHERE u.id <> %s
            AND (
                    u.username ILIKE %s
                    OR COALESCE(NULLIF(BTRIM(u.display_name), ''), u.username) ILIKE %s
            )
            ORDER BY
                CASE
                    WHEN LOWER(u.username) = LOWER(%s) THEN 0
                    WHEN LOWER(COALESCE(NULLIF(BTRIM(u.display_name), ''), u.username)) = LOWER(%s) THEN 1
                    ELSE 2
                END,
                LOWER(COALESCE(NULLIF(BTRIM(u.display_name), ''), u.username)),
                LOWER(u.username)
            LIMIT 12
            """,
            (user_id, pattern, pattern, query, query),
        )
        rows = cur.fetchall()
        return jsonify({
            "results": [
                {
                    "username": row["username"],
                    "display_name": row["display_name"],
                    "is_online": bool(row["is_online"]),
                }
                for row in rows
            ]
        })
    except Exception:
        db.rollback()
        app.logger.exception("Nodigo Messages member search failed for %r", query)
        return jsonify({"error": "Unable to search members right now."}), 500
    finally:
        cur.close()
        
@app.get("/nodigo-circles/messages/presence")
def nc_messages_presence():
    user_id = session.get("user_id")
    if user_id is None:
        return jsonify({"error": "Authentication required."}), 401

    raw_ids = request.args.getlist("conversation_id")
    if len(raw_ids) > 50:
        return jsonify({"error": "Too many conversations requested."}), 400

    conversation_ids = []
    try:
        for value in raw_ids:
            conversation_id = int(value)
            if conversation_id > 0 and conversation_id not in conversation_ids:
                conversation_ids.append(conversation_id)
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid conversation ID."}), 400

    if not conversation_ids:
        return jsonify({"presence": []})

    db = get_db()
    cur = db.cursor()
    try:
        cur.execute(
            """
            SELECT
                c.id AS conversation_id,
                COALESCE(
                    presence.last_seen >= CURRENT_TIMESTAMP - INTERVAL '90 seconds',
                    FALSE
                ) AS is_online
            FROM public.nc_dm_conversations AS c
            JOIN public.users AS peer
            ON peer.id = CASE
                    WHEN c.user_low_id = %s THEN c.user_high_id
                    ELSE c.user_low_id
                END
            LEFT JOIN public.nc_user_presence AS presence
            ON presence.user_id = peer.id
            WHERE c.id = ANY(%s::integer[])
            AND (c.user_low_id = %s OR c.user_high_id = %s)
            ORDER BY c.id
            """,
            (user_id, conversation_ids, user_id, user_id),
        )
        rows = cur.fetchall()
        return jsonify({
            "presence": [
                {
                    "conversation_id": int(row["conversation_id"]),
                    "is_online": bool(row["is_online"]),
                }
                for row in rows
            ]
        })
    except Exception:
        db.rollback()
        app.logger.exception("Failed to refresh Nodigo DM peer presence")
        return jsonify({"error": "Unable to retrieve member presence."}), 500
    finally:
        cur.close()

# Start the Flask-SocketIO server
if __name__ == "__main__":
    socketio.run(app, host="127.0.0.1", port=5000, debug=True)
    # Use this configuration to allow connections from other devices
    # socketio.run(app, host="0.0.0.0", port=5000, debug=False)
