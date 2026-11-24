
(() => {
  // =========================================================
  // GLOBAL TOAST NOTIFICATIONS
  // =========================================================

  const toastNode = document.getElementById('toast');
  let toastTimer;

  function toast(message) {
    if (!toastNode) return;

    toastNode.textContent = message || 'Done.';
    toastNode.classList.add('show');

    clearTimeout(toastTimer);

    toastTimer = setTimeout(() => {
      toastNode.classList.remove('show');
    }, 2600);
  }

  // Make the toast function accessible to other scripts.
  window.nodigo_circlesToast = toast;


  // =========================================================
  // MANUAL TOAST BUTTONS
  // =========================================================

  document.querySelectorAll('.js-toast').forEach(button => {
    button.addEventListener('click', () => {
      toast(
        button.dataset.toast ||
        button.textContent.trim()
      );
    });
  });


  // =========================================================
  // GLOBAL FLASK FLASH NOTIFICATIONS
  // =========================================================

  const flashPayload = document.getElementById('nc-flash-messages');

  if (flashPayload) {
    try {
      const flashMessages = JSON.parse(
        flashPayload.textContent || '[]'
      );

      flashMessages.forEach(([category, message], index) => {
        if (
          typeof message !== 'string' ||
          !message.trim()
        ) {
          return;
        }

        // Display multiple notifications one after another.
        window.setTimeout(() => {
          toast(message);
        }, index * 2900);
      });

    } catch (error) {
      console.error(
        'Unable to display Flask flash notifications:',
        error
      );
    }
  }


  // =========================================================
  // COMMUNITY FEED FILTERS
  // =========================================================

  const filterButtons = [
    ...document.querySelectorAll('[data-filter-target]')
  ];

  const feedCards = [
    ...document.querySelectorAll('#postFeed [data-filter-card]')
  ];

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
      const visible =
        target === 'all' ||
        card.dataset.filterCard === target;

      card.hidden = !visible;

      if (visible) {
        visibleCount += 1;
      }
    });

    // Show the filtered empty state only when posts exist
    // but none match the selected category.
    const shouldShowFilteredEmpty =
      feedCards.length > 0 &&
      visibleCount === 0;

    if (filteredEmpty) {
      filteredEmpty.hidden = !shouldShowFilteredEmpty;
    }

    const categoryNames = {
      update: 'updates',
      project: 'projects',
      question: 'questions'
    };

    if (shouldShowFilteredEmpty) {
      const categoryName =
        categoryNames[target] || 'posts';

      if (filteredEmptyTitle) {
        filteredEmptyTitle.textContent =
          `No ${categoryName} yet`;
      }

      if (filteredEmptyMessage) {
        filteredEmptyMessage.textContent =
          `There are no ${categoryName} in the feed right now. Try another category or create the first one.`;
      }
    }
  }


  // Attach filter button events.
  filterButtons.forEach(button => {
    button.setAttribute(
      'aria-pressed',
      String(button.classList.contains('active'))
    );

    button.addEventListener('click', () => {
      applyFeedFilter(
        button.dataset.filterTarget,
        button
      );
    });
  });


  // Reset feed filters.
  document.querySelectorAll('[data-reset-filter]').forEach(button => {
    button.addEventListener('click', () => {
      const allButton = filterButtons.find(
        item => item.dataset.filterTarget === 'all'
      );

      if (allButton) {
        applyFeedFilter('all', allButton);
      }
    });
  });


  // Apply the initially active filter.
  const initiallyActiveFilter = filterButtons.find(
    button => button.classList.contains('active')
  );

  if (initiallyActiveFilter) {
    applyFeedFilter(
      initiallyActiveFilter.dataset.filterTarget,
      initiallyActiveFilter
    );
  }


  // =========================================================
  // GLOBAL KEYBOARD SHORTCUTS
  // =========================================================

  document.addEventListener('keydown', event => {
    const activeElement = document.activeElement;

    const isTyping =
      activeElement &&
      ['INPUT', 'TEXTAREA'].includes(activeElement.tagName);

    if (event.key === '/' && !isTyping) {
      const search = document.querySelector('.searchbox input');

      if (search) {
        event.preventDefault();
        search.focus();
      }
    }
  });

})();
