# Import required libraries and Flask components
import os
import psycopg2
import psycopg2.extras
import sys
import shutil
import re
import uuid
from flask import jsonify
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash
from flask_socketio import (
    SocketIO,
    join_room as nc_dm_join_room,
    rooms as nc_dm_socket_rooms,
)
from flask import Flask, request, render_template, redirect, url_for, session, g, flash
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from psycopg2.extras import RealDictCursor
from datetime import timedelta

# Load environment variables from .env
load_dotenv()

# Functions constants
NC_MOMENT_MAX_BYTES = 5 * 1024 * 1024
NC_MOMENT_ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
NC_MOMENT_THEMES = {"plum", "mint", "coral", "blue", "gold"}
NC_MOMENT_EMOJIS = {"✦", "🌱", "☕", "🎨", "💜", "🚀"}

# Date Added: Nov 15, 2026
NC_MOMENT_MAX_BYTES = 5 * 1024 * 1024
NC_MOMENT_ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
# Nodigo Circles regular post media settings | Date Added: Nov 15, 2026
NC_POST_MEDIA_MAX_BYTES = 50 * 1024 * 1024  # 50 MB

NC_POST_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}

NC_POST_VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm"}

NC_POST_MEDIA_EXTENSIONS = NC_POST_IMAGE_EXTENSIONS | NC_POST_VIDEO_EXTENSIONS

# Multi-photo / music posts
NC_POST_AUDIO_EXTENSIONS = {".mp3", ".m4a", ".ogg", ".wav"}
NC_POST_MAX_PHOTOS = 10  # photos per post
NC_POST_IMAGE_MAX_BYTES = 15 * 1024 * 1024  # 15 MB per photo
NC_POST_AUDIO_MAX_BYTES = 15 * 1024 * 1024  # 15 MB per song

# Date Added: Nov 16, 2026
NC_POST_COMMENT_MAX_LENGTH = 1000

# Language Feature Constant | Date  Added: Nov 16, 2026

# timezone depends on user log in (Date Added: Nov 12, 2026)
NC_SETTINGS_DEFAULTS = {
    "profile_private": False,
    "notify_new_posts": True,
    "notify_post_shares": True,
    "notify_messages": True,
    "theme": "light",
    "timezone": "Asia/Manila",
}

NC_ALLOWED_TIMEZONES = {
    "Asia/Manila",
    "Asia/Singapore",
    "Asia/Tokyo",
    "Asia/Dubai",
    "Europe/London",
    "Europe/Paris",
    "America/Los_Angeles",
    "America/Denver",
    "America/Chicago",
    "America/New_York",
    "UTC",
}


# MANILA_TZ = ZoneInfo("Asia/Manila")

# Get database credentials from .env
DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DATABASE_URL = os.getenv("DATABASE_URL")

#feature additional for posting multi-media/photo/video/photo with music to support app.py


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

# Keep users signed in for 30 days when they select "Keep me signed in".
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)


# Enable real-time communication using SocketIO
socketio = SocketIO(app, cors_allowed_origins="*")

# secret key for login for unique login
app.secret_key = os.getenv("SECRET_KEY") or os.urandom(24)


# Timezone information Date Added: (November 5, 2026)
# Nodigo Circles timezone configuration

# Replace timezone with dynamic timezone (Date Added: Nov 12, 2026)
def user_datetime(value, date_format="%b %d, %Y at %I:%M %p"):
    """
    Convert a database timestamp to the logged-in user's timezone.
    """
    if value is None:
        return ""

    if value.tzinfo is None:
        # Preserve existing behavior for naive timestamps.
        return value.strftime(date_format)

    timezone_name = getattr(g, "nc_user_timezone", "Asia/Manila")

    try:
        user_timezone = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError):
        user_timezone = ZoneInfo("Asia/Manila")

    return value.astimezone(user_timezone).strftime(date_format)


app.add_template_filter(user_datetime, "user_datetime")


# Load user's save timezone per request (Date Added: Nov 12, 2026)
@app.before_request
def load_nc_user_timezone():
    g.nc_user_timezone = "Asia/Manila"

    user_id = session.get("user_id")

    if not user_id:
        return

    conn = get_db()

    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT timezone
                FROM public.nc_user_settings
                WHERE user_id = %s
                """,
                (user_id,),
            )

            settings = cursor.fetchone()

            if settings:
                timezone = settings.get("timezone")

                if timezone:
                    g.nc_user_timezone = timezone

    except Exception as e:
        app.logger.warning(
            "Unable to load user timezone: %s",
            e,
        )


# Feature Settings (Date Added: Nov 12, 2026)


def _nc_get_user_settings(cur, user_id):
    cur.execute(
        """
        SELECT profile_private, notify_new_posts, notify_post_shares,
        notify_messages, theme, timezone
        FROM public.nc_user_settings
        WHERE user_id = %s
        """,
        (user_id,),
    )
    row = cur.fetchone()
    if not row:
        return dict(NC_SETTINGS_DEFAULTS)
    result = dict(NC_SETTINGS_DEFAULTS)
    result.update(dict(row))
    return result


@app.route("/nc/settings", methods=["GET", "POST"])
def nc_settings_page():
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()
    try:
        if request.method == "POST":
            action = (request.form.get("action") or "preferences").strip()

            if action == "account":
                display_name = (request.form.get("display_name") or "").strip()
                username = (request.form.get("username") or "").strip()

                new_password = request.form.get("new_password") or ""
                current_password = request.form.get("current_password") or ""
                confirm_password = request.form.get("confirm_password") or ""

                # Retrieve the existing password hash.
                cur.execute(
                    """
                    SELECT password_hash
                    FROM public.users
                    WHERE id = %s
                    """,
                    (user_id,),
                )

                user_record = cur.fetchone()

                if not user_record:
                    flash("Account not found.", "error")
                    return redirect(url_for("nc_settings_page"))

                password_hash = user_record["password_hash"]

                # Validate password only when a new password was supplied.
                if new_password:
                    if not current_password or not check_password_hash(
                        password_hash, current_password
                    ):
                        flash(
                            "Enter your current password correctly to change it.",
                            "error",
                        )
                        return redirect(url_for("nc_settings_page"))

                    if len(new_password) < 8 or len(new_password) > 128:
                        flash("New password must be 8–128 characters.", "error")
                        return redirect(url_for("nc_settings_page"))

                    if new_password != confirm_password:
                        flash("New password and confirmation do not match.", "error")
                        return redirect(url_for("nc_settings_page"))

                    # Generate a fresh password hash.
                    password_hash = generate_password_hash(new_password)

                # Update account information.
                cur.execute(
                    """
                    UPDATE public.users
                    SET
                        display_name = %s,
                        username = %s,
                        password_hash = %s
                    WHERE id = %s
                    """,
                    (
                        display_name,
                        username,
                        password_hash,
                        user_id,
                    ),
                )

                if cur.rowcount != 1:
                    db.rollback()
                    flash("Unable to update your account.", "error")
                    return redirect(url_for("nc_settings_page"))

                db.commit()

                session["display_name"] = display_name
                session["username"] = username

                flash("Your account details have been updated.", "success")
                return redirect(url_for("nc_settings_page"))

            # Preferences form
            profile_private = request.form.get("profile_private") == "on"
            notify_new_posts = request.form.get("notify_new_posts") == "on"
            notify_post_shares = request.form.get("notify_post_shares") == "on"
            notify_messages = request.form.get("notify_messages") == "on"
            theme = (request.form.get("theme") or "light").strip()
            timezone = (request.form.get("timezone") or "Asia/Manila").strip()

            if theme not in {"light", "dark", "system"}:
                flash("Choose a valid appearance theme.", "error")
                return redirect(url_for("nc_settings_page"))
            if timezone not in NC_ALLOWED_TIMEZONES:
                flash("Choose a supported timezone.", "error")
                return redirect(url_for("nc_settings_page"))

            cur.execute(
                """
                INSERT INTO public.nc_user_settings (
                    user_id, profile_private, notify_new_posts,
                    notify_post_shares, notify_messages, theme,
                    timezone, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
                ON CONFLICT (user_id) DO UPDATE SET
                    profile_private = EXCLUDED.profile_private,
                    notify_new_posts = EXCLUDED.notify_new_posts,
                    notify_post_shares = EXCLUDED.notify_post_shares,
                    notify_messages = EXCLUDED.notify_messages,
                    theme = EXCLUDED.theme,
                    timezone = EXCLUDED.timezone,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    user_id,
                    profile_private,
                    notify_new_posts,
                    notify_post_shares,
                    notify_messages,
                    theme,
                    timezone,
                ),
            )
            db.commit()
            flash("Your Nodigo Circles preferences have been saved.", "success")
            return redirect(url_for("nc_settings_page"))

        cur.execute(
            """
            SELECT id, display_name, username
            FROM public.users
            WHERE id = %s
            """,
            (user_id,),
        )
        account = cur.fetchone()
        if account is None:
            session.clear()
            return redirect(url_for("login"))

        settings = _nc_get_user_settings(cur, user_id)
        return render_template(
            "nc/settings.html",
            account=account,
            settings=settings,
            active_page="settings",
        )
    except Exception:
        db.rollback()
        app.logger.exception("Failed to load or save Nodigo Circles settings")
        flash(
            "We couldn't save or load your settings. Please check the Flask log.",
            "error",
        )
        return redirect(url_for("nodigocircles_home_feed"))
    finally:
        cur.close()


@app.context_processor
def inject_nc_saved_theme():
    """Expose the signed-in user's saved theme to every template."""

    user_id = session.get("user_id")

    if user_id is None:
        return {"nc_saved_theme": "light"}

    db = get_db()
    cur = db.cursor()

    try:
        cur.execute(
            """
            SELECT theme
            FROM public.nc_user_settings
            WHERE user_id = %s
            """,
            (user_id,),
        )

        row = cur.fetchone()

        saved_theme = (
            row["theme"]
            if row and row.get("theme") in {"light", "dark", "system"}
            else "light"
        )

        return {"nc_saved_theme": saved_theme}

    except Exception:
        db.rollback()
        app.logger.exception("Could not load Nodigo Circles theme preference")
        return {"nc_saved_theme": "light"}

    finally:
        cur.close()


