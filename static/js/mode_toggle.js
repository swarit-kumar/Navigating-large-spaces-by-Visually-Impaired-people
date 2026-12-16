(function () {
  'use strict';
  // UI-only switch between Normal and Developer view. It only toggles a CSS class on <body>;
  // saved routes/layouts, detection, navigation and audio logic are not touched.
  const KEY = 'navUiMode', DEFAULT = 'normal';
  const normalBtn = document.getElementById('modeNormalBtn');
  const devBtn = document.getElementById('modeDeveloperBtn');
  const live = document.getElementById('modeAnnounce');
  if (!normalBtn || !devBtn) return;
  function load() {
    try { const v = window.localStorage.getItem(KEY); if (v === 'normal' || v === 'developer') return v; } catch (e) {}
    return DEFAULT;
  }
  function save(mode) { try { window.localStorage.setItem(KEY, mode); } catch (e) {} }
  function apply(mode, announce) {
    document.body.classList.toggle('mode-normal', mode === 'normal');
    document.body.classList.toggle('mode-developer', mode === 'developer');
    normalBtn.setAttribute('aria-pressed', String(mode === 'normal'));
    devBtn.setAttribute('aria-pressed', String(mode === 'developer'));
    if (announce && live) live.textContent = (mode === 'normal' ? 'Normal' : 'Developer') + ' mode on';
  }
  normalBtn.addEventListener('click', () => { apply('normal', true); save('normal'); });
  devBtn.addEventListener('click', () => { apply('developer', true); save('developer'); });
  apply(load(), false);
})();
