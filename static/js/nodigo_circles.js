(() => {
  const toastNode = document.getElementById('toast');
  let toastTimer;
  function toast(message) {
    if (!toastNode) return;
    toastNode.textContent = message || 'Done.';
    toastNode.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastNode.classList.remove('show'), 2600);
  }
  window.nodigo_circlesToast = toast;

  document.querySelectorAll('.js-toast').forEach(button => button.addEventListener('click', () => toast(button.dataset.toast || button.textContent.trim())));

  document.querySelectorAll('.js-follow').forEach(button => button.addEventListener('click', () => {
    const followed = button.dataset.following === 'true';
    button.dataset.following = String(!followed);
    button.textContent = followed ? '＋ Connect' : '✓ Connected';
    button.classList.toggle('btn-secondary', !followed);
    button.classList.toggle('btn-light', followed);
    toast(followed ? 'Connection removed in this demo.' : 'Connection added in this demo.');
  }));

  document.querySelectorAll('.js-join').forEach(button => button.addEventListener('click', () => {
    const joined = button.dataset.joined === 'true';
    button.dataset.joined = String(!joined);
    button.textContent = joined ? '＋ Join circle' : '✓ Joined';
    toast(joined ? 'You left this circle in the demo.' : 'Welcome to the circle!');
  }));

  document.querySelectorAll('.js-like').forEach(button => button.addEventListener('click', () => {
    const liked = button.dataset.liked === 'true';
    button.dataset.liked = String(!liked);
    button.classList.toggle('liked', !liked);
    const count = button.querySelector('[data-count]');
    if (count) {
      const number = Number(count.dataset.count || 0) + (liked ? -1 : 1);
      count.dataset.count = String(Math.max(0, number));
      count.textContent = String(Math.max(0, number));
    }
    const label = button.querySelector('[data-label]');
    if (label) label.textContent = liked ? 'Kudos' : 'Kudos sent';
    toast(liked ? 'Kudos removed.' : 'A little encouragement sent.');
  }));

  document.querySelectorAll('.js-mark-read').forEach(button => button.addEventListener('click', () => {
    document.querySelectorAll('.notification-row.unread').forEach(row => row.classList.remove('unread'));
    document.querySelectorAll('.unread-indicator').forEach(dot => dot.remove());
    toast('You are all caught up.');
  }));

  // Community feed filters, including a helpful state when a category is empty.
  const filterButtons = [...document.querySelectorAll('[data-filter-target]')];
  const feedCards = [...document.querySelectorAll('#postFeed [data-filter-card]')];
  const filteredEmpty = document.getElementById('filteredFeedEmpty');
  const filteredEmptyTitle = document.getElementById('filteredFeedEmptyTitle');
  const filteredEmptyMessage = document.getElementById('filteredFeedEmptyMessage');

  function applyFeedFilter(target, sourceButton = null) {
    const group = sourceButton?.closest('[data-filter-group]');
    if (group) {
      group.querySelectorAll('[data-filter-target]').forEach(item => {
        const active = item.dataset.filterTarget === target;
        item.classList.toggle('active', active);
        item.setAttribute('aria-pressed', String(active));
      });
    }

    let visibleCount = 0;
    feedCards.forEach(card => {
      const visible = target === 'all' || card.dataset.filterCard === target;
      card.hidden = !visible;
      if (visible) visibleCount += 1;
    });

    // Keep the general empty-feed state for a genuinely empty feed; only show
    // the filtered state when posts exist but none match the selected category.
    const shouldShowFilteredEmpty = feedCards.length > 0 && visibleCount === 0;
    if (filteredEmpty) filteredEmpty.hidden = !shouldShowFilteredEmpty;

    const categoryNames = {
      update: 'updates',
      project: 'projects',
      question: 'questions'
    };
    if (shouldShowFilteredEmpty) {
      if (filteredEmptyTitle) {
        filteredEmptyTitle.textContent = `No ${categoryNames[target] || 'posts'} yet`;
      }
      if (filteredEmptyMessage) {
        filteredEmptyMessage.textContent = `There are no ${categoryNames[target] || 'posts'} in the feed right now. Try another category or create the first one.`;
      }
    }
  }

  filterButtons.forEach(button => {
    button.setAttribute('aria-pressed', String(button.classList.contains('active')));
    button.addEventListener('click', () => applyFeedFilter(button.dataset.filterTarget, button));
  });

  document.querySelectorAll('[data-reset-filter]').forEach(button => {
    button.addEventListener('click', () => {
      const allButton = filterButtons.find(item => item.dataset.filterTarget === 'all');
      if (allButton) applyFeedFilter('all', allButton);
    });
  });

  // Make sure the initial state is consistent with the active filter.
  const initiallyActiveFilter = filterButtons.find(button => button.classList.contains('active'));
  if (initiallyActiveFilter) applyFeedFilter(initiallyActiveFilter.dataset.filterTarget, initiallyActiveFilter);

  // The post composer is handled by Flask. Do not intercept its submit event
  // or insert hardcoded demo posts (for example, the fake 'Rae Santos' post).

  const messageForm = document.getElementById('messageComposer');
  if (messageForm) messageForm.addEventListener('submit', event => {
    event.preventDefault();
    const input = messageForm.querySelector('input[name="message"]');
    const text = input?.value.trim();
    if (!text) return;
    const row = document.createElement('div'); row.className = 'bubble-row mine';
    const bubble = document.createElement('div'); bubble.className = 'bubble'; bubble.textContent = text;
    row.append(bubble); document.getElementById('chatStream')?.append(row);
    input.value = ''; document.getElementById('chatStream')?.scrollTo({top: 999999, behavior: 'smooth'});
    toast('Message added locally. Connect your Flask messaging API to deliver it.');
  });

  document.querySelectorAll('.conversation-item[data-demo-chat]').forEach(item => item.addEventListener('click', () => {
    document.querySelectorAll('.conversation-item').forEach(row => row.classList.toggle('active', row === item));
    const title = item.dataset.name || 'Community friend';
    const avatar = item.dataset.avatar || 'CF';
    const headName = document.getElementById('activeChatName');
    const headAvatar = document.getElementById('activeChatAvatar');
    if (headName) headName.textContent = title;
    if (headAvatar) headAvatar.textContent = avatar;
    toast('Demo conversation selected.');
  }));

  document.querySelectorAll('[data-settings-save]').forEach(form => form.addEventListener('submit', event => {
    event.preventDefault(); toast('Settings updated in this demo. Connect a Flask endpoint to persist them.');
  }));

  document.addEventListener('keydown', event => {
    if (event.key === '/' && !['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) {
      const search = document.querySelector('.searchbox input');
      if (search) { event.preventDefault(); search.focus(); }
    }
  });
})();