# Handle user login and authentication
@app.route("/", methods=["GET", "POST"])
def login():

    if request.method == "POST":
        # Read and validate the submitted credentials
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        remember_me = request.form.get("remember_me") == "on"

        if not username or not password:
            return render_template(
                "nc/login.html",
                error="Enter your username and password.",
                entered_username=username,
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
            session["display_name"] = user.get("display_name") or user["username"]

            # Save the account creation date in a readable format
            created_at = user["created_at"]

            session["created_at"] = (
                created_at.strftime("%Y-%m-%d %H:%M:%S") if created_at else ""
            )

            # Enable or disable persistent login
            session.permanent = remember_me

            # Redirect to the main page after successful login
            return redirect(url_for("nodigocircles_home_feed"))

        # Show an error if the credentials are incorrect
        return render_template(
            "nc/login.html",
            error="Invalid username or password.",
            entered_username=username,
        )

    # Display the login page
    return render_template(
        "nc/login.html",
        entered_username="",
    )


# End of Login Function

# Logout
@app.route("/logout", methods=["GET", "POST"])
def logout():
    user_id = session.get("user_id")

    app.logger.info("Logout requested for user_id=%r", user_id)

    # Completely clear the authenticated session.
    session.clear()

    # Redirect to login.
    response = redirect(url_for("login"))

    # Prevent browser and intermediary caching.
    response.headers["Cache-Control"] = (
        "no-store, no-cache, must-revalidate, max-age=0, private"
    )
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    response.headers["Vary"] = "Cookie"

    app.logger.info("Logout completed for user_id=%r", user_id)

    return response


# End of Logout

#Prevent page caching
@app.after_request
def prevent_authenticated_page_caching(response):
    """
    Prevent authenticated Nodigo Circles pages from being
    stored and restored after logout.
    """

    if session.get("user_id") is not None:
        response.headers["Cache-Control"] = (
            "no-store, no-cache, must-revalidate, max-age=0, private"
        )
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        response.headers["Vary"] = "Cookie"

    return response
#End 

# Register Social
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
    # username = request.form.get("username", "").strip().lower()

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
    #username_pattern = r"[a-z0-9_.-]{3,30}"
    username_pattern = r"[A-Za-z0-9_.-]{3,30}"
    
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


# End of Register

# Patch for Online and Offline Feature version 0.1 (October 28, 2026)
@app.post("/nc/presence/heartbeat")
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


# End of Patch for Online and Offline Feature version 0.1 (October 28, 2026)

# Counting dynamically feature of friend//projects/posts  version 0.1 (October 28, 2026)
@app.context_processor
def inject_nc_profile_card_data():
    """Load persisted introduction and dynamic friend/project/post counts."""
    user_id = session.get("user_id")
    defaults = {
        "nc_introduction": "",
        "nc_friend_count": 0,
        "nc_project_count": 0,
        "nc_post_count": 0,
        "nc_repost_count": 0,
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
                        FROM public.nc_post_shares s
                        WHERE s.user_id = u.id
                    ) AS nc_repost_count,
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
                "nc_repost_count": row.get("nc_repost_count") or 0,
            }
        return defaults
    except Exception:
        # Do not crash unrelated pages if a profile-card migration has not been run.
        db.rollback()
        app.logger.exception("Failed to load Nodigo Circles profile-card data")
        return defaults
    finally:
        cur.close()


# fixing the repost count profile (Date Added: Nov 12, 2026)


def get_nc_profile_repost_count(profile_user_id):
    """Get the repost count for the profile owner being viewed."""

    if profile_user_id is None:
        return 0

    db = get_db()
    cur = db.cursor()

    try:
        cur.execute(
            """
            SELECT COUNT(*)::integer AS nc_repost_count
            FROM public.nc_post_shares
            WHERE user_id = %s
            """,
            (profile_user_id,),
        )

        row = cur.fetchone()

        return row.get("nc_repost_count", 0) if row else 0

    except Exception:
        db.rollback()
        app.logger.exception("Failed to load profile owner's repost count")
        return 0

    finally:
        cur.close()


# Change of feature updated introduction | Date added: Nov 26, 2026


@app.route("/nc/update-introduction", methods=["POST"])
def nc_update_introduction():
    """Save the logged-in user's profile introduction and redirect to their profile."""

    user_id = session.get("user_id")

    if user_id is None:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()

    try:
        user_id = int(user_id)

        # Retrieve the logged-in user's username.
        cur.execute(
            """
            SELECT username
            FROM public.users
            WHERE id = %s
            """,
            (user_id,),
        )

        user = cur.fetchone()

        if user is None:
            session.clear()
            return redirect(url_for("login"))

        intro_username = user["username"]

        # Get and validate the introduction.
        introduction = request.form.get("introduction", "").strip()

        if len(introduction) > 240:
            flash("Your introduction must be 240 characters or fewer.", "error")
            return redirect(url_for("nc_profile_details", username=intro_username))

        # Update the introduction.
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
            flash("Your profile could not be found.", "error")
            return redirect(url_for("nc_profile_details", username=intro_username))

        db.commit()

        flash("Your introduction has been saved.", "success")

        return redirect(url_for("nc_profile_details", username=intro_username))

    except (TypeError, ValueError):
        db.rollback()
        session.clear()
        return redirect(url_for("login"))

    except Exception:
        db.rollback()
        app.logger.exception("Failed to save Nodigo Circles introduction")
        flash("Could not save your introduction. Please try again.", "error")
        return redirect(url_for("nodigocircles_home_feed"))

    finally:
        cur.close()


# IMPORTANT INTEGRATION NOTES:
# - nc_post_count counts rows in public.nc_posts authored by the signed-in user.
# - nc_project_count counts rows in public.nc_projects authored by the user. Make sure
#   your project creation route inserts into this table, or adjust this query to your
#   existing projects table to avoid a separate/duplicate source of project data.
# - nc_friend_count counts accepted friendships from public.nc_friendships. Pending
#   requests are intentionally not counted. If you already have friend-request logic,
#   adapt that query to its existing table/status values instead of duplicating it.
# End of Counting dynamically feature of friend//projects/posts  version 0.1 (October 28, 2026)

# profile Details Version 0.1 (October 28, 2026)


