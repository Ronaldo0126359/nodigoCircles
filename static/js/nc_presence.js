(() => {
  'use strict';

  // Prefer the global hidden config element. Fall back to the old visible row
  // so existing pages remain compatible during the update.
  const config = document.querySelector('[data-nc-presence-heartbeat]');
  const visibleRow = document.querySelector('[data-presence-row]');
  const heartbeatUrl = config?.dataset.heartbeatUrl
    || visibleRow?.dataset.heartbeatUrl;
  if (!heartbeatUrl) {
    console.warn('Nodigo Circles presence heartbeat URL is missing.');
    return;
  }

  // The visible pill is optional. Heartbeats must still run when a page has
  // no presence badge (for example, after navigating to another page).
  const pill = visibleRow?.querySelector('[data-presence-pill]') || null;
  const label = visibleRow?.querySelector('[data-presence-label]') || null;

  let heartbeatInFlight = false;
  let heartbeatTimer = null;

  function setVisiblePresence(isOnline) {
    if (!pill || !label) return;
    pill.classList.toggle('is-online', isOnline);
    pill.classList.toggle('is-offline', !isOnline);
    label.textContent = isOnline ? 'Online' : 'Offline';
    pill.title = isOnline
      ? 'You are online. Other members can see you as active.'
      : 'Your last presence update could not be confirmed.';
  }

  async function sendHeartbeat() {
    if (heartbeatInFlight || document.visibilityState !== 'visible') return;
    heartbeatInFlight = true;

    try {
      const response = await fetch(heartbeatUrl, {
        method: 'POST',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: {
          'X-Requested-With': 'XMLHttpRequest',
          'Accept': 'application/json'
        }
      });

      if (!response.ok) {
        throw new Error(`Presence heartbeat failed: HTTP ${response.status}`);
      }

      setVisiblePresence(true);
    } catch (error) {
      // Do not immediately mark the account Offline after one transient
      // request failure. The server's 90-second last_seen window handles it.
      console.warn('Nodigo Circles presence heartbeat failed:', error);
    } finally {
      heartbeatInFlight = false;
    }
  }

  function startHeartbeat() {
    if (heartbeatTimer !== null) window.clearInterval(heartbeatTimer);
    sendHeartbeat();
    // 25 seconds gives room for a missed request before the 90-second timeout.
    heartbeatTimer = window.setInterval(sendHeartbeat, 25000);
  }

  startHeartbeat();

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') sendHeartbeat();
  });

  window.addEventListener('online', sendHeartbeat);
  window.addEventListener('pageshow', sendHeartbeat);
})();
