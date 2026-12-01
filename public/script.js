(function () {
  'use strict';

  const SUPPORTED_LANGS = ['en', 'es', 'fr', 'de', 'zh', 'ja', 'ko', 'hi', 'te'];
  let translations = null;
  let currentLang = 'en';
  let allPapers = [];
  let activeTopic = 'all';

  // --- Theme Handling (synced with blog.saimadugula.com localStorage key) ---
  function getTheme() {
    return document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
  }

  function updateThemeButton() {
    const btn = document.getElementById('theme-toggle');
    if (!btn) return;
    const isDark = getTheme() === 'dark';
    btn.setAttribute('aria-pressed', String(isDark));
    const sun = btn.querySelector('.icon-sun');
    const moon = btn.querySelector('.icon-moon');
    if (sun && moon) {
      sun.style.display = isDark ? 'block' : 'none';
      moon.style.display = isDark ? 'none' : 'block';
    }
  }

  function toggleTheme() {
    const next = getTheme() === 'dark' ? 'light' : 'dark';
    if (next === 'dark') {
      document.documentElement.setAttribute('data-theme', 'dark');
    } else {
      document.documentElement.removeAttribute('data-theme');
    }
    try {
      localStorage.setItem('theme', next);
    } catch (_) {}
    updateThemeButton();
  }

  // --- i18n Translation Engine ---
  function t(key) {
    if (!translations) return null;
    const dict = translations[currentLang] || translations.en || {};
    return dict[key] || (translations.en && translations.en[key]) || null;
  }

  function applyTranslations(lang) {
    if (!translations || !translations[lang]) return;
    currentLang = lang;
    document.documentElement.setAttribute('lang', lang);

    document.querySelectorAll('[data-i18n]').forEach(function (el) {
      const key = el.getAttribute('data-i18n');
      const val = t(key);
      if (val) el.textContent = val;
    });

    document.querySelectorAll('[data-i18n-aria]').forEach(function (el) {
      const key = el.getAttribute('data-i18n-aria');
      const val = t(key);
      if (val) el.setAttribute('aria-label', val);
    });

    document.querySelectorAll('[data-i18n-alt]').forEach(function (el) {
      const key = el.getAttribute('data-i18n-alt');
      const val = t(key);
      if (val) el.setAttribute('alt', val);
    });

    if (allPapers.length > 0) {
      renderPublications();
    }
  }

  async function initI18n() {
    const select = document.getElementById('lang-select');
    if (!select) return;

    try {
      const saved = localStorage.getItem('site_lang');
      if (saved && SUPPORTED_LANGS.includes(saved)) {
        currentLang = saved;
      }
    } catch (_) {}

    select.value = currentLang;

    try {
      const res = await fetch('data/i18n.json', { cache: 'no-cache' });
      if (res.ok) {
        translations = await res.json();
        if (currentLang !== 'en') {
          applyTranslations(currentLang);
        }
      }
    } catch (_) {
      // English fallback already rendered in static HTML
    }

    select.addEventListener('change', function (e) {
      const chosen = e.target.value;
      if (!SUPPORTED_LANGS.includes(chosen)) return;
      try {
        localStorage.setItem('site_lang', chosen);
      } catch (_) {}
      if (translations) {
        applyTranslations(chosen);
      }
    });
  }

  // --- Publications Loader & Filter ---
  function formatDate(iso) {
    if (!iso) return '';
    const parts = iso.split('-');
    if (parts.length < 2) return iso;
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const m = parseInt(parts[1], 10);
    if (m >= 1 && m <= 12) {
      return months[m - 1] + ' ' + parts[0];
    }
    return parts[0];
  }

  function createEl(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined && text !== null) el.textContent = text;
    return el;
  }

  function renderPublications() {
    const list = document.getElementById('publications-list');
    if (!list || allPapers.length === 0) return;

    const filtered = activeTopic === 'all'
      ? allPapers
      : allPapers.filter(function (p) { return p.topic === activeTopic; });

    list.innerHTML = '';

    filtered.forEach(function (paper) {
      const card = createEl('article', 'pub-card');
      card.setAttribute('data-topic', paper.topic || 'other');

      const meta = createEl('div', 'pub-meta-row');
      meta.appendChild(createEl('span', 'pub-venue', paper.venue || paper.source || 'Preprint'));
      if (paper.date) {
        meta.appendChild(createEl('span', 'pub-date', formatDate(paper.date)));
      }
      if (typeof paper.citationCount === 'number' && paper.citationCount > 0) {
        const citLabel = t('citations_label') || 'citations';
        meta.appendChild(createEl('span', 'pub-citations', paper.citationCount + ' ' + citLabel));
      }
      card.appendChild(meta);

      const title = createEl('h3', 'pub-title', paper.title);
      title.setAttribute('lang', 'en');
      card.appendChild(title);

      if (Array.isArray(paper.authors) && paper.authors.length > 0) {
        card.appendChild(createEl('p', 'pub-authors', paper.authors.join(', ')));
      }

      if (paper.summary) {
        const sum = createEl('p', 'pub-summary', paper.summary);
        sum.setAttribute('lang', 'en');
        card.appendChild(sum);
      }

      if (paper.note) {
        const note = createEl('p', 'pub-note', paper.note);
        note.setAttribute('lang', 'en');
        card.appendChild(note);
      }

      const actions = createEl('div', 'pub-actions');
      const links = paper.links || {};

      function addChip(href, key, fallback) {
        if (!href) return;
        const a = createEl('a', 'chip-link', (t(key) || fallback) + ' ↗');
        a.href = href;
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        actions.appendChild(a);
      }

      addChip(links.abstract, 'btn_abstract', 'Abstract');
      addChip(links.pdf, 'btn_pdf', 'PDF');
      addChip(links.alphaXiv, 'btn_alphaxiv', 'alphaXiv');
      addChip(links.code, 'btn_code', 'Code');

      if (actions.childNodes.length > 0) {
        card.appendChild(actions);
      }

      list.appendChild(card);
    });
  }

  async function initPublications() {
    try {
      const res = await fetch('data/publications.json', { cache: 'no-cache' });
      if (!res.ok) return;
      const data = await res.json();
      if (!Array.isArray(data.papers) || data.papers.length === 0) return;

      allPapers = data.papers;

      const totalEl = document.getElementById('metric-papers-val');
      const arxivEl = document.getElementById('metric-arxiv-val');
      const citesEl = document.getElementById('metric-citations-val');
      const syncDateEl = document.getElementById('sync-date');

      if (totalEl) totalEl.textContent = String(allPapers.length);
      if (arxivEl) {
        const arxivCount = allPapers.filter(function (p) { return p.source === 'arXiv'; }).length;
        arxivEl.textContent = String(arxivCount);
      }
      if (citesEl) {
        const totalCitations = typeof data.totalCitations === 'number' && data.totalCitations > 0
          ? data.totalCitations
          : allPapers.reduce(function (acc, p) { return acc + (p.citationCount || 0); }, 0);
        citesEl.textContent = totalCitations > 0 ? String(totalCitations) : 'Live';
      }
      if (syncDateEl && data.lastSynced) {
        syncDateEl.textContent = data.lastSynced;
      }

      renderPublications();
    } catch (_) {
      // Static pre-rendered HTML cards remain visible
    }
  }

  function initFilters() {
    const buttons = document.querySelectorAll('.filter-btn');
    buttons.forEach(function (btn) {
      btn.addEventListener('click', function () {
        activeTopic = btn.getAttribute('data-filter') || 'all';
        buttons.forEach(function (b) {
          b.setAttribute('aria-pressed', b === btn ? 'true' : 'false');
        });
        if (allPapers.length > 0) {
          renderPublications();
        } else {
          document.querySelectorAll('#publications-list .pub-card').forEach(function (card) {
            const topic = card.getAttribute('data-topic');
            card.style.display = activeTopic === 'all' || topic === activeTopic ? '' : 'none';
          });
        }
      });
    });
  }

  // --- Mobile Menu ---
  function initMenu() {
    const btn = document.getElementById('menu-toggle');
    const drawer = document.getElementById('mobile-nav');
    if (!btn || !drawer) return;

    function closeDrawer() {
      drawer.classList.remove('open');
      btn.setAttribute('aria-expanded', 'false');
    }

    btn.addEventListener('click', function () {
      const isOpen = drawer.classList.toggle('open');
      btn.setAttribute('aria-expanded', String(isOpen));
    });

    drawer.querySelectorAll('a').forEach(function (a) {
      a.addEventListener('click', closeDrawer);
    });

    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && drawer.classList.contains('open')) {
        closeDrawer();
        btn.focus();
      }
    });
  }

  // --- Copy Email with Accessible Status ---
  function initCopyEmail() {
    const btn = document.getElementById('copy-email-btn');
    const status = document.getElementById('copy-status');
    if (!btn) return;

    btn.addEventListener('click', function () {
      const email = 'hello@saimadugula.com';
      const doneText = t('copied_email') || 'Copied';
      const origText = t('copy_email') || 'Copy email';

      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(email).then(function () {
          btn.textContent = doneText;
          if (status) status.textContent = email + ' ' + doneText;
          setTimeout(function () {
            btn.textContent = origText;
            if (status) status.textContent = '';
          }, 2200);
        }).catch(function () {});
      }
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    const themeBtn = document.getElementById('theme-toggle');
    if (themeBtn) {
      themeBtn.addEventListener('click', toggleTheme);
      updateThemeButton();
    }
    initMenu();
    initFilters();
    initCopyEmail();
    initI18n();
    initPublications();
  });
})();