@app.route("/nc/profile", defaults={"username": None}, methods=["GET"])
@app.route("/nc/profile/<string:username>", methods=["GET"])
def nc_profile_details(username):
    """Show a member profile and their authored community posts."""

    viewer_id = session.get("user_id")

    if viewer_id is None:
        return redirect(url_for("login"))

    viewer_id = int(viewer_id)

    db = get_db()
    cur = db.cursor()

    try:
        # --------------------------------------------------
        # 1. Resolve the profile username
        # --------------------------------------------------
        if not username:
            cur.execute(
                """
                SELECT username
                FROM public.users
                WHERE id = %s
                """,
                (viewer_id,),
            )
            viewer = cur.fetchone()

            if viewer is None:
                session.clear()
                return redirect(url_for("login"))

            username = viewer["username"]

        # --------------------------------------------------
        # 2. Load profile identity
        # --------------------------------------------------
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
            return (
                render_template(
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
                    nc_repost_count=0,
                    profile_friendship_status="none",
                ),
                404,
            )

        profile_id = int(profile_user["id"])
        is_own_profile = profile_id == viewer_id

        profile_name = (
            profile_user.get("display_name") or profile_user["username"]
        ).strip()

        profile_user["display_name"] = profile_name

        # --------------------------------------------------
        # 3. Check available optional tables
        # --------------------------------------------------
        cur.execute(
            """
            SELECT
                to_regclass('public.nc_friendships') IS NOT NULL
                    AS has_friendships,
                to_regclass('public.nc_projects') IS NOT NULL
                    AS has_projects,
                to_regclass('public.nc_user_presence') IS NOT NULL
                    AS has_presence
            """
        )
        table_flags = cur.fetchone()

        table_exists_for_friendships = bool(table_flags["has_friendships"])

        # --------------------------------------------------
        # 4. Load profile privacy setting
        # --------------------------------------------------
        cur.execute(
            """
            SELECT COALESCE(profile_private, FALSE) AS profile_private
            FROM public.nc_user_settings
            WHERE user_id = %s
            """,
            (profile_id,),
        )

        privacy_row = cur.fetchone()

        profile_private = bool(privacy_row["profile_private"]) if privacy_row else False

        # --------------------------------------------------
        # 5. Determine friendship status
        # --------------------------------------------------
        profile_friendship_status = "none"

        if not is_own_profile and table_exists_for_friendships:
            cur.execute(
                """
                SELECT requester_id, recipient_id, status
                FROM public.nc_friendships
                WHERE (
                    requester_id = %s AND recipient_id = %s
                )
                OR (
                    requester_id = %s AND recipient_id = %s
                )
                ORDER BY
                    CASE
                        WHEN status = 'accepted' THEN 0
                        ELSE 1
                    END,
                    updated_at DESC
                LIMIT 1
                """,
                (
                    viewer_id,
                    profile_id,
                    profile_id,
                    viewer_id,
                ),
            )

            friendship_row = cur.fetchone()

            if friendship_row:
                if friendship_row["status"] == "accepted":
                    profile_friendship_status = "accepted"

                elif (
                    friendship_row["status"] == "pending"
                    and friendship_row["requester_id"] == viewer_id
                ):
                    profile_friendship_status = "outgoing_pending"

                elif (
                    friendship_row["status"] == "pending"
                    and friendship_row["recipient_id"] == viewer_id
                ):
                    profile_friendship_status = "incoming_pending"

        # --------------------------------------------------
        # 6. Restrict access to private profiles
        # --------------------------------------------------
        if (
            profile_private
            and not is_own_profile
            and profile_friendship_status != "accepted"
        ):
            return (
                render_template(
                    "nc/profile_private.html",
                    profile_user=profile_user,
                    active_page="profile",
                    profile_friendship_status=profile_friendship_status,
                ),
                403,
            )

        # --------------------------------------------------
        # 7. Get repost count
        # --------------------------------------------------
        nc_repost_count = get_nc_profile_repost_count(profile_id)

        # --------------------------------------------------
        # 8. Load profile introduction
        # --------------------------------------------------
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
                """
                SELECT COALESCE(introduction, '') AS introduction
                FROM public.users
                WHERE id = %s
                """,
                (profile_id,),
            )

            intro_row = cur.fetchone()

            if intro_row:
                profile_user["introduction"] = intro_row["introduction"] or ""

        # --------------------------------------------------
        # 9. Load authored post count
        # --------------------------------------------------
        cur.execute(
            """
            SELECT COUNT(*)::integer AS total
            FROM public.nc_posts
            WHERE user_id = %s
            """,
            (profile_id,),
        )
        profile_post_count = int(cur.fetchone()["total"] or 0)


        # --------------------------------------------------
        # 10. Load authored posts, including Kudos data
        # --------------------------------------------------
        cur.execute(
            """
            SELECT
                p.id,
                p.id AS post_id,
                p.user_id AS original_user_id,
                p.content,
                p.post_type,
                p.created_at,
                p.media_path,
                p.media_type,
                p.edited_at,

                (
                    SELECT COUNT(*)::integer
                    FROM public.nc_post_comments AS c
                    WHERE c.post_id = p.id
                ) AS comment_count,

                (
                    SELECT COUNT(*)::integer
                    FROM public.nc_post_kudos AS k
                    WHERE k.post_id = p.id
                ) AS kudos_count,

                EXISTS (
                    SELECT 1
                    FROM public.nc_post_kudos AS k
                    WHERE k.post_id = p.id
                    AND k.user_id = %s
                ) AS kudos_by_me,

                EXISTS (
                    SELECT 1
                    FROM public.nc_saved_posts AS sp
                    WHERE sp.post_id = p.id
                    AND sp.user_id = %s
                ) AS saved_by_me

            FROM public.nc_posts AS p
            WHERE p.user_id = %s
            ORDER BY p.created_at DESC, p.id DESC
            LIMIT 50
            """,
            (
                viewer_id,
                viewer_id,
                profile_id,
            ),
        )

        profile_posts = cur.fetchall()
        nc_attach_post_media(cur, profile_posts)


        # --------------------------------------------------
        # 11. Count accepted friends
        # --------------------------------------------------
        profile_friend_count = 0

        if table_exists_for_friendships:
            cur.execute(
                """
                SELECT COUNT(*)::integer AS total
                FROM (
                    SELECT f.recipient_id AS friend_id
                    FROM public.nc_friendships AS f
                    WHERE f.requester_id = %s
                    AND f.status = 'accepted'

                    UNION

                    SELECT f.requester_id AS friend_id
                    FROM public.nc_friendships AS f
                    WHERE f.recipient_id = %s
                    AND f.status = 'accepted'
                ) AS accepted_friends
                """,
                (profile_id, profile_id),
            )

            profile_friend_count = int(cur.fetchone()["total"] or 0)

        # --------------------------------------------------
        # 12. Load projects
        # --------------------------------------------------
        profile_project_count = 0
        profile_projects = []

        if table_flags["has_projects"]:
            cur.execute(
                """
                SELECT COUNT(*)::integer AS total
                FROM public.nc_projects
                WHERE user_id = %s
                """,
                (profile_id,),
            )

            profile_project_count = int(cur.fetchone()["total"] or 0)

            cur.execute(
                """
                SELECT
                    id,
                    title,
                    COALESCE(description, '') AS description,
                    created_at
                FROM public.nc_projects
                WHERE user_id = %s
                ORDER BY created_at DESC, id DESC
                LIMIT 6
                """,
                (profile_id,),
            )

            profile_projects = cur.fetchall()

        # --------------------------------------------------
        # 13. Check online presence
        # --------------------------------------------------
        profile_is_online = False

        if table_flags["has_presence"]:
            cur.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM public.nc_user_presence
                    WHERE user_id = %s
                    AND last_seen >=
                        CURRENT_TIMESTAMP - INTERVAL '90 seconds'
                ) AS is_online
                """,
                (profile_id,),
            )

            profile_is_online = bool(cur.fetchone()["is_online"])

        # --------------------------------------------------
        # 14. Generate profile initials
        # --------------------------------------------------
        name_parts = profile_name.split()

        profile_initials = (
            "".join(part[0] for part in name_parts[:2]).upper()
            or profile_user["username"][:2].upper()
        )

        # --------------------------------------------------
        # 15. Render profile
        # --------------------------------------------------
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
            nc_repost_count=nc_repost_count,
            profile_friendship_status=profile_friendship_status,
        )

    except Exception:
        db.rollback()

        app.logger.exception(
            "Failed to load Nodigo Circles profile for %s",
            username,
        )

        flash(
            "Unable to load this profile. Please try again.",
            "error",
        )

        return redirect(url_for("nodigocircles_home_feed"))

    finally:
        cur.close()


# End of profile Details Version 0.1 (October 28, 2026)

# Friend System Feature (Date Added: Nov 16, 2026)
def _nc_friend_lock_pair(cur, user_a, user_b):
    """Serialize friendship operations for the same pair of users."""
    cur.execute(
        """
        SELECT pg_advisory_xact_lock(
            LEAST(%s::integer, %s::integer),
            GREATEST(%s::integer, %s::integer)
        )
        """,
        (user_a, user_b, user_a, user_b),
    )


def _nc_friend_get_user(cur, user_id):
    cur.execute(
        """
        SELECT id, username, display_name
        FROM public.users
        WHERE id = %s
        """,
        (user_id,),
    )
    return cur.fetchone()


def _nc_friend_redirect(username):
    if username:
        return redirect(url_for("nc_profile_details", username=username))
    return redirect(url_for("nodigocircles_home_feed"))


@app.post("/nc/friends/request/<int:recipient_id>")
def nc_send_friend_request(recipient_id):
    """Send a friend request or accept an existing reciprocal request."""

    viewer_id = session.get("user_id")

    if viewer_id is None:
        return redirect(url_for("login"))

    viewer_id = session.get("user_id")

    if viewer_id == recipient_id:
        flash("You cannot send a friend request to yourself.", "error")
        return redirect(url_for("nodigocircles_home_feed"))

    db = get_db()
    cur = db.cursor()
    profile_username = None

    try:
        _nc_friend_lock_pair(cur, viewer_id, recipient_id)

        recipient = _nc_friend_get_user(cur, recipient_id)

        if recipient is None:
            db.rollback()
            flash("That member could not be found.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

        profile_username = recipient["username"]

        cur.execute(
            """
            SELECT id, requester_id, recipient_id, status
            FROM public.nc_friendships
            WHERE (
                requester_id = %s AND recipient_id = %s
            )
            OR (
                requester_id = %s AND recipient_id = %s
            )
            FOR UPDATE
            """,
            (viewer_id, recipient_id, recipient_id, viewer_id),
        )

        relationships = cur.fetchall()

        accepted = next(
            (row for row in relationships if row["status"] == "accepted"),
            None,
        )

        if accepted:
            db.rollback()
            flash("You are already friends with this member.", "info")
            return _nc_friend_redirect(profile_username)

        outgoing = next(
            (
                row
                for row in relationships
                if row["requester_id"] == viewer_id
                and row["recipient_id"] == recipient_id
                and row["status"] == "pending"
            ),
            None,
        )

        if outgoing:
            db.rollback()
            flash("Your friend request is already pending.", "info")
            return _nc_friend_redirect(profile_username)

        incoming = next(
            (
                row
                for row in relationships
                if row["requester_id"] == recipient_id
                and row["recipient_id"] == viewer_id
                and row["status"] == "pending"
            ),
            None,
        )

        actor = _nc_friend_get_user(cur, viewer_id)
        actor_name = (
            (actor or {}).get("display_name")
            or (actor or {}).get("username")
            or "A member"
        )

        if incoming:
            # Accept the existing incoming request instead of creating
            # a reciprocal pending request.
            cur.execute(
                """
                UPDATE public.nc_friendships
                SET status = 'accepted',
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (incoming["id"],),
            )

            create_nc_notification(
                cur,
                recipient_id,
                "friend_accepted",
                "Friend request accepted",
                f"{actor_name} accepted your friend request.",
                actor_user_id=viewer_id,
                target_url=url_for(
                    "nc_profile_details",
                    username=actor["username"],
                ),
            )

            db.commit()
            flash("You are now friends with this member.", "success")
            return _nc_friend_redirect(profile_username)

        # Remove old declined or other non-active records for this pair.
        cur.execute(
            """
            DELETE FROM public.nc_friendships
            WHERE (
                requester_id = %s AND recipient_id = %s
            )
            OR (
                requester_id = %s AND recipient_id = %s
            )
            """,
            (viewer_id, recipient_id, recipient_id, viewer_id),
        )

        # Create the new pending request.
        cur.execute(
            """
            INSERT INTO public.nc_friendships
                (requester_id, recipient_id, status)
            VALUES (%s, %s, 'pending')
            """,
            (viewer_id, recipient_id),
        )

        # Notify the recipient that a request was sent.
        create_nc_notification(
            cur,
            recipient_id,
            "friend_request",
            "New friend request",
            f"{actor_name} sent you a friend request.",
            actor_user_id=viewer_id,
            target_url=url_for(
                "nc_profile_details",
                username=actor["username"],
            ),
        )

        db.commit()

        flash("Friend request sent.", "success")
        return _nc_friend_redirect(profile_username)

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to send friend request from %s to %s",
            viewer_id,
            recipient_id,
        )
        flash("Could not send the friend request. Please try again.", "error")
        return _nc_friend_redirect(profile_username)

    finally:
        cur.close()


