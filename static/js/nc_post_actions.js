/* ==========================================================================
   Nodigo Circles - shared post actions
   Loaded once from base.html. Used by the home feed, profile and post pages.

   - window.ncConfirm()   styled confirmation dialog (replaces window.confirm)
   - three-dot post menu  (open / close)
   - edit-post dialog
   - delete-post confirmation
   - save / unsave a post

   The dialogs themselves live in templates/nc/post_dialogs.html.
   ========================================================================== */
(() => {
    "use strict";

    if (window.ncPostActionsInit) return;
    window.ncPostActionsInit = true;

    const byId = id => document.getElementById(id);
    const profilePage = () => document.querySelector(".nc-profile-page");
    const pageSource = () => (profilePage() ? "profile" : "home");

    function toast(message) {
        if (typeof window.nodigo_circlesToast === "function") {
            window.nodigo_circlesToast(message);
        } else {
            console.log(message);
        }
    }

    /* ----------------------------------------------------------------------
       1. Confirmation dialog:  const ok = await ncConfirm({ title, message, ... })
       ---------------------------------------------------------------------- */
    window.ncConfirm = function ({
        eyebrow = "HEADS UP",
        title = "Are you sure?",
        message = "",
        preview = "",
        confirmText = "Confirm",
        cancelText = "Cancel",
        icon = "\u26A0\uFE0F"
    } = {}) {
        return new Promise(resolve => {
            const dialog = byId("ncConfirmDialog");
            if (!dialog) return resolve(window.confirm(message || title));

            const okButton = byId("ncConfirmOk");
            const cancelButton = byId("ncConfirmCancel");
            const previewEl = byId("ncConfirmPreview");

            byId("ncConfirmIcon").textContent = icon;
            byId("ncConfirmEyebrow").textContent = eyebrow;
            byId("ncConfirmTitle").textContent = title;
            byId("ncConfirmMessage").textContent = message;
            okButton.textContent = confirmText;
            cancelButton.textContent = cancelText;
            previewEl.textContent = preview;
            previewEl.hidden = !preview;

            let result = false;
            const accept = () => { result = true; dialog.close(); };
            const decline = () => { result = false; dialog.close(); };
            const onBackdrop = event => { if (event.target === dialog) decline(); };
            const onClose = () => {
                okButton.removeEventListener("click", accept);
                cancelButton.removeEventListener("click", decline);
                dialog.removeEventListener("click", onBackdrop);
                dialog.removeEventListener("close", onClose);
                resolve(result);
            };

            okButton.addEventListener("click", accept);
            cancelButton.addEventListener("click", decline);
            dialog.addEventListener("click", onBackdrop);
            dialog.addEventListener("close", onClose);   // also fires on Esc

            dialog.showModal();
            cancelButton.focus();                        // safest default for a destructive action
        });
    };

    /* ----------------------------------------------------------------------
       2. Three-dot post menu
       ---------------------------------------------------------------------- */
    function closeMenus(except) {
        document.querySelectorAll(".nc-post-menu").forEach(menu => {
            if (menu === except) return;
            const dropdown = menu.querySelector(".nc-post-menu-dropdown");
            if (dropdown) dropdown.hidden = true;
            menu.querySelector(".nc-post-menu-trigger")?.setAttribute("aria-expanded", "false");
        });
    }

    document.addEventListener("click", event => {
        if (!(event.target instanceof Element)) return;

        const trigger = event.target.closest(".nc-post-menu-trigger");
        const menu = trigger?.closest(".nc-post-menu") || null;

        closeMenus(menu);                                // clicking anywhere else closes every menu
        if (!trigger || !menu) return;

        event.preventDefault();
        const dropdown = menu.querySelector(".nc-post-menu-dropdown");
        if (!dropdown) return;

        dropdown.hidden = !dropdown.hidden;
        trigger.setAttribute("aria-expanded", String(!dropdown.hidden));
    });

    /* ----------------------------------------------------------------------
       3. Edit-post dialog
       ---------------------------------------------------------------------- */
    function updateEditCounter() {
        const content = byId("ncEditPostContent");
        const counter = byId("ncEditPostCharCount");
        if (content && counter) counter.textContent = content.value.length;
    }

    function closeEditDialog() {
        const dialog = byId("ncEditPostDialog");
        if (dialog?.open) dialog.close();
    }

    document.addEventListener("click", event => {
        if (!(event.target instanceof Element)) return;

        const dialog = byId("ncEditPostDialog");
        if (!dialog) return;

        // Close: x button, Cancel button, or the backdrop.
        if (event.target.closest("#ncCloseEditPost, #ncCancelEditPost") || event.target === dialog) {
            closeEditDialog();
            return;
        }

        const editButton = event.target.closest(".nc-edit-post-trigger");
        if (!editButton) return;
        event.preventDefault();

        const form = byId("ncEditPostForm");
        const content = byId("ncEditPostContent");
        const type = byId("ncEditPostType");
        const editUrl = editButton.dataset.editUrl;

        if (!form || !content || !type || typeof dialog.showModal !== "function") {
            console.error("The edit post dialog is not available.");
            return;
        }
        if (!editUrl) {
            console.error("The edit post URL is missing.");
            return;
        }

        closeMenus(null);

        form.action = editUrl;
        form.elements.source.value = pageSource();       // where to return after saving
        form.elements.profile_username.value = profilePage()?.dataset.profileUsername || "";
        content.value = editButton.dataset.content || "";
        type.value = editButton.dataset.postType || "update";
        updateEditCounter();

        if (!dialog.open) dialog.showModal();
        content.focus();
    });

    document.addEventListener("input", event => {
        if (event.target && event.target.id === "ncEditPostContent") updateEditCounter();
    });

    /* ----------------------------------------------------------------------
       4. Delete post (styled confirmation instead of window.confirm)
       ---------------------------------------------------------------------- */
    document.addEventListener("submit", async event => {
        const deleteForm = event.target.closest?.(".nc-delete-post-form");
        if (!deleteForm) return;

        event.preventDefault();

        let snippet = (deleteForm.closest(".post")?.querySelector(".post-copy")?.textContent || "").trim();
        if (snippet.length > 110) snippet = snippet.slice(0, 107) + "\u2026";

        const confirmed = await window.ncConfirm({
            icon: "\uD83D\uDDD1\uFE0F",
            eyebrow: "DELETE POST",
            title: "Delete this post?",
            message: "This can't be undone. Any shares of this post will be removed too.",
            preview: snippet ? "\u201C" + snippet + "\u201D" : "",
            confirmText: "Yes, delete it",
            cancelText: "Keep it"
        });

        if (confirmed) deleteForm.submit();              // native submit() does not re-trigger this listener
    });

    /* ----------------------------------------------------------------------
       5. Save / unsave a post
       ---------------------------------------------------------------------- */
    document.addEventListener("click", async event => {
        if (!(event.target instanceof Element)) return;

        const button = event.target.closest(".nc-save-post");
        if (!button) return;
        event.preventDefault();
        if (button.disabled) return;

        const postId = button.dataset.postId;
        if (!postId) {
            console.error("Save post: missing post ID.");
            return;
        }

        const wasSaved = button.dataset.saved === "true";
        const label = button.querySelector(".nc-save-label");
        const icon = button.querySelector(".nc-save-icon");
        const originalLabel = label?.textContent.trim() || "Save";
        const originalIcon = icon?.textContent || "";

        button.disabled = true;
        button.classList.add("is-saving");
        if (label) label.textContent = wasSaved ? "Removing..." : "Saving...";
        if (icon) icon.textContent = "\u23F3";

        try {
            const response = await fetch(`/nc/posts/${encodeURIComponent(postId)}/save`, {
                method: wasSaved ? "DELETE" : "POST",
                credentials: "same-origin",
                headers: { "Accept": "application/json", "X-NC-Page": pageSource() }
            });
            const result = await response.json().catch(() => ({}));

            if (!response.ok || !result.success) {
                throw new Error(result.message || "Unable to update saved post.");
            }

            const saved = result.saved === true;
            button.dataset.saved = String(saved);
            button.setAttribute("aria-label", saved ? "Remove saved post" : "Save post");
            if (icon) icon.textContent = saved ? "\u2691" : "\u2667";
            if (label) label.textContent = saved ? "Saved" : "Save";

            toast(result.message || (saved ? "Post added to your saved items." : "Post removed from your saved items."));
        } catch (error) {
            console.error("Save post error:", error);
            if (label) label.textContent = originalLabel;
            if (icon) icon.textContent = originalIcon;
            toast(error.message);
        } finally {
            button.disabled = false;
            button.classList.remove("is-saving");
        }
    });
})();
