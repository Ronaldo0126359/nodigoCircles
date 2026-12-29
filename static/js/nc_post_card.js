
/* ==========================================================================
   Nodigo Circles - shared Kudos actions and real-time updates

   Uses the shared Socket.IO connection created by nc_dm_live.js.
   Expected server event: nc_kudos_updated

   Expected event payload:
   {
       post_id: 123,
       kudos_count: 10
   }
   ========================================================================== */

(() => {
    "use strict";

    if (window.ncKudosInit) return;
    window.ncKudosInit = true;

    function toast(message) {
        if (typeof window.nodigo_circlesToast === "function") {
            window.nodigo_circlesToast(message);
        } else {
            console.log(message);
        }
    }

    /*
     * Update every displayed copy of a post.
     * This matters when the same post appears in multiple places,
     * such as a shared post and its original post.
     */
    function updatePostKudosCount(postId, kudosCount) {
        const normalizedPostId = String(postId);
        const normalizedCount = Math.max(0, Number(kudosCount) || 0);

        document.querySelectorAll(".nc-kudos-button[data-post-id]").forEach(button => {
            if (String(button.dataset.postId) !== normalizedPostId) return;

            const count = button.querySelector(".nc-kudos-count");

            if (count) {
                count.textContent = String(normalizedCount);
            }
        });
    }

    /*
     * Update the current viewer's own Kudos state.
     * Do not call this for broadcasts from other users because
     * another user's action must not change this viewer's button state.
     */
    function updateMyKudosState(postId, active) {
        const normalizedPostId = String(postId);

        document.querySelectorAll(".nc-kudos-button[data-post-id]").forEach(button => {
            if (String(button.dataset.postId) !== normalizedPostId) return;

            const icon = button.querySelector(".nc-kudos-icon");

            button.dataset.kudos = String(active);
            button.setAttribute("aria-pressed", String(active));

            if (icon) {
                icon.textContent = active ? "♥" : "♡";
            }
        });
    }

    /*
     * Listen for real-time Kudos updates from other users.
     * Reuse the Socket.IO connection created by nc_dm_live.js.
     */
    const socket = window.ncDmSocket;

    if (socket && typeof socket.on === "function") {
        socket.on("nc_kudos_updated", payload => {
            if (!payload || payload.post_id == null) return;

            updatePostKudosCount(
                payload.post_id,
                payload.kudos_count
            );
        });

        //console.log("Nodigo Kudos real-time listener connected.");
    } else {
        console.warn(
            "Nodigo Kudos: shared Socket.IO connection was not found. " +
            "Check that nc_dm_live.js initializes before nc_post_card.js."
        );
    }

    /*
     * Handle Kudos button clicks.
     */
    document.addEventListener("click", async event => {
        if (!(event.target instanceof Element)) return;

        const button = event.target.closest(".nc-kudos-button");

        if (!button || button.disabled) return;

        event.preventDefault();

        const postId = button.dataset.postId;

        if (!postId) {
            console.error("Kudos: missing post ID.");
            return;
        }

        const previousKudos = button.dataset.kudos === "true";

        button.disabled = true;
        button.classList.add("is-loading");

        try {
            const response = await fetch(
                `/nc/posts/${encodeURIComponent(postId)}/kudos`,
                {
                    method: "POST",
                    credentials: "same-origin",
                    headers: {
                        "Accept": "application/json",
                        "X-Requested-With": "XMLHttpRequest"
                    }
                }
            );

            const result = await response.json().catch(() => null);

            if (!response.ok || !result || !result.success) {
                throw new Error(
                    result?.message ||
                    `Unable to update Kudos. HTTP ${response.status}`
                );
            }

            const active = result.active === true;
            const latestCount = Number(result.kudos_count) || 0;

            // Update every copy of this post on the current page.
            updatePostKudosCount(postId, latestCount);
            updateMyKudosState(postId, active);

            toast(
                active
                    ? "You gave this post Kudos!"
                    : "You removed your Kudos."
            );

        } catch (error) {
            console.error("Kudos error:", error);
            toast(error.message || "Unable to update Kudos.");

        } finally {
            button.disabled = false;
            button.classList.remove("is-loading");
        }
    });

})();