@app.post("/nc/friends/accept/<int:requester_id>")
def nc_accept_friend_request(requester_id):
    """Accept an incoming pending friend request."""

    viewer_id = session.get("user_id")

    if viewer_id is None:
        return redirect(url_for("login"))

    viewer_id = session.get("user_id")

    if viewer_id == requester_id:
        return redirect(url_for("nodigocircles_home_feed"))

    db = get_db()
    cur = db.cursor()
    profile_username = None

    try:
        _nc_friend_lock_pair(cur, viewer_id, requester_id)

        requester = _nc_friend_get_user(cur, requester_id)

        if requester is None:
            db.rollback()
            flash("That member could not be found.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

        profile_username = requester["username"]

        cur.execute(
            """
            SELECT id
            FROM public.nc_friendships
            WHERE requester_id = %s
            AND recipient_id = %s
            AND status = 'pending'
            FOR UPDATE
            """,
            (requester_id, viewer_id),
        )

        friendship = cur.fetchone()

        if friendship is None:
            db.rollback()
            flash("This friend request is no longer available.", "info")
            return _nc_friend_redirect(profile_username)

        cur.execute(
            """
            UPDATE public.nc_friendships
            SET status = 'accepted',
                updated_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (friendship["id"],),
        )

        actor = _nc_friend_get_user(cur, viewer_id)

        actor_name = (
            (actor or {}).get("display_name")
            or (actor or {}).get("username")
            or "A member"
        )

        create_nc_notification(
            cur,
            requester_id,
            "friend_accepted",
            "Friend request accepted",
            f"{actor_name} accepted your friend request.",
            actor_user_id=viewer_id,
            target_url=url_for(
                "nc_profile_details",
                username=actor["username"],
            ),
        )

        db.commit()

        flash("Friend request accepted. You are now friends.", "success")
        return _nc_friend_redirect(profile_username)

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to accept friend request from %s",
            requester_id,
        )
        flash("Could not accept the friend request.", "error")
        return _nc_friend_redirect(profile_username)

    finally:
        cur.close()


@app.post("/nc/friends/decline/<int:requester_id>")
def nc_decline_friend_request(requester_id):
    """Decline an incoming pending friend request."""

    viewer_id = session.get("user_id")

    if viewer_id is None:
        return redirect(url_for("login"))

    viewer_id = session.get("user_id")

    db = get_db()
    cur = db.cursor()
    profile_username = None

    try:
        _nc_friend_lock_pair(cur, viewer_id, requester_id)

        requester = _nc_friend_get_user(cur, requester_id)

        if requester:
            profile_username = requester["username"]

        cur.execute(
            """
            DELETE FROM public.nc_friendships
            WHERE requester_id = %s
            AND recipient_id = %s
            AND status = 'pending'
            """,
            (requester_id, viewer_id),
        )

        was_deleted = cur.rowcount > 0

        db.commit()

        if was_deleted:
            flash("Friend request declined.", "success")
        else:
            flash("This friend request is no longer available.", "info")

        return _nc_friend_redirect(profile_username)

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to decline friend request from %s",
            requester_id,
        )
        flash("Could not decline the friend request.", "error")
        return _nc_friend_redirect(profile_username)

    finally:
        cur.close()


@app.post("/nc/friends/cancel/<int:recipient_id>")
def nc_cancel_friend_request(recipient_id):
    """Cancel an outgoing pending friend request."""

    viewer_id = session.get("user_id")

    if viewer_id is None:
        return redirect(url_for("login"))

    viewer_id = session.get("user_id")

    db = get_db()
    cur = db.cursor()
    profile_username = None

    try:
        _nc_friend_lock_pair(cur, viewer_id, recipient_id)

        recipient = _nc_friend_get_user(cur, recipient_id)

        if recipient:
            profile_username = recipient["username"]

        cur.execute(
            """
            DELETE FROM public.nc_friendships
            WHERE requester_id = %s
            AND recipient_id = %s
            AND status = 'pending'
            """,
            (viewer_id, recipient_id),
        )

        was_deleted = cur.rowcount > 0

        db.commit()

        if was_deleted:
            flash("Friend request cancelled.", "success")
        else:
            flash("There is no pending request to cancel.", "info")

        return _nc_friend_redirect(profile_username)

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to cancel friend request to %s",
            recipient_id,
        )
        flash("Could not cancel the friend request.", "error")
        return _nc_friend_redirect(profile_username)

    finally:
        cur.close()


@app.post("/nc/friends/remove/<int:friend_id>")
def nc_unfriend(friend_id):
    """Remove an accepted friendship in either direction."""

    viewer_id = session.get("user_id")

    if viewer_id is None:
        return redirect(url_for("login"))

    viewer_id = session.get("user_id")

    if viewer_id == friend_id:
        return redirect(url_for("nodigocircles_home_feed"))

    db = get_db()
    cur = db.cursor()
    profile_username = None

    try:
        _nc_friend_lock_pair(cur, viewer_id, friend_id)

        friend = _nc_friend_get_user(cur, friend_id)

        if friend is None:
            db.rollback()
            flash("That member could not be found.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

        profile_username = friend["username"]

        cur.execute(
            """
            DELETE FROM public.nc_friendships
            WHERE status = 'accepted'
            AND (
                    (requester_id = %s AND recipient_id = %s)
                OR (requester_id = %s AND recipient_id = %s)
            )
            """,
            (viewer_id, friend_id, friend_id, viewer_id),
        )

        was_deleted = cur.rowcount > 0

        db.commit()

        if was_deleted:
            flash("This member has been removed from your friends.", "success")
        else:
            flash("You are not currently friends with this member.", "info")

        return _nc_friend_redirect(profile_username)

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to remove friendship between %s and %s",
            viewer_id,
            friend_id,
        )
        flash("Could not remove this friend.", "error")
        return _nc_friend_redirect(profile_username)

    finally:
        cur.close()


# Date Added: Nov 16, 2026


@app.get("/nc/friends", defaults={"username": None})
@app.get("/nc/friends/<string:username>")
def nc_friends_directory(username):
    """Display an authorized member's accepted friends with search and pagination."""

    viewer_id = session.get("user_id")

    if viewer_id is None:
        return redirect(url_for("login"))

    viewer_id = int(viewer_id)

    page_size = 20

    try:
        page = max(1, int(request.args.get("page", 1)))
    except (TypeError, ValueError):
        page = 1

    search_query = (request.args.get("q") or "").strip()[:80]
    search_pattern = f"%{search_query}%"

    db = get_db()
    cur = db.cursor()

    try:
        # Resolve the directory owner's username.
        if not username:
            cur.execute(
                """
                SELECT username
                FROM public.users
                WHERE id = %s
                """,
                (viewer_id,),
            )
            viewer = cur.fetchone()

            if viewer is None:
                session.clear()
                return redirect(url_for("login"))

            username = viewer["username"]

        # Retrieve the profile owner.
        cur.execute(
            """
            SELECT
                id,
                username,
                COALESCE(
                    NULLIF(BTRIM(display_name), ''),
                    username
                ) AS display_name
            FROM public.users
            WHERE username = %s
            """,
            (username,),
        )

        profile_user = cur.fetchone()

        if profile_user is None:
            flash("This member could not be found.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

        profile_id = int(profile_user["id"])
        is_own_directory = profile_id == viewer_id

        # Respect the profile owner's privacy setting.
        cur.execute(
            """
            SELECT COALESCE(profile_private, FALSE) AS profile_private
            FROM public.nc_user_settings
            WHERE user_id = %s
            """,
            (profile_id,),
        )

        privacy_row = cur.fetchone()
        profile_private = bool(privacy_row["profile_private"]) if privacy_row else False

        # A private profile's friends list is visible only to
        # the owner or an accepted friend.
        if profile_private and not is_own_directory:
            cur.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM public.nc_friendships
                    WHERE status = 'accepted'
                    AND (
                        (requester_id = %s AND recipient_id = %s)
                        OR
                        (requester_id = %s AND recipient_id = %s)
                    )
                ) AS is_friend
                """,
                (viewer_id, profile_id, profile_id, viewer_id),
            )

            friendship_access = cur.fetchone()

            if not friendship_access or not friendship_access["is_friend"]:
                return redirect(
                    url_for(
                        "nc_profile_details",
                        username=profile_user["username"],
                    )
                )

        # Count matching accepted friends.
        cur.execute(
            """
            WITH accepted_friends AS (
                SELECT
                    CASE
                        WHEN f.requester_id = %s
                        THEN f.recipient_id
                        ELSE f.requester_id
                    END AS friend_id,
                    MAX(f.updated_at) AS connected_at
                FROM public.nc_friendships AS f
                WHERE f.status = 'accepted'
                AND (
                    f.requester_id = %s
                    OR f.recipient_id = %s
                )
                GROUP BY 1
            )
            SELECT COUNT(*)::integer AS total
            FROM accepted_friends AS af
            JOIN public.users AS u
                ON u.id = af.friend_id
            WHERE
                u.username ILIKE %s
                OR COALESCE(
                    NULLIF(BTRIM(u.display_name), ''),
                    u.username
                ) ILIKE %s
            """,
            (
                profile_id,
                profile_id,
                profile_id,
                search_pattern,
                search_pattern,
            ),
        )

        count_row = cur.fetchone()
        total_friends = int(count_row["total"] or 0)

        total_pages = max(
            1,
            (total_friends + page_size - 1) // page_size,
        )

        page = min(page, total_pages)
        offset = (page - 1) * page_size

        # Retrieve only the current page of friends.
        cur.execute(
            """
            WITH accepted_friends AS (
                SELECT
                    CASE
                        WHEN f.requester_id = %s
                        THEN f.recipient_id
                        ELSE f.requester_id
                    END AS friend_id,
                    MAX(f.updated_at) AS connected_at
                FROM public.nc_friendships AS f
                WHERE f.status = 'accepted'
                AND (
                    f.requester_id = %s
                    OR f.recipient_id = %s
                )
                GROUP BY 1
            )
            SELECT
                u.id,
                u.username,
                COALESCE(
                    NULLIF(BTRIM(u.display_name), ''),
                    u.username
                ) AS display_name,
                af.connected_at,
                EXISTS (
                    SELECT 1
                    FROM public.nc_user_presence AS p
                    WHERE p.user_id = u.id
                    AND p.last_seen >=
                        CURRENT_TIMESTAMP - INTERVAL '90 seconds'
                ) AS is_online
            FROM accepted_friends AS af
            JOIN public.users AS u
                ON u.id = af.friend_id
            WHERE
                u.username ILIKE %s
                OR COALESCE(
                    NULLIF(BTRIM(u.display_name), ''),
                    u.username
                ) ILIKE %s
            ORDER BY
                af.connected_at DESC NULLS LAST,
                LOWER(
                    COALESCE(
                        NULLIF(BTRIM(u.display_name), ''),
                        u.username
                    )
                ),
                LOWER(u.username)
            LIMIT %s OFFSET %s
            """,
            (
                profile_id,
                profile_id,
                profile_id,
                search_pattern,
                search_pattern,
                page_size,
                offset,
            ),
        )

        friend_rows = cur.fetchall()

        # Prepare display data.
        friends = []

        for friend in friend_rows:
            friend_name = friend["display_name"] or friend["username"]

            name_parts = friend_name.split()

            initials = (
                "".join(part[0] for part in name_parts[:2]).upper()
                or friend["username"][:2].upper()
            )

            friends.append(
                {
                    "id": friend["id"],
                    "username": friend["username"],
                    "display_name": friend_name,
                    "initials": initials,
                    "is_online": bool(friend["is_online"]),
                    "connected_at": friend["connected_at"],
                }
            )

        start_item = offset + 1 if friends else 0
        end_item = offset + len(friends)

        return render_template(
            "nc/friends.html",
            profile_user=profile_user,
            friends=friends,
            total_friends=total_friends,
            search_query=search_query,
            page=page,
            total_pages=total_pages,
            start_item=start_item,
            end_item=end_item,
            active_page="friends",
            is_own_directory=is_own_directory,
        )

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to load Friends Directory for %s",
            username,
        )
        flash("Unable to load the Friends Directory.", "error")
        return redirect(url_for("nodigocircles_home_feed"))

    finally:
        cur.close()


# End of Friend System Feature (Date Added: Nov 16, 2026)

# Feature Search Version 0.1 (Oct 28, 2026)


@app.get("/nc/search")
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
            (
                name
                for name in ("title", "name", "project_name")
                if name in project_columns
            ),
            None,
        )
        description_col = next(
            (
                name
                for name in ("description", "summary", "content")
                if name in project_columns
            ),
            None,
        )

        if "id" in project_columns and "user_id" in project_columns and title_col:
            project_search_available = True
            title_sql = f'p."{title_col}"::text'
            description_sql = (
                f'p."{description_col}"::text' if description_col else "''::text"
            )
            created_sql = (
                "p.created_at"
                if "created_at" in project_columns
                else "NULL::timestamptz"
            )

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


# End of Feature Search Version 0.1 (Oct 28, 2026)

# Social Media Home page functions
# file Validation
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


# Removing Moment file
def _nc_remove_moment_file(relative_path):
    """Delete a stored story image only if it stays inside the story upload folder."""
    if not relative_path or not app.static_folder:
        return
    upload_root = os.path.realpath(
        os.path.join(app.static_folder, "uploads", "nc_moments")
    )
    target = os.path.realpath(os.path.join(app.static_folder, relative_path))
    try:
        if os.path.commonpath([upload_root, target]) == upload_root and os.path.isfile(
            target
        ):
            os.remove(target)
    except (OSError, ValueError):
        app.logger.warning(
            "Unable to remove expired Nodigo moment image: %s", relative_path
        )


# Media Post Feature (Date Added: Nov 15, 2026)
def _nc_validate_post_media_bytes(extension, data):
    """Validate uploaded post media using its file signature."""

    # Images use the existing Moments image validation.
    if extension in NC_POST_IMAGE_EXTENSIONS:
        return _nc_validate_image_bytes(extension, data)

    # MP4 and MOV files normally contain an ISO Base Media File Type Box.
    if extension in {".mp4", ".mov"}:
        return len(data) >= 12 and data[4:8] == b"ftyp"

    # WebM files use the EBML signature.
    if extension == ".webm":
        return data.startswith(b"\x1a\x45\xdf\xa3")

    # Music: MP3 (ID3 tag or frame sync), M4A (ftyp box), OGG, WAV.
    if extension == ".mp3":
        return data.startswith(b"ID3") or (
            len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0
        )
    if extension == ".m4a":
        return len(data) >= 12 and data[4:8] == b"ftyp"
    if extension == ".ogg":
        return data.startswith(b"OggS")
    if extension == ".wav":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"

    return False


def _nc_remove_post_file(relative_path):
    """Remove a post upload only if it is inside the post upload folder."""

    if not relative_path or not app.static_folder:
        return

    upload_root = os.path.realpath(
        os.path.join(app.static_folder, "uploads", "nc_posts")
    )

    target = os.path.realpath(os.path.join(app.static_folder, relative_path))

    try:
        if os.path.commonpath([upload_root, target]) == upload_root and os.path.isfile(
            target
        ):
            os.remove(target)

    except (OSError, ValueError):
        app.logger.warning("Unable to remove Nodigo post media: %s", relative_path)


# ---- Multi-photo / music posts -------------------------------------------------
def _nc_save_post_upload(upload, allowed_extensions, max_bytes, too_big_message):
    """Validate and store one uploaded post file.

    Returns (relative_path, extension, error_message). error_message is None on success.
    """
    extension = os.path.splitext(upload.filename or "")[1].lower()

    if extension not in allowed_extensions:
        return None, extension, "Unsupported file type: " + (extension or "unknown")

    data = upload.stream.read(max_bytes + 1)

    if len(data) > max_bytes:
        return None, extension, too_big_message

    if not _nc_validate_post_media_bytes(extension, data):
        return (
            None,
            extension,
            "A file is invalid or does not match its file extension.",
        )

    upload_dir = os.path.join(app.static_folder, "uploads", "nc_posts")
    os.makedirs(upload_dir, exist_ok=True)

    absolute_path = os.path.join(upload_dir, f"{uuid.uuid4().hex}{extension}")

    with open(absolute_path, "wb") as media_file:
        media_file.write(data)

    relative_path = os.path.relpath(absolute_path, app.static_folder)
    return relative_path.replace(os.sep, "/"), extension, None


def nc_attach_post_media(cur, posts):
    """Add post["media_items"] (photos/video, in order) and post["music"] to each post.

    Older posts that only have nc_posts.media_path / media_type are handled too.
    """
    posts = [p for p in (posts or []) if p is not None]
    if not posts:
        return

    def _post_id(p):
        return p.get("post_id") or p.get("id")

    ids = sorted({_post_id(p) for p in posts if _post_id(p)})
    by_post = {}

    if ids:
        try:
            cur.execute(
                """
                SELECT post_id, media_path, media_type, title
                FROM public.nc_post_media
                WHERE post_id = ANY(%s)
                ORDER BY post_id, position, id
                """,
                (ids,),
            )
            for row in cur.fetchall():
                by_post.setdefault(row["post_id"], []).append(row)
        except Exception:
            # The nc_post_media table has not been created yet: fall back to legacy media.
            cur.connection.rollback()
            app.logger.warning("nc_post_media is missing. Run nc_post_media.sql")

    for p in posts:
        rows = by_post.get(_post_id(p), [])
        items = [
            {"media_path": r["media_path"], "media_type": r["media_type"]}
            for r in rows
            if r["media_type"] in ("image", "video")
        ]
        music = next((r for r in rows if r["media_type"] == "audio"), None)

        if not items and p.get("media_path") and p.get("media_type"):
            items = [{"media_path": p["media_path"], "media_type": p["media_type"]}]

        p["media_items"] = items
        p["music"] = (
            {"media_path": music["media_path"], "title": music["title"] or "Music"}
            if music
            else None
        )


# End

# Nodigo Homefeed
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

        # separating the username
        username = current_user["username"]

        if current_user is None:
            session.clear()
            return redirect(url_for("login"))

        display_name = (
            current_user.get("display_name") or current_user["username"]
        ).strip()

        name_parts = display_name.split()

        avatar_initials = (
            name_parts[0][0].upper()
            if name_parts
            else current_user["username"][0].upper()
        )

        # New Feature create and post with Media feature (Update Date: Nov 15, 2026)
        if request.method == "POST":
            content = request.form.get("content", "").strip()
            post_type = request.form.get("post_type", "update").strip().lower()

            # Several photos (or one video) plus an optional song.
            uploads = [
                f for f in request.files.getlist("post_media") if f and f.filename
            ]
            music_upload = request.files.get("post_music")
            if music_upload is not None and not music_upload.filename:
                music_upload = None
            music_title = request.form.get("music_title", "").strip()[:120]
            has_upload = bool(uploads)

            allowed_types = {"update", "project", "question"}

            # Allow text-only, media-only, or text + media posts.
            if not content and not has_upload:
                flash(
                    "Write something or attach a photo/video before posting.", "error"
                )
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

            media_path = None  # first photo / the video: kept for older pages
            media_type = None
            saved_media = []  # every stored file: {"path", "type", "title"}

            def _nc_cleanup_new_files():
                for item in saved_media:
                    _nc_remove_post_file(item["path"])

            def _nc_reject(message):
                _nc_cleanup_new_files()
                flash(message, "error")
                return redirect(url_for("nodigocircles_home_feed"))

            if has_upload:
                videos = [
                    f
                    for f in uploads
                    if os.path.splitext(f.filename)[1].lower()
                    in NC_POST_VIDEO_EXTENSIONS
                ]

                if videos and len(uploads) > 1:
                    return _nc_reject("Add either one video or several photos, not both.")

                if len(uploads) > NC_POST_MAX_PHOTOS:
                    return _nc_reject(
                        f"You can add up to {NC_POST_MAX_PHOTOS} photos per post."
                    )

                for index, upload in enumerate(uploads):
                    is_video = bool(videos)
                    stored_path, _ext, error = _nc_save_post_upload(
                        upload,
                        NC_POST_VIDEO_EXTENSIONS if is_video else NC_POST_IMAGE_EXTENSIONS,
                        NC_POST_MEDIA_MAX_BYTES if is_video else NC_POST_IMAGE_MAX_BYTES,
                        "Videos must be 50 MB or smaller."
                        if is_video
                        else "Each photo must be 15 MB or smaller.",
                    )
                    if error:
                        return _nc_reject(error)

                    saved_media.append(
                        {
                            "path": stored_path,
                            "type": "video" if is_video else "image",
                            "title": None,
                        }
                    )

                media_path = saved_media[0]["path"]
                media_type = saved_media[0]["type"]

            if music_upload is not None:
                if not has_upload or media_type != "image":
                    return _nc_reject("Music can only be added to a post with photos.")

                stored_path, music_ext, error = _nc_save_post_upload(
                    music_upload,
                    NC_POST_AUDIO_EXTENSIONS,
                    NC_POST_AUDIO_MAX_BYTES,
                    "Music must be 15 MB or smaller.",
                )
                if error:
                    return _nc_reject(error)

                saved_media.append(
                    {
                        "path": stored_path,
                        "type": "audio",
                        "title": music_title
                        or os.path.splitext(music_upload.filename)[0][:120]
                        or "Music",
                    }
                )

            # Save the post and its optional media information.
            try:
                cur.execute(
                    """
                    INSERT INTO public.nc_posts
                        (
                            user_id,
                            content,
                            post_type,
                            media_path,
                            media_type
                        )
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        user_id,
                        content,
                        post_type,
                        media_path,
                        media_type,
                    ),
                )

                saved_post = cur.fetchone()

                if saved_post is None:
                    raise RuntimeError(
                        "Post creation failed: PostgreSQL returned no post ID."
                    )

                # Every photo / the video / the song gets its own row, in order.
                for position, item in enumerate(saved_media):
                    cur.execute(
                        """
                        INSERT INTO public.nc_post_media
                            (post_id, media_path, media_type, title, position)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (
                            saved_post["id"],
                            item["path"],
                            item["type"],
                            item["title"],
                            position,
                        ),
                    )

                db.commit()

            except Exception:
                db.rollback()

                # If saving the post fails, remove every uploaded file too.
                for item in saved_media:
                    _nc_remove_post_file(item["path"])

                raise

            app.logger.info(
                "Nodigo post saved: post_id=%s, user_id=%s, type=%s, media=%s",
                saved_post["id"],
                user_id,
                post_type,
                media_type or "none",
            )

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
                friendship_table_exists = bool(cur.fetchone()["has_friendships"])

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
                                f"{display_name} published a new " f"{post_type}."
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
                p.media_path,
                p.media_type,
                p.created_at AS feed_created_at,
                p.edited_at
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
                    p.media_path,
                    p.media_type,
                    s.created_at AS feed_created_at,
                    p.edited_at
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
                f.media_path,
                f.media_type,
                f.feed_created_at AS created_at,
                f.edited_at,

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
                (
                    SELECT COUNT(*)::integer
                    FROM public.nc_post_comments AS total_comments
                    WHERE total_comments.post_id = f.post_id
                ) AS comment_count,

                (
                    SELECT COUNT(*)::integer
                    FROM public.nc_post_kudos AS k
                    WHERE k.post_id = f.post_id
                ) AS kudos_count,

                EXISTS (
                    SELECT 1
                    FROM public.nc_post_kudos AS k
                    WHERE k.post_id = f.post_id
                    AND k.user_id = %s
                ) AS kudos_by_me,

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
            (user_id, user_id),
        )

        posts = cur.fetchall()
        nc_attach_post_media(cur, posts)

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
        
        # GROUP ACTIVE MOMENTS BY MEMBER
        # One story tile per member, with all their moments inside.
        moment_groups_by_user = {}

        for moment in moments:
            moment_user_id = moment["user_id"]

            if moment_user_id not in moment_groups_by_user:
                moment_groups_by_user[moment_user_id] = {
                    "user_id": moment_user_id,
                    "display_name": moment["display_name"],
                    "username": moment["username"],
                    "moments": [],
                }

            moment_groups_by_user[moment_user_id]["moments"].append(moment)

        # Keep member groups ordered by their newest moment.
        moment_groups = list(moment_groups_by_user.values())

        # The SQL returns newest first. Reverse each member's moments
        # so their stories play oldest to newest.
        for group in moment_groups:
            group["moments"].reverse()
            
        # Additonal feature Notification (Oct 29,2026)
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
        # End of Additonal feature Notification (Oct 29,2026)

        # profile Identity for Homefeed (Date Added: Nov 18, 2026)

        cur.execute(
            """
                    SELECT id, username, display_name
                    FROM public.users
                    WHERE username = %s
                    """,
            (username,),
        )
        profile_user = cur.fetchone()

        # Render the Homepage  v1.0(Oct 24, 2026)
        return render_template(
            "nc/home.html",
            display_name=display_name,
            # username=username,
            avatar_initials=avatar_initials,
            posts=posts,
            moments=moments,
            current_user_id=user_id,
            # Additional feature calling (Oct 29, 2026)
            recent_notifications=recent_notifications,
            notification_unread_count=notification_unread_count,
            moment_groups=moment_groups,
            profile_user=profile_user,
        )

    except Exception:
        db.rollback()
        app.logger.exception("Failed to load or update the Nodigo Circles home feed")
        raise

    finally:
        cur.close()



# Nodigo Moment Function
@app.post("/nc/moments")
def nc_create_moment():
    user_id = session.get("user_id")

    if user_id is None:
        return redirect(url_for("login"))

    content = (request.form.get("content") or "").strip()
    emoji = request.form.get("emoji", "✦")
    background_theme = request.form.get("background_theme", "plum")

    # The HTML form uses name="image".
    upload = request.files.get("image")
    has_upload = bool(upload and upload.filename.strip())

    # Require either text or an image.
    if not content and not has_upload:
        flash("Please write something or attach a photo first.", "error")
        return redirect(url_for("nodigocircles_home_feed"))

    # Validate Moment settings.
    if emoji not in NC_MOMENT_EMOJIS:
        emoji = "✦"

    if background_theme not in NC_MOMENT_THEMES:
        background_theme = "plum"

    if len(content) > 500:
        flash("A moment must be 500 characters or fewer.", "error")
        return redirect(url_for("nodigocircles_home_feed"))

    image_path = None
    absolute_image_path = None

    # Process optional image upload.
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
            flash(
                "The uploaded file does not look like a valid supported image.",
                "error"
            )
            return redirect(url_for("nodigocircles_home_feed"))

        upload_dir = os.path.join(
            app.static_folder,
            "uploads",
            "nc_moments"
        )
        os.makedirs(upload_dir, exist_ok=True)

        safe_name = f"{uuid.uuid4().hex}{extension}"
        absolute_image_path = os.path.join(upload_dir, safe_name)

        relative_path = os.path.relpath(
            absolute_image_path,
            app.static_folder
        )
        image_path = relative_path.replace(os.sep, "/")

        try:
            with open(absolute_image_path, "wb") as image_file:
                image_file.write(image_bytes)

        except OSError:
            app.logger.exception("Failed to save Nodigo Moment image")
            flash("We couldn't save your Moment photo. Please try again.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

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
            (
                user_id,
                content or None,
                emoji,
                image_path,
                background_theme
            ),
        )

        saved_moment = cur.fetchone()

        if saved_moment is None:
            raise RuntimeError(
                "Moment creation failed: PostgreSQL returned no moment ID."
            )

        db.commit()

        app.logger.info(
            "Nodigo Moment saved: moment_id=%s, user_id=%s, image=%s",
            saved_moment["id"],
            user_id,
            image_path or "none"
        )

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
@app.post("/nc/posts/<int:post_id>/share")
def nc_share_post(post_id):
    user_id = session.get("user_id")

    if user_id is None:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()

    try:
        # 1. Verify that the original post exists.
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

        original_author_id = original_post["user_id"]

        # 2. Prevent sharing your own post.
        if original_author_id == user_id:
            flash(
                "That's your own post—you don't need to pass it on.",
                "info",
            )
            return redirect(url_for("nodigocircles_home_feed"))

        # 3. Insert the share.
        # Requires a UNIQUE constraint on (user_id, post_id).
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
            db.commit()
            flash("You've already passed on this post.", "info")
            return redirect(url_for("nodigocircles_home_feed"))

        # 4. Commit the share independently.
        # A notification error must not undo a successful share.
        db.commit()

        app.logger.info(
            "Nodigo post shared: post_id=%s, sharer_id=%s, share_id=%s",
            post_id,
            user_id,
            share["id"],
        )

        # 5. Check the original author's notification preference.
        try:
            cur.execute(
                """
                SELECT notify_post_shares
                FROM public.nc_user_settings
                WHERE user_id = %s
                """,
                (original_author_id,),
            )

            recipient_settings = cur.fetchone()

            # Preserve the application's default when no settings row exists.
            allow_share_notification = (
                recipient_settings["notify_post_shares"]
                if recipient_settings
                else NC_SETTINGS_DEFAULTS["notify_post_shares"]
            )

            if allow_share_notification:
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

                create_nc_notification(
                    cur,
                    recipient_user_id=original_author_id,
                    actor_user_id=user_id,
                    notification_type="post_shared",
                    title="Your post was shared",
                    message=f"{actor_name} shared one of your posts.",
                    target_url=url_for(
                        "nc_post_detail",
                        post_id=post_id,
                    ),
                )

                db.commit()

        except Exception:
            # Roll back only the notification transaction.
            # The share itself was already committed above.
            db.rollback()

            app.logger.exception(
                "Share saved, but notification failed: "
                "post_id=%s, recipient_id=%s",
                post_id,
                original_author_id,
            )

        flash("Post passed on successfully!", "success")
        return redirect(url_for("nodigocircles_home_feed"))

    except Exception:
        db.rollback()

        app.logger.exception(
            "Failed to pass on Nodigo post %s for user %s",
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


# Edit post Feature (Date Added: Nov 15, 2026)
# Edited Date: Nov 25, 2026
@app.route("/nc/posts/<int:post_id>/edit", methods=["POST"])
def nc_edit_post(post_id):
    user_id = session.get("user_id")

    if user_id is None:
        return redirect(url_for("login"))

    # Identify which page submitted the edit.
    source = (request.form.get("source") or "home").strip().lower()
    profile_username = (request.form.get("profile_username") or "").strip()

    if source not in {"home", "profile"}:
        source = "home"

    def return_to_source():
        if source == "profile" and profile_username:
            return redirect(url_for("nc_profile_details", username=profile_username))

        return redirect(url_for("nodigocircles_home_feed"))

    db = get_db()
    cur = db.cursor()

    try:
        # Verify ownership and retrieve the existing post.
        cur.execute(
            """
            SELECT
                id,
                user_id,
                content,
                post_type,
                media_path
            FROM public.nc_posts
            WHERE id = %s
            FOR UPDATE
            """,
            (post_id,),
        )

        post = cur.fetchone()

        if post is None:
            db.rollback()
            flash("This post is no longer available.", "error")
            return return_to_source()

        if post["user_id"] != user_id:
            db.rollback()
            flash("You are not allowed to edit this post.", "error")
            return return_to_source()

        content = request.form.get("content", "").strip()
        post_type = request.form.get("post_type", "update").strip().lower()

        allowed_types = {"update", "project", "question"}

        if not content and not post.get("media_path"):
            db.rollback()
            flash(
                "Your post must contain text or an attached photo/video.",
                "error",
            )
            return return_to_source()

        if len(content) > 1600:
            db.rollback()
            flash(
                "Your post must be 1,600 characters or fewer.",
                "error",
            )
            return return_to_source()

        if post_type not in allowed_types:
            db.rollback()
            flash("Please select a valid post type.", "error")
            return return_to_source()

        # Update the caption and post type.
        # Existing media_path and media_type remain untouched.
        cur.execute(
            """
            UPDATE public.nc_posts
            SET
                content = %s,
                post_type = %s,
                edited_at = CURRENT_TIMESTAMP
            WHERE id = %s
            AND user_id = %s
            RETURNING id
            """,
            (content, post_type, post_id, user_id),
        )

        updated_post = cur.fetchone()

        if updated_post is None:
            db.rollback()
            flash("The post could not be updated.", "error")
            return return_to_source()

        db.commit()

        app.logger.info(
            "Nodigo post edited: post_id=%s, user_id=%s, source=%s",
            post_id,
            user_id,
            source,
        )

        flash("Your post has been updated successfully!", "success")
        return return_to_source()

    except Exception:
        db.rollback()

        app.logger.exception(
            "Failed to edit Nodigo post %s for user %s",
            post_id,
            user_id,
        )

        flash(
            "We couldn't update your post. Please try again.",
            "error",
        )

        return return_to_source()

    finally:
        cur.close()


# End

# Delete post feature (Date Added: Nov 15, 2026)
@app.route("/nc/posts/<int:post_id>/delete", methods=["POST"])
def nc_delete_post(post_id):
    user_id = session.get("user_id")

    if user_id is None:
        return redirect(url_for("login"))

    db = get_db()
    cur = db.cursor()

    media_path = None

    try:
        # Verify ownership and lock the original post.
        cur.execute(
            """
            SELECT id, user_id, media_path
            FROM public.nc_posts
            WHERE id = %s
            FOR UPDATE
            """,
            (post_id,),
        )

        post = cur.fetchone()

        if post is None:
            db.rollback()
            flash("This post is no longer available.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

        if post["user_id"] != user_id:
            db.rollback()
            flash("You are not allowed to delete this post.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

        media_path = post.get("media_path")

        # Every other file of this post (extra photos, song) is removed too.
        extra_media_paths = []
        try:
            cur.execute(
                "SELECT media_path FROM public.nc_post_media WHERE post_id = %s",
                (post_id,),
            )
            extra_media_paths = [r["media_path"] for r in cur.fetchall()]
        except Exception:
            db.rollback()
            extra_media_paths = []
            # Re-lock the post after the rollback above.
            cur.execute(
                "SELECT id FROM public.nc_posts WHERE id = %s FOR UPDATE",
                (post_id,),
            )

        # Remove repost/share records referencing this original post.
        cur.execute(
            """
            DELETE FROM public.nc_post_shares
            WHERE post_id = %s
            """,
            (post_id,),
        )

        # Delete only the original post belonging to the logged-in user.
        cur.execute(
            """
            DELETE FROM public.nc_posts
            WHERE id = %s
            AND user_id = %s
            RETURNING id
            """,
            (post_id, user_id),
        )

        deleted_post = cur.fetchone()

        if deleted_post is None:
            db.rollback()
            flash("The post could not be deleted.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

        db.commit()

        # Remove the uploaded media only after the database deletion succeeds.
        for extra_path in extra_media_paths:
            if extra_path != media_path:
                _nc_remove_post_file(extra_path)

        if media_path:
            try:
                _nc_remove_post_file(media_path)
            except Exception:
                app.logger.exception(
                    "Post %s was deleted, but its media file could not be removed",
                    post_id,
                )

        app.logger.info(
            "Nodigo post deleted: post_id=%s, user_id=%s",
            post_id,
            user_id,
        )

        flash("Your post has been deleted successfully.", "success")
        return redirect(url_for("nodigocircles_home_feed"))

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to delete Nodigo post %s for user %s",
            post_id,
            user_id,
        )
        flash("We couldn't delete your post. Please try again.", "error")
        return redirect(url_for("nodigocircles_home_feed"))

    finally:
        cur.close()


# End

# Additional Feature Oct 29, 2026
# Open the actual post from a notification.
@app.get("/nc/posts/<int:post_id>")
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
                p.media_path,
                p.media_type,
                p.created_at,
                p.edited_at,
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
                (
                    SELECT COUNT(*)::integer
                    FROM public.nc_post_kudos k
                    WHERE k.post_id = p.id
                ) AS kudos_count,

                EXISTS (
                    SELECT 1
                    FROM public.nc_post_kudos k
                    WHERE k.post_id = p.id
                    AND k.user_id = %s
                ) AS kudos_by_me,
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
            (user_id, user_id, post_id),
        )

        post = cur.fetchone()

        if post is None:
            flash("That post could not be found.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

        nc_attach_post_media(cur, [post])

        return render_template(
            "nc/post_detail.html",
            post=post,
            current_user_id=user_id,
            active_page="home",
        )

    except Exception:
        db.rollback()
        app.logger.exception("Failed to open Nodigo post %s", post_id)
        raise

    finally:
        cur.close()

# Nodigo Circles Kudos Feature | Date Added: Dec 1, 2026

@app.post("/nc/posts/<int:post_id>/kudos")
def nc_toggle_post_kudos(post_id):
    """Give or remove Kudos from a post and broadcast the updated count."""

    user_id = session.get("user_id")

    if user_id is None:
        return jsonify({
            "success": False,
            "message": "Please log in to give Kudos."
        }), 401

    db = get_db()
    cur = db.cursor()

    try:
        # Lock the original post while processing this reaction.
        cur.execute(
            """
            SELECT
                p.id,
                p.user_id,
                COALESCE(
                    NULLIF(BTRIM(u.display_name), ''),
                    u.username
                ) AS author_name
            FROM public.nc_posts AS p
            JOIN public.users AS u
                ON u.id = p.user_id
            WHERE p.id = %s
            FOR UPDATE OF p
            """,
            (post_id,)
        )

        post = cur.fetchone()

        if post is None:
            return jsonify({
                "success": False,
                "message": "Post not found."
            }), 404

        # Check whether this member has already given Kudos.
        cur.execute(
            """
            SELECT 1
            FROM public.nc_post_kudos
            WHERE post_id = %s
              AND user_id = %s
            """,
            (post_id, user_id)
        )

        existing_kudos = cur.fetchone()

        if existing_kudos:
            cur.execute(
                """
                DELETE FROM public.nc_post_kudos
                WHERE post_id = %s
                  AND user_id = %s
                """,
                (post_id, user_id)
            )

            kudos_active = False

        else:
            cur.execute(
                """
                INSERT INTO public.nc_post_kudos
                    (post_id, user_id)
                VALUES (%s, %s)
                ON CONFLICT (post_id, user_id) DO NOTHING
                """,
                (post_id, user_id)
            )

            kudos_active = cur.rowcount == 1

            # Notify the original post author.
            if kudos_active:
                actor_name = (
                    session.get("display_name")
                    or session.get("username")
                    or "Someone"
                )

                create_nc_notification(
                    cur,
                    recipient_user_id=post["user_id"],
                    actor_user_id=user_id,
                    notification_type="post_kudos",
                    title="Someone gave your post Kudos",
                    message=f"{actor_name} gave your post Kudos.",
                    target_url=url_for(
                        "nc_post_detail",
                        post_id=post_id
                    )
                )

        # Get the updated Kudos count.
        cur.execute(
            """
            SELECT COUNT(*)::integer AS kudos_count
            FROM public.nc_post_kudos
            WHERE post_id = %s
            """,
            (post_id,)
        )

        count_row = cur.fetchone()
        kudos_count = count_row["kudos_count"] if count_row else 0

        # Save the database transaction first.
        db.commit()

    except Exception:
        db.rollback()

        app.logger.exception(
            "Failed to toggle Kudos for post %s by user %s",
            post_id,
            user_id
        )

        return jsonify({
            "success": False,
            "message": "Unable to update Kudos. Please try again."
        }), 500

    finally:
        cur.close()

    # Broadcast only after the database commit succeeds.
    # socketio must be your existing Flask-SocketIO instance.
    try:
        socketio.emit(
            "nc_kudos_updated",
            {
                "post_id": post_id,
                "kudos_count": kudos_count
            }
        )
    except Exception:
        # The Kudos transaction has already committed.
        # Do not report the database operation as failed.
        app.logger.exception(
            "Failed to broadcast Kudos update for post %s",
            post_id
        )

    return jsonify({
        "success": True,
        "active": kudos_active,
        "kudos_count": kudos_count,
        "message": (
            "Kudos added."
            if kudos_active
            else "Kudos removed."
        )
    })
# Nodigo Circles Saved Posts Feature (Date Added: Nov 18, 2026)


@app.post("/nc/posts/<int:post_id>/save")
def nc_save_post(post_id):
    user_id = session.get("user_id")

    if user_id is None:
        return (
            jsonify({"success": False, "message": "Please log in to save posts."}),
            401,
        )

    db = get_db()
    cur = db.cursor()

    try:
        cur.execute("SELECT id FROM public.nc_posts WHERE id = %s", (post_id,))

        if cur.fetchone() is None:
            return jsonify({"success": False, "message": "Post not found."}), 404

        cur.execute(
            """
            INSERT INTO public.nc_saved_posts (user_id, post_id)
            SELECT %s, %s
            WHERE NOT EXISTS (
                SELECT 1
                FROM public.nc_saved_posts
                WHERE user_id = %s AND post_id = %s
            )
            """,
            (user_id, post_id, user_id, post_id),
        )

        db.commit()

        return jsonify(
            {"success": True, "saved": True, "message": "Post saved successfully."}
        )

    except Exception:
        db.rollback()
        app.logger.exception("Failed to save post")

        return jsonify({"success": False, "message": "Unable to save post."}), 500

    finally:
        cur.close()


# UNSAVE A POST
@app.delete("/nc/posts/<int:post_id>/save")
def nc_unsave_post(post_id):
    user_id = session.get("user_id")

    if user_id is None:
        return jsonify({"success": False, "message": "Please log in."}), 401

    db = get_db()
    cur = db.cursor()

    try:
        cur.execute(
            """
            DELETE FROM public.nc_saved_posts
            WHERE user_id = %s
              AND post_id = %s
            """,
            (user_id, user_id, post_id),
        )

        db.commit()

        return jsonify(
            {
                "success": True,
                "saved": False,
                "message": "Post removed from saved items.",
            }
        )

    except Exception:
        db.rollback()
        app.logger.exception("Failed to unsave post")

        return (
            jsonify({"success": False, "message": "Unable to remove saved post."}),
            500,
        )

    finally:
        cur.close()


# Feature Notification  (Oct 29, 2026)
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


def _nc_comment_to_json(comment):
    """Convert a database comment row into a JSON-safe dictionary."""
    created_at = comment.get("created_at")
    edited_at = comment.get("edited_at")

    return {
        "id": comment["id"],
        "post_id": comment["post_id"],
        "user_id": comment["user_id"],
        "parent_comment_id": comment.get("parent_comment_id"),
        "content": comment["content"],
        "display_name": comment["display_name"],
        "username": comment["username"],
        "profile_url": url_for(
            "nc_profile_details",
            username=comment["username"],
        ),
        "created_at": created_at.isoformat() if created_at else None,
        "edited_at": edited_at.isoformat() if edited_at else None,
        "is_edited": edited_at is not None,
    }


def _nc_get_comment_by_id(cur, comment_id):
    """Fetch one comment together with its author's profile information."""
    cur.execute(
        """
        SELECT
            c.id,
            c.post_id,
            c.user_id,
            c.parent_comment_id,
            c.content,
            c.created_at,
            c.edited_at,
            COALESCE(
                NULLIF(BTRIM(u.display_name), ''),
                u.username
            ) AS display_name,
            u.username
        FROM public.nc_post_comments c
        JOIN public.users u ON u.id = c.user_id
        WHERE c.id = %s
        """,
        (comment_id,),
    )

    return cur.fetchone()


# GET COMMENTS FOR A POST (Updated for Replies)
@app.get("/nc/posts/<int:post_id>/comments")
def nc_get_post_comments(post_id):
    user_id = session.get("user_id")

    if user_id is None:
        return jsonify({
            "success": False,
            "message": "Please log in to view comments.",
        }), 401

    # Paginate top-level comments. Replies belonging to each selected root
    # are fetched recursively so a thread is never split across pages.
    uses_pagination = "limit" in request.args or "offset" in request.args
    try:
        limit = int(request.args.get("limit", 6))
        offset = int(request.args.get("offset", 0))
    except (TypeError, ValueError):
        limit, offset = 6, 0

    limit = max(1, min(limit, 20))
    offset = max(0, offset)

    db = get_db()
    cur = db.cursor()

    try:
        cur.execute(
            """
            SELECT id
            FROM public.nc_posts
            WHERE id = %s
            """,
            (post_id,),
        )
        if cur.fetchone() is None:
            return jsonify({
                "success": False,
                "message": "This post could not be found.",
            }), 404

        cur.execute(
            """
            SELECT
                COUNT(*) AS total_count,
                COUNT(*) FILTER (WHERE parent_comment_id IS NULL) AS root_count
            FROM public.nc_post_comments
            WHERE post_id = %s
            """,
            (post_id,),
        )
        counts = cur.fetchone()
        total_count = int(counts["total_count"] or 0)
        root_count = int(counts["root_count"] or 0)

        # Preserve the old full-list response for any existing callers that
        # do not pass pagination parameters. The two updated templates pass
        # limit/offset and receive six root threads per request.
        if not uses_pagination:
            limit = max(root_count, 1)
            offset = 0

        cur.execute(
            """
            SELECT id
            FROM public.nc_post_comments
            WHERE post_id = %s
              AND parent_comment_id IS NULL
            ORDER BY created_at ASC, id ASC
            LIMIT %s OFFSET %s
            """,
            (post_id, limit, offset),
        )
        root_ids = [row["id"] for row in cur.fetchall()]

        comments = []
        if root_ids:
            cur.execute(
                """
                WITH RECURSIVE comment_tree AS (
                    SELECT c.id
                    FROM public.nc_post_comments c
                    WHERE c.post_id = %s
                      AND c.id = ANY(%s)

                    UNION ALL

                    SELECT child.id
                    FROM public.nc_post_comments child
                    JOIN comment_tree parent
                      ON child.parent_comment_id = parent.id
                    WHERE child.post_id = %s
                )
                SELECT
                    c.id,
                    c.post_id,
                    c.user_id,
                    c.parent_comment_id,
                    c.content,
                    c.created_at,
                    c.edited_at,
                    COALESCE(
                        NULLIF(BTRIM(u.display_name), ''),
                        u.username
                    ) AS display_name,
                    u.username
                FROM comment_tree tree
                JOIN public.nc_post_comments c ON c.id = tree.id
                JOIN public.users u ON u.id = c.user_id
                ORDER BY c.created_at ASC, c.id ASC
                """,
                (post_id, root_ids, post_id),
            )
            comments = [
                _nc_comment_to_json(row)
                for row in cur.fetchall()
            ]

        root_page_count = len(root_ids)
        has_more = offset + root_page_count < root_count

        return jsonify({
            "success": True,
            "comments": comments,
            "count": total_count,
            "root_count": root_count,
            "root_page_count": root_page_count,
            "has_more": has_more,
            "next_offset": offset + root_page_count,
            "current_user_id": user_id,
        }), 200

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to load comments for post %s",
            post_id,
        )
        return jsonify({
            "success": False,
            "message": "Unable to load comments right now.",
        }), 500

    finally:
        cur.close()


