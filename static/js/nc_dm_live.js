/* Nodigo Circles: site-wide real-time private-message sidebar.
 * Load after socket.io.min.js from base.html. Uses one shared socket per page.
 */
(() => {
  'use strict';

  const root = document.querySelector('[data-nc-dm-live-root]');
  if (!root) return;

  const currentUserId = Number(root.dataset.currentUserId || 0);
  const sidebarDataUrl = root.dataset.sidebarDataUrl;
  const presenceUrl = root.dataset.presenceUrl;
  if (!currentUserId || !sidebarDataUrl) return;

  const badgeNodes = () => document.querySelectorAll('[data-nc-message-unread-count]');
  const rightList = document.querySelector('[data-nc-dm-sidebar-list]');
  const inboxList = document.querySelector('[data-nc-dm-inbox-list]');
  const searchInput = document.getElementById('ncDmSearch');
  let fallbackTimer = null;
  let refreshInProgress = false;
  let presenceRefreshInProgress = false;
  const peerPresenceCache = new Map();

  function setUnreadCount(value) {
    const count = Math.max(0, Number(value) || 0);
    badgeNodes().forEach(node => {
      node.textContent = count > 99 ? '99+' : String(count);
      node.hidden = count === 0;
      node.setAttribute('aria-label', `${count} unread private messages`);
    });
    document.querySelectorAll('[data-nc-dm-sidebar-card]').forEach(card => {
      card.classList.toggle('has-unread', count > 0);
    });
  }

  function makeAvatar(name, compact = false) {
    const avatar = document.createElement('span');
    avatar.className = 'nc-dm-avatar';
    if (compact) avatar.classList.add('is-compact');
    avatar.textContent = (String(name || '?').trim()[0] || '?').toUpperCase();
    avatar.setAttribute('aria-hidden', 'true');
    return avatar;
  }

  function makeUnreadBadge(count, className) {
    const value = Number(count) || 0;
    if (!value) return null;
    const badge = document.createElement('span');
    badge.className = className;
    badge.textContent = value > 99 ? '99+' : String(value);
    return badge;
  }

function makePresenceBadge(conversation) {
    const conversationId = Number(conversation.conversation_id);

    // Use the latest confirmed presence instead of stale sidebar data.
    if (!peerPresenceCache.has(conversationId)) {
        peerPresenceCache.set(
            conversationId,
            Boolean(conversation.peer_is_online)
        );
    }

    const online = peerPresenceCache.get(conversationId);

    const badge = document.createElement('span');
    badge.className = `nc-dm-peer-presence ${online ? 'is-online' : 'is-offline'}`;
    badge.dataset.ncPeerPresence = '';
    badge.dataset.conversationId = String(conversationId);
    badge.setAttribute('aria-label', online ? 'Online' : 'Offline');

    const dot = document.createElement('i');
    dot.setAttribute('aria-hidden', 'true');

    const label = document.createElement('span');
    label.dataset.ncPeerPresenceText = '';
    label.textContent = online ? 'Online' : 'Offline';

    badge.append(dot, label);

    return badge;
}

  function previewText(conversation) {
    const preview = String(conversation.last_message_text || '').trim();
    if (!preview) return `@${conversation.peer_username || ''}`;
    const prefix = Number(conversation.last_sender_user_id) === currentUserId ? 'You: ' : '';
    return prefix + preview;
  }

  function createConversationLink(conversation, variant, activeId) {
    const name = String(conversation.peer_display_name || conversation.peer_username || 'Member');
    const username = String(conversation.peer_username || '');
    const link = document.createElement('a');
    link.href = String(conversation.url || '#');
    link.dataset.ncDmConversation = '';
    link.dataset.search = `${name} ${username}`.toLowerCase();

    if (variant === 'inbox') {
      link.className = 'nc-dm-conversation';
      if (Number(conversation.conversation_id) === Number(activeId)) link.classList.add('is-active');
      link.append(makeAvatar(name));

      const copy = document.createElement('span');
      copy.className = 'nc-dm-conversation-copy';
      const title = document.createElement('span');
      title.className = 'nc-dm-conversation-title';
      const strong = document.createElement('strong');
      strong.textContent = name;
      title.append(strong, makePresenceBadge(conversation));
      const small = document.createElement('small');
      small.textContent = previewText(conversation).slice(0, 52);
      copy.append(title, small);
      link.append(copy);
      const badge = makeUnreadBadge(conversation.unread_count, 'nc-dm-unread');
      if (badge) link.append(badge);
    } else {
      link.className = 'nc-dm-sidebar-item';
      link.append(makeAvatar(name, true));

      const copy = document.createElement('span');
      copy.className = 'nc-dm-sidebar-copy';
      const title = document.createElement('span');
      title.className = 'nc-dm-conversation-title';
      const strong = document.createElement('strong');
      strong.textContent = name;
      title.append(strong, makePresenceBadge(conversation));
      const small = document.createElement('small');
      small.textContent = previewText(conversation).slice(0, 38);
      copy.append(title, small);
      link.append(copy);
      const badge = makeUnreadBadge(conversation.unread_count, 'nc-dm-sidebar-unread');
      if (badge) link.append(badge);
    }
    return link;
  }

  function renderList(container, conversations, variant) {
    if (!container) return;
    const activeId = container.dataset.activeConversationId || '';
    const fragment = document.createDocumentFragment();

    if (!conversations.length) {
      const empty = document.createElement('p');
      empty.className = 'quiet small nc-dm-sidebar-empty';
      empty.textContent = container.dataset.emptyText || 'No messages yet. Start a conversation with a member.';
      fragment.append(empty);
    } else {
      conversations.forEach(conversation => {
        fragment.append(createConversationLink(conversation, variant, activeId));
      });
    }

    container.replaceChildren(fragment);
    applyConversationSearch();
  }

  function applyConversationSearch() {
    const query = String(searchInput?.value || '').trim().toLowerCase();
    document.querySelectorAll('[data-nc-dm-conversation]').forEach(link => {
      link.hidden = !String(link.dataset.search || '').includes(query);
    });
  }

  async function refreshPeerPresence() {
    if (!presenceUrl || document.hidden || presenceRefreshInProgress) return;

    const ids = [...new Set(
      [...document.querySelectorAll('[data-nc-peer-presence][data-conversation-id]')]
        .map(node => Number(node.dataset.conversationId))
        .filter(id => Number.isInteger(id) && id > 0)
    )].slice(0, 50);

    if (!ids.length) return;

    presenceRefreshInProgress = true;
    try {
      const url = new URL(presenceUrl, window.location.href);
      ids.forEach(id => url.searchParams.append('conversation_id', String(id)));

      const response = await fetch(url.toString(), {
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { Accept: 'application/json' }
      });
      if (!response.ok) return;

      const data = await response.json();
      const onlineByConversation = new Map(
        (Array.isArray(data.presence) ? data.presence : [])
          .map(item => [Number(item.conversation_id), Boolean(item.is_online)])
      );
      onlineByConversation.forEach((isOnline, conversationId) => {
          peerPresenceCache.set(conversationId, isOnline);
      });
      document.querySelectorAll('[data-nc-peer-presence][data-conversation-id]').forEach(node => {
        const conversationId = Number(node.dataset.conversationId);
        if (!onlineByConversation.has(conversationId)) return;

        const isOnline = onlineByConversation.get(conversationId);
        node.classList.toggle('is-online', isOnline);
        node.classList.toggle('is-offline', !isOnline);
        node.setAttribute('aria-label', isOnline ? 'Online' : 'Offline');
        const label = node.querySelector('[data-nc-peer-presence-text]');
        if (label) label.textContent = isOnline ? 'Online' : 'Offline';
      });
    } catch (error) {
      console.warn('Nodigo DM peer-presence refresh failed:', error);
    } finally {
      presenceRefreshInProgress = false;
    }
  }

  function applyPayload(payload) {
    if (!payload || typeof payload !== 'object') return;
    setUnreadCount(payload.unread_count);
    const conversations = Array.isArray(payload.conversations) ? payload.conversations : [];
    renderList(rightList, conversations, 'sidebar');
    if (inboxList && Array.isArray(payload.inbox_conversations)) {
      renderList(inboxList, payload.inbox_conversations, 'inbox');
    }
    window.ncDmLatestSidebarPayload = payload;
    window.dispatchEvent(new CustomEvent('ncDmSidebarUpdated', { detail: payload }));
    refreshPeerPresence();
  }

  async function refreshSidebar() {
    if (refreshInProgress || document.hidden) return;
    refreshInProgress = true;
    try {
      const dataUrl = inboxList
        ? `${sidebarDataUrl}${sidebarDataUrl.includes('?') ? '&' : '?'}include_inbox=1`
        : sidebarDataUrl;
      const response = await fetch(dataUrl, {
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { Accept: 'application/json' }
      });
      if (!response.ok) return;
      applyPayload(await response.json());
    } catch (error) {
      console.warn('Nodigo DM sidebar refresh failed:', error);
    } finally {
      refreshInProgress = false;
    }
  }

  const peopleResults = document.getElementById('ncDmPeopleSearchResults');
  const peopleSearchUrl = searchInput?.dataset.peopleSearchUrl || '';
  const startConversationUrl = searchInput?.dataset.startUrl || '';
  let peopleSearchTimer = null;
  let peopleSearchController = null;
  let peopleSearchSequence = 0;

  function showPeopleSearchState(message, options = {}) {
    if (!peopleResults) return;
    peopleResults.hidden = false;
    peopleResults.replaceChildren();
    const state = document.createElement('div');
    state.className = 'nc-dm-search-state' + (options.error ? ' nc-dm-search-error' : '');
    if (options.loading) {
      const spinner = document.createElement('span');
      spinner.className = 'nc-dm-search-spinner';
      spinner.setAttribute('aria-hidden', 'true');
      state.append(spinner);
    }
    const text = document.createElement('span');
    text.textContent = message;
    state.append(text);
    peopleResults.append(state);
  }

  function clearPeopleSearch() {
    if (!peopleResults) return;
    peopleResults.replaceChildren();
    peopleResults.hidden = true;
  }

  function renderPeopleSearchResults(results) {
    if (!peopleResults) return;
    peopleResults.replaceChildren();
    peopleResults.hidden = false;

    if (!Array.isArray(results) || results.length === 0) {
      showPeopleSearchState('No matching members found. Try another name or username.');
      return;
    }

    results.forEach(person => {
      const username = String(person.username || '').trim();
      const displayName = String(person.display_name || username || 'Member');
      if (!username) return;

      const row = document.createElement('div');
      row.className = 'nc-dm-person-result';

      const avatar = makeAvatar(displayName, true);
      row.append(avatar);

      const copy = document.createElement('span');
      copy.className = 'nc-dm-person-result-copy';
      const strong = document.createElement('strong');
      strong.textContent = displayName;
      const small = document.createElement('small');
      small.textContent = `@${username} · ${person.is_online ? 'Online' : 'Offline'}`;
      copy.append(strong, small);
      row.append(copy);

      const startForm = document.createElement('form');
      startForm.method = 'post';
      startForm.action = startConversationUrl;
      const usernameInput = document.createElement('input');
      usernameInput.type = 'hidden';
      usernameInput.name = 'recipient_username';
      usernameInput.value = username;
      const submit = document.createElement('button');
      submit.type = 'submit';
      submit.className = 'nc-dm-start-person';
      submit.textContent = 'Message';
      startForm.append(usernameInput, submit);
      row.append(startForm);
      peopleResults.append(row);
    });
  }

  async function searchPeople(query, sequence) {
    if (!peopleSearchUrl) {
      showPeopleSearchState('People search is not configured. Check the search route in app.py.', { error: true });
      return;
    }

    peopleSearchController = new AbortController();
    const url = new URL(peopleSearchUrl, window.location.href);
    url.searchParams.set('q', query);

    try {
      const response = await fetch(url.toString(), {
        method: 'GET',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { Accept: 'application/json' },
        signal: peopleSearchController.signal
      });
      if (!response.ok) {
        let detail = '';
        try { detail = (await response.json()).error || ''; } catch (_) {}
        throw new Error(detail || `Search failed (${response.status}).`);
      }

      const data = await response.json();
      if (sequence !== peopleSearchSequence) return;
      renderPeopleSearchResults(data.results || []);
    } catch (error) {
      if (error.name === 'AbortError' || sequence !== peopleSearchSequence) return;
      console.error('Nodigo Messages people search failed:', error);
      showPeopleSearchState(error.message || 'Unable to search members. Please try again.', { error: true });
    } finally {
      if (sequence === peopleSearchSequence) peopleSearchController = null;
    }
  }

  function handleMessagesSearchInput() {
    applyConversationSearch();

    if (peopleSearchTimer) clearTimeout(peopleSearchTimer);
    if (peopleSearchController) {
      peopleSearchController.abort();
      peopleSearchController = null;
    }

    const query = String(searchInput?.value || '').trim();
    const sequence = ++peopleSearchSequence;

    if (query.length < 2) {
      clearPeopleSearch();
      return;
    }

    showPeopleSearchState('Searching members…', { loading: true });
    peopleSearchTimer = window.setTimeout(() => {
      searchPeople(query, sequence);
    }, 300);
  }

  if (searchInput) searchInput.addEventListener('input', handleMessagesSearchInput);

  // Create one Socket.IO connection for the whole page. The message-thread
  // script reuses window.ncDmSocket rather than opening a second connection.
  const socket = typeof window.io === 'function'
    ? (window.ncDmSocket || (window.ncDmSocket = window.io({
        reconnection: true,
        reconnectionAttempts: Infinity,
        reconnectionDelay: 400,
        reconnectionDelayMax: 2500,
        timeout: 10000
      })))
    : null;

  if (socket) {
    socket.on('connect', () => {
      socket.emit('nc_dm_sidebar_join');
      refreshSidebar();
      if (fallbackTimer) {
        clearInterval(fallbackTimer);
        fallbackTimer = null;
      }
    });

    socket.on('nc_dm_sidebar_update', payload => {
      applyPayload(payload);
      // The Messages inbox shows more entries than the compact site sidebar;
      // fetch its full 50-conversation list only while that page is open.
      if (inboxList) refreshSidebar();
    });

    socket.on('disconnect', () => {
      if (!fallbackTimer) {
        // Continue refreshing inbox previews, unread counts, and peer presence
        // while the live channel is down.
        fallbackTimer = setInterval(refreshSidebar, 12000);
      }
    });

    if (socket.connected) {
      socket.emit('nc_dm_sidebar_join');
      refreshSidebar();
    }
  } else {
    fallbackTimer = setInterval(refreshSidebar, 12000);
  }

  // Initial snapshot makes badges and conversation previews correct without
  // waiting for a socket event or a manual page refresh.
  refreshSidebar();
  refreshPeerPresence();
  // Presence is not the Socket.IO connection state; refresh peer presence
  // separately without replacing/re-rendering the conversation list.
  setInterval(refreshPeerPresence, 15000);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) {
      //refreshSidebar();
      refreshPeerPresence();
    }
  });
})();
