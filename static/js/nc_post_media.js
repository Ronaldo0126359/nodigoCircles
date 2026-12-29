/* Nodigo Circles - music chip on a post's photos (play / pause, one song at a time).
   Loaded once from base.html. Markup: templates/nc/post_media_gallery.html */
(() => {
    "use strict";
    if (window.ncMusicInit) return;
    window.ncMusicInit = true;

    const allAudio = () => [...document.querySelectorAll("[data-nc-music] audio")];

    // Play / pause the music of a post. Only one song plays at a time.
    document.addEventListener("click", event => {
        const toggle = event.target.closest && event.target.closest(".nc-music-toggle");
        if (!toggle) return;
        event.preventDefault();
        const audio = toggle.closest("[data-nc-music]")?.querySelector("audio");
        if (!audio) return;
        if (audio.paused) {
            allAudio().forEach(a => { if (a !== audio) a.pause(); });
            audio.play().catch(() => {
                if (typeof window.nodigo_circlesToast === "function") window.nodigo_circlesToast("This song could not be played.");
            });
        } else {
            audio.pause();
        }
    });

    // Media events do not bubble, so listen in the capture phase.
    function syncState(event) {
        const audio = event.target;
        if (!(audio instanceof HTMLAudioElement)) return;
        const chip = audio.closest("[data-nc-music]");
        if (!chip) return;
        const playing = !audio.paused && !audio.ended;
        chip.classList.toggle("is-playing", playing);
        const icon = chip.querySelector(".nc-music-icon");
        if (icon) icon.innerHTML = playing ? "&#10073;&#10073;" : "&#9654;";
        chip.querySelector(".nc-music-toggle")?.setAttribute("aria-label", (playing ? "Pause" : "Play") + " music");
    }
    ["play", "pause", "ended"].forEach(name => document.addEventListener(name, syncState, true));

    // Leaving the page or hiding the tab should not keep music running.
    document.addEventListener("visibilitychange", () => { if (document.hidden) allAudio().forEach(a => a.pause()); });
})();