@app.post("/nc/posts/<int:post_id>/comments")
def nc_add_post_comment(post_id):
    user_id = session.get("user_id")

    if user_id is None:
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Please log in to comment.",
                }
            ),
            401,
        )

    data = request.get_json(silent=True) or {}
    content = data.get("content", "")
    
    raw_parent_comment_id = data.get("parent_comment_id")
    parent_comment_id = None

    if raw_parent_comment_id is not None:
        try:
            parent_comment_id = int(raw_parent_comment_id)
        except (TypeError, ValueError):
            return jsonify({
                "success": False,
                "message": "Invalid parent comment.",
            }), 400

        if parent_comment_id <= 0:
            return jsonify({
                "success": False,
                "message": "Invalid parent comment.",
            }), 400
            
    if not isinstance(content, str):
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Invalid comment content.",
                }
            ),
            400,
        )

    content = content.strip()

    if not content:
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Write something before submitting.",
                }
            ),
            400,
        )

    if len(content) > NC_POST_COMMENT_MAX_LENGTH:
        return (
            jsonify(
                {
                    "success": False,
                    "message": (
                        f"Comments cannot exceed "
                        f"{NC_POST_COMMENT_MAX_LENGTH} characters."
                    ),
                }
            ),
            400,
        )

    db = get_db()
    cur = db.cursor()

    try:
        # Get the original post owner. Comments on a shared post
        # are attached to this original post.
        cur.execute(
            """
            SELECT id, user_id
            FROM public.nc_posts
            WHERE id = %s
            """,
            (post_id,),
        )
        post = cur.fetchone()
        
        # If this is a reply, verify that its parent belongs to this post
        # and is a top-level comment. Replies cannot have replies.
        parent_comment = None

        if parent_comment_id is not None:
            cur.execute(
                """
                SELECT id, post_id, user_id, parent_comment_id
                FROM public.nc_post_comments
                WHERE id = %s
                FOR UPDATE
                """,
                (parent_comment_id,),
            )

            parent_comment = cur.fetchone()

            if parent_comment is None:
                return jsonify({
                    "success": False,
                    "message": "The comment you are replying to no longer exists.",
                }), 404

            if parent_comment["post_id"] != post_id:
                return jsonify({
                    "success": False,
                    "message": "You cannot reply to a comment from another post.",
                }), 400

        if post is None:
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "This post is no longer available.",
                    }
                ),
                404,
            )

        # Insert the comment.
        cur.execute(
            """
            INSERT INTO public.nc_post_comments
                (post_id, user_id, parent_comment_id, content)
            VALUES (%s, %s, %s, %s)
            RETURNING id
            """,
            (
                post_id,
                user_id,
                parent_comment_id,
                content,
            ),
        )

        inserted = cur.fetchone()

        if inserted is None:
            db.rollback()
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "The comment could not be saved.",
                    }
                ),
                500,
            )

        comment_id = inserted["id"]

        # Get the new comment author's display name.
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
        actor = cur.fetchone()

        actor_name = (
            actor["display_name"] if actor and actor["display_name"] else "Someone"
        )

        # Notify the original post owner.
        # The notification helper automatically skips self-notifications.
        excerpt = content.replace("\n", " ").strip()
        if len(excerpt) > 120:
            excerpt = excerpt[:117] + "..."

        create_nc_notification(
            cur,
            recipient_user_id=post["user_id"],
            actor_user_id=user_id,
            notification_type="post_comment",
            title="Someone commented on your post",
            message=f"{actor_name}: {excerpt}",
            target_url=url_for(
                "nc_post_detail",
                post_id=post_id,
            ),
        )

        # Return the saved comment with author information.
        comment = _nc_get_comment_by_id(cur, comment_id)

        # Commit the comment and notification together.
        db.commit()

        return (
            jsonify(
                {
                    "success": True,
                    "message": "Your comment was added.",
                    "comment": _nc_comment_to_json(comment),
                }
            ),
            201,
        )

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to add comment to post %s",
            post_id,
        )
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Unable to add your comment right now.",
                }
            ),
            500,
        )

    finally:
        cur.close()


