# Nodigo Circles refactor: review notes

Everything is in the `refactor/` folder and mirrors your project layout.
Nothing was applied to your project. Review, then copy the files over.

## Result

| File | Before | After |
|---|---:|---:|
| `templates/nc/home.html` | 2,616 | 1,943 |
| `templates/nc/profile_details.html` | 1,739 | 945 |
| `templates/nc/base.html` | 1,747 | 1,670 |
| `templates/nc/post_card.html` | 448 | 359 |
| `templates/nc/post_detail.html` | 207 | 204 |
| **five edited files** | **6,757** | **5,121** |
| new `static/css/nc_post_actions.css` | | 525 |
| new `static/js/nc_post_actions.js` | | 254 |
| new `templates/nc/post_dialogs.html` | | 55 |
| **total including new files** | **6,757** | **5,955** (about 800 lines fewer, and each rule now exists once) |

## What was duplicated, and where it lives now

| Duplicate | Was in | Now |
|---|---|---|
| Three-dot post menu CSS + JS | home, profile | `nc_post_actions.css` / `.js` |
| Edit-post dialog (HTML, CSS, JS) | home, profile | `post_dialogs.html`, shared CSS and JS |
| Confirm dialog (HTML, CSS, `ncConfirm`) | home, profile (and `confirm_dialog.html`) | `post_dialogs.html`, shared CSS and JS |
| Delete-post confirmation JS | home, profile | shared JS |
| Save-post button (CSS, JS) | home, profile (CSS twice in each) | shared CSS and JS |
| Kudos button CSS | `base.html` and `post_card.html` | shared CSS |
| Post-card layout `<style>` | `post_card.html`, printed once **per card** (up to 100 times per page) | shared CSS, loaded once and cached |
| "Open / cancel introduction editor" JS | profile page and `base.html` | `base.html` only; the profile button now just clicks the existing one |
| `.nc-profile-handle` | two different meanings (post handle and profile header) | profile header renamed `.nc-profile-username` |

Counts: 54 CSS rules removed from home, 64 from profile, 12 from base. About 530 lines of inline JS removed.
Every removed rule was checked against the new shared stylesheet; 0 are missing.

## Bugs found and fixed along the way

1. **`post_detail.html` did not parse.** The `content` block was never closed, so the page would fail with a template error. Fixed.
2. **Kudos button disappeared on your own posts** (`post_detail.html`). It was nested inside the "Pass it on" form's `else` branch. It now always shows.
3. **Home filters (All / Updates / Projects / Questions) could not work.** `post_card.html` had no `data-filter-card` attribute, so the filter script found no posts. Added it, plus `data-feed-kind` (the photo viewer reads it for reposts).
4. **`base.html` put two `{% include %}` lines before `<!doctype html>`.** Content before the doctype puts the browser in quirks mode. Moved to the end of `<body>`.
5. **Typo `color: #887f95);`** in the profile edit dialog CSS broke that declaration. Fixed.
6. **Typo `--plumm`** in `post_detail.html`. Fixed (the colour was already the fallback, so nothing changes visually).
7. `{% set post_initials = post.initials %}` in the home feed was never used. Removed.

## UI changes (small, intentional)

Home and profile had two slightly different "Edit post" dialogs. They are now one, using the profile version
(540 px wide, header aligned top, tighter spacing, 12 px labels, muted close button, scrollable on small screens).
This is the only place where home's look changes. Everything else is a straight move.

## Install

1. Back up first: `python backup_nodigo.py`.
2. Copy the folder contents over your project:
   - `static/css/nc_post_actions.css`, `static/js/nc_post_actions.js`
   - `templates/nc/` : `base`, `home`, `profile_details`, `post_card`, `post_detail`, `post_dialogs`, `comment_thread`
3. Delete `templates/nc/confirm_dialog.html` (superseded by `post_dialogs.html`).
4. Hard refresh (Ctrl+F5).

`base.html` now loads the stylesheet and script and includes `post_dialogs.html`, so every page gets them.

## Checks that were run

- All templates parse (Jinja). All inline scripts and the new JS pass `node --check`.
- CSS braces balanced in every file.
- No duplicate element IDs across `base` + page + included partials.
- Rendered `home`, `profile_details` and `post_detail` with sample data: cards carry the new attributes, dialogs appear
  only once (from base), Kudos shows on own and other people's posts.
- **Not tested in a browser or against your database.** Please click through: open a post menu, edit, delete,
  save, the home filters, "Edit introduction" on your profile, and the photo viewer.

## Deliberately left alone (needs files I do not have)

I did not touch these because they were not uploaded, and removing code blindly could break them:

- `static/js/nc_post_card.js`: it may already handle Kudos or other card actions. `post_detail.html` still has its own
  Kudos script; if `nc_post_card.js` does the same job, one of the two should go (two handlers can cancel each other out).
- `templates/nc/post_media_gallery.html` and `static/css/nodigo_circles.css`: `base.html` carries about 40 `.nc-fb-gallery*`
  rules, and `home.html` still has `.nc-post-media-gallery*` rules. They overlap, and there are now two media renderers
  (`post_media_gallery.html` for cards, the `render_post_media` macro for the post page). Merging them into one
  is the biggest remaining cleanup.
- Post-card styling still exists three times (home `#postFeed ...`, profile `.nc-profile-post ...`, shared `.nc-post-card ...`)
  with slightly different values. Unifying them changes how cards look, so it needs a visual check.
- Inside `profile_details.html`, `.nc-profile-friend-icon` and `.nc-profile-metric-icon` are still defined in three places each
  (with `!important` overrides). Safe to merge, but worth doing while looking at the page.

Upload those three files and I will do the next round.
