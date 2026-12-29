#!/usr/bin/env python3
"""
Adds multi-photo / video / music-with-photos support to app.py.

Usage:   python apply_multimedia_patch.py app.py
- Makes a backup first (app.py.bak_multimedia).
- Every change is an exact-text replacement. If any anchor is not found the script
  stops WITHOUT writing anything and tells you which one.
- Safe to run twice: it detects that it was already applied.
"""
import re, shutil, sys

path = sys.argv[1] if len(sys.argv) > 1 else "app.py"
raw = open(path, "rb").read().decode("utf-8")
crlf = "\r\n" in raw
src = raw.replace("\r\n", "\n")

if "NC_POST_AUDIO_EXTENSIONS" in src:
    print("Already patched. Nothing to do.")
    sys.exit(0)

problems = []

def replace_once(text, old, new, label):
    if text.count(old) != 1:
        problems.append(f"[{label}] anchor found {text.count(old)} times (expected 1)")
        return text
    return text.replace(old, new, 1)

# ------------------------------------------------------------------ A. constants
src = replace_once(src,
'NC_POST_MEDIA_EXTENSIONS = NC_POST_IMAGE_EXTENSIONS | NC_POST_VIDEO_EXTENSIONS\n',
'''NC_POST_MEDIA_EXTENSIONS = NC_POST_IMAGE_EXTENSIONS | NC_POST_VIDEO_EXTENSIONS

# Multi-photo / music posts
NC_POST_AUDIO_EXTENSIONS = {".mp3", ".m4a", ".ogg", ".wav"}
NC_POST_MAX_PHOTOS = 10  # photos per post
NC_POST_IMAGE_MAX_BYTES = 15 * 1024 * 1024  # 15 MB per photo
NC_POST_AUDIO_MAX_BYTES = 15 * 1024 * 1024  # 15 MB per song
''', "A constants")

# ------------------------------------------------------------------ B. audio signatures
src = replace_once(src,
'''    # WebM files use the EBML signature.
    if extension == ".webm":
        return data.startswith(b"\\x1a\\x45\\xdf\\xa3")

    return False
''',
'''    # WebM files use the EBML signature.
    if extension == ".webm":
        return data.startswith(b"\\x1a\\x45\\xdf\\xa3")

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
''', "B audio validation")

# ------------------------------------------------------------------ C. helpers
HELPERS = '''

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
'''
src = replace_once(src,
'''

# End

# Nodigo Homefeed''',
HELPERS + '''

# End

# Nodigo Homefeed''', "C helpers")

# ------------------------------------------------------------------ D1. read the files
src = replace_once(src,
'''            upload = request.files.get("post_media")
            has_upload = bool(upload and upload.filename)
''',
'''            # Several photos (or one video) plus an optional song.
            uploads = [
                f for f in request.files.getlist("post_media") if f and f.filename
            ]
            music_upload = request.files.get("post_music")
            if music_upload is not None and not music_upload.filename:
                music_upload = None
            music_title = request.form.get("music_title", "").strip()[:120]
            has_upload = bool(uploads)
''', "D1 read files")

# ------------------------------------------------------------------ D2. validate + save
start = src.find('            media_path = None\n            media_type = None\n\n            # Validate and save an optional photo or video.')
end = src.find('            # Save the post and its optional media information.')
if start == -1 or end == -1 or end < start:
    problems.append("[D2 save block] start/end markers not found")
else:
    NEW_SAVE = '''            media_path = None  # first photo / the video: kept for older pages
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

'''
    src = src[:start] + NEW_SAVE + src[end:]

# ------------------------------------------------------------------ D3. insert rows
src = replace_once(src,
'''                if saved_post is None:
                    raise RuntimeError(
                        "Post creation failed: PostgreSQL returned no post ID."
                    )

                db.commit()
''',
'''                if saved_post is None:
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
''', "D3 insert rows")

# ------------------------------------------------------------------ D4. cleanup on failure
src = replace_once(src,
'''                # If saving the post fails, remove the uploaded file too.
                if media_path:
                    _nc_remove_post_file(media_path)
''',
'''                # If saving the post fails, remove every uploaded file too.
                for item in saved_media:
                    _nc_remove_post_file(item["path"])
''', "D4 cleanup")

# ------------------------------------------------------------------ E. feed
src = replace_once(src,
'''        posts = cur.fetchall()

        # LOAD UNEXPIRED MOMENTS''',
'''        posts = cur.fetchall()
        nc_attach_post_media(cur, posts)

        # LOAD UNEXPIRED MOMENTS''', "E feed")

# ------------------------------------------------------------------ F. profile
src = replace_once(src,
'        profile_posts = cur.fetchall()\n',
'        profile_posts = cur.fetchall()\n        nc_attach_post_media(cur, profile_posts)\n', "F profile")

# ------------------------------------------------------------------ G. single post page
src = replace_once(src,
'''        if post is None:
            flash("That post could not be found.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

        return render_template(
            "nc/post_detail.html",''',
'''        if post is None:
            flash("That post could not be found.", "error")
            return redirect(url_for("nodigocircles_home_feed"))

        nc_attach_post_media(cur, [post])

        return render_template(
            "nc/post_detail.html",''', "G post detail")

# ------------------------------------------------------------------ H. delete route
src = replace_once(src,
'''        media_path = post.get("media_path")

        # Remove repost/share records referencing this original post.''',
'''        media_path = post.get("media_path")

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

        # Remove repost/share records referencing this original post.''', "H1 delete collect")

src = replace_once(src,
'''        # Remove the uploaded media only after the database deletion succeeds.
        if media_path:''',
'''        # Remove the uploaded media only after the database deletion succeeds.
        for extra_path in extra_media_paths:
            if extra_path != media_path:
                _nc_remove_post_file(extra_path)

        if media_path:''', "H2 delete files")

if problems:
    print("NOTHING WAS CHANGED. These anchors did not match your app.py:")
    for p in problems:
        print("  -", p)
    sys.exit(1)

shutil.copyfile(path, path + ".bak_multimedia")
out = src.replace("\n", "\r\n") if crlf else src
open(path, "wb").write(out.encode("utf-8"))
print("Patched OK. Backup saved as", path + ".bak_multimedia")