# EDIT YOUR OWN COMMENT
@app.patch("/nc/comments/<int:comment_id>")
def nc_edit_post_comment(comment_id):
    user_id = session.get("user_id")

    if user_id is None:
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Please log in to edit comments.",
                }
            ),
            401,
        )

    data = request.get_json(silent=True) or {}
    content = data.get("content", "")

    if not isinstance(content, str):
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Invalid comment content.",
                }
            ),
            400,
        )

    content = content.strip()

    if not content:
        return (
            jsonify(
                {
                    "success": False,
                    "message": "A comment cannot be empty.",
                }
            ),
            400,
        )

    if len(content) > NC_POST_COMMENT_MAX_LENGTH:
        return (
            jsonify(
                {
                    "success": False,
                    "message": (
                        f"Comments cannot exceed "
                        f"{NC_POST_COMMENT_MAX_LENGTH} characters."
                    ),
                }
            ),
            400,
        )

    db = get_db()
    cur = db.cursor()

    try:
        # Lock the comment and verify ownership.
        cur.execute(
            """
            SELECT id, user_id
            FROM public.nc_post_comments
            WHERE id = %s
            FOR UPDATE
            """,
            (comment_id,),
        )
        existing = cur.fetchone()

        if existing is None:
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "This comment no longer exists.",
                    }
                ),
                404,
            )

        if existing["user_id"] != user_id:
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "You can only edit your own comments.",
                    }
                ),
                403,
            )

        cur.execute(
            """
            UPDATE public.nc_post_comments
            SET
                content = %s,
                edited_at = NOW()
            WHERE id = %s
            """,
            (content, comment_id),
        )

        comment = _nc_get_comment_by_id(cur, comment_id)

        db.commit()

        return (
            jsonify(
                {
                    "success": True,
                    "message": "Your comment was updated.",
                    "comment": _nc_comment_to_json(comment),
                }
            ),
            200,
        )

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to edit comment %s",
            comment_id,
        )
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Unable to update your comment right now.",
                }
            ),
            500,
        )

    finally:
        cur.close()


# DELETE YOUR OWN COMMENT
@app.delete("/nc/comments/<int:comment_id>")
def nc_delete_post_comment(comment_id):
    user_id = session.get("user_id")

    if user_id is None:
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Please log in to delete comments.",
                }
            ),
            401,
        )

    db = get_db()
    cur = db.cursor()

    try:
        # Lock the comment and verify ownership.
        cur.execute(
            """
            SELECT id, user_id
            FROM public.nc_post_comments
            WHERE id = %s
            FOR UPDATE
            """,
            (comment_id,),
        )
        existing = cur.fetchone()

        if existing is None:
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "This comment no longer exists.",
                    }
                ),
                404,
            )

        if existing["user_id"] != user_id:
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "You can only delete your own comments.",
                    }
                ),
                403,
            )

        cur.execute(
            """
            DELETE FROM public.nc_post_comments
            WHERE id = %s
            """,
            (comment_id,),
        )

        db.commit()

        return (
            jsonify(
                {
                    "success": True,
                    "message": "Your comment was deleted.",
                    "comment_id": comment_id,
                }
            ),
            200,
        )

    except Exception:
        db.rollback()
        app.logger.exception(
            "Failed to delete comment %s",
            comment_id,
        )
        return (
            jsonify(
                {
                    "success": False,
                    "message": "Unable to delete your comment right now.",
                }
            ),
            500,
        )

    finally:
        cur.close()


@app.get("/nc/comments/counts")
def nc_get_comment_counts():
    """Return current comment counts for multiple feed posts."""
    user_id = session.get("user_id")

    if user_id is None:
        return jsonify({"error": "Authentication required."}), 401

    raw_ids = request.args.get("post_ids", "")
    post_ids = []

    try:
        for value in raw_ids.split(","):
            value = value.strip()

            if value.isdigit():
                post_id = int(value)

                if post_id > 0 and post_id not in post_ids:
                    post_ids.append(post_id)

            if len(post_ids) >= 100:
                break

        if not post_ids:
            return jsonify({"counts": {}})

        db = get_db()
        cur = db.cursor()

        try:
            cur.execute(
                """
                SELECT
                    p.id AS post_id,
                    COUNT(c.id)::integer AS comment_count
                FROM public.nc_posts AS p
                LEFT JOIN public.nc_post_comments AS c
                    ON c.post_id = p.id
                WHERE p.id = ANY(%s)
                GROUP BY p.id
                """,
                (post_ids,),
            )

            rows = cur.fetchall()

            counts = {
                str(row["post_id"]): int(row["comment_count"] or 0) for row in rows
            }

            return jsonify({"counts": counts})

        finally:
            cur.close()

    except Exception:
        db.rollback()
        app.logger.exception("Failed to retrieve live comment counts")
        return jsonify({"error": "Unable to retrieve comment counts."}), 500


# End
@app.get("/nc/notifications")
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


@app.get("/nc/notifications/<int:notification_id>/open")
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
        app.logger.exception("Failed to open notification %s", notification_id)
        raise

    finally:
        cur.close()


@app.post("/nc/notifications/<int:notification_id>/read")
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


@app.post("/nc/notifications/read-all")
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


# End of Feature Notification Clank Clank (Oct 29, 2026)

# Dynamically Notification count processor Oct 29, 2026

# Global notification badge count (all Nodigo Circles pages)
# Date Updated: Nov 15, 2026
@app.context_processor
def inject_nc_notification_unread_count():
    """Expose recent notifications and unread count to every Nodigo page."""

    user_id = session.get("user_id")

    defaults = {
        "notification_unread_count": 0,
        "recent_notifications": [],
    }

    if user_id is None:
        return defaults

    db = get_db()
    cur = db.cursor()

    try:
        # Load the latest three notifications for the signed-in user.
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

        # Get the unread notification count.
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
            "recent_notifications": recent_notifications,
            "notification_unread_count": (row["unread_count"] if row else 0),
        }

    except Exception:
        db.rollback()
        app.logger.exception("Failed to load global Nodigo Circles notifications")
        return defaults

    finally:
        cur.close()


# Adding read counts live Oct 29, 2026

# Get the current user's unread notification count for JavaScript (Oct 29, 2026)
@app.get("/nc/notifications/unread-count")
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

        return jsonify({"unread_count": int(row["unread_count"]) if row else 0})

    except Exception:
        db.rollback()
        app.logger.exception("Failed to retrieve unread notification count")
        return jsonify({"error": "Unable to retrieve notification count"}), 500

    finally:
        cur.close()


# Private Conversation Messages Feature (Date Added: Oct 31, 2026)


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


@app.get("/nc/messages")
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


@app.post("/nc/messages/start")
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


@app.get("/nc/messages/<int:conversation_id>")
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


@app.get("/nc/messages/<int:conversation_id>/history")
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


@app.post("/nc/messages/<int:conversation_id>/send")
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


@app.get("/nc/messages/unread-count")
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


# Direct Message SocketIO Handler (Date added: Oct 31, 2026)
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
            session.get("display_name") or session.get("username") or "A member"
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
        conversations.append(
            {
                "conversation_id": conversation_id,
                "peer_user_id": int(row["peer_user_id"]),
                "peer_username": row["peer_username"],
                "peer_display_name": row["peer_display_name"],
                "last_message_text": row.get("last_message_text") or "",
                "last_sender_user_id": int(last_sender)
                if last_sender is not None
                else None,
                "unread_count": int(row.get("unread_count") or 0),
                "url": url_for(
                    "nc_messages_conversation",
                    conversation_id=conversation_id,
                ),
            }
        )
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


@app.get("/nc/messages/sidebar-data")
def nc_messages_sidebar_data():
    """Initial/recovery snapshot used by the shared site-wide sidebar."""
    user_id = session.get("user_id")
    if user_id is None:
        return jsonify({"error": "Authentication required."}), 401

    db = get_db()
    cur = db.cursor()
    try:
        include_inbox = request.args.get("include_inbox") == "1"
        return jsonify(
            _nc_dm_sidebar_payload(cur, user_id, include_inbox=include_inbox)
        )
    except Exception:
        db.rollback()
        app.logger.exception("Failed to load live Nodigo DM sidebar data")
        return jsonify({"error": "Unable to load messages."}), 500
    finally:
        cur.close()


# Message Filter User Feature Date Added (Nov 2, 2026)
@app.get("/nc/messages/search-people")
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
        return jsonify(
            {
                "results": [
                    {
                        "username": row["username"],
                        "display_name": row["display_name"],
                        "is_online": bool(row["is_online"]),
                    }
                    for row in rows
                ]
            }
        )
    except Exception:
        db.rollback()
        app.logger.exception("Nodigo Messages member search failed for %r", query)
        return jsonify({"error": "Unable to search members right now."}), 500
    finally:
        cur.close()


@app.get("/nc/messages/presence")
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
        return jsonify(
            {
                "presence": [
                    {
                        "conversation_id": int(row["conversation_id"]),
                        "is_online": bool(row["is_online"]),
                    }
                    for row in rows
                ]
            }
        )
    except Exception:
        db.rollback()
        app.logger.exception("Failed to refresh Nodigo DM peer presence")
        return jsonify({"error": "Unable to retrieve member presence."}), 500
    finally:
        cur.close()


# db closed fix lock
@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)

    if db is not None:
        if exception is not None:
            db.rollback()

        db.close()


# Start the Flask-SocketIO server
if __name__ == "__main__":
    socketio.run(app, host="127.0.0.1", port=5000, debug=True)
    # Use this configuration to allow connections from other devices
    # socketio.run(app, host="0.0.0.0", port=5000, debug=False)