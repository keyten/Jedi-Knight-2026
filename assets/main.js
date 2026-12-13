(() => {
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* starfield */
  const canvas = document.getElementById('stars');
  const ctx = canvas.getContext('2d');
  let stars = [], w = 0, h = 0, dpr = 1, scrollY = window.scrollY;

  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    w = canvas.width = innerWidth * dpr;
    h = canvas.height = innerHeight * dpr;
    const count = Math.round((innerWidth * innerHeight) / 6000);
    stars = Array.from({ length: count }, () => ({
      x: Math.random() * w,
      y: Math.random() * h,
      z: Math.random() * 0.7 + 0.15,
      t: Math.random() * Math.PI * 2,
    }));
  }

  function draw(time) {
    ctx.clearRect(0, 0, w, h);
    for (const s of stars) {
      const y = ((s.y - scrollY * dpr * s.z * 0.15) % h + h) % h;
      const tw = reduced ? 1 : 0.75 + 0.25 * Math.sin(time * 0.0006 * s.z + s.t);
      ctx.fillStyle = `rgba(220, 230, 255, ${s.z * 0.8 * tw})`;
      ctx.beginPath();
      ctx.arc(s.x, y, s.z * 1.1 * dpr, 0, Math.PI * 2);
      ctx.fill();
    }
    if (!reduced) requestAnimationFrame(draw);
  }

  resize();
  addEventListener('resize', () => { resize(); if (reduced) draw(0); });
  requestAnimationFrame(draw);

  /* nav background */
  const nav = document.getElementById('nav');
  function onScroll() {
    scrollY = window.scrollY;
    nav.classList.toggle('scrolled', scrollY > 20);
    if (reduced) draw(0);
  }
  addEventListener('scroll', onScroll, { passive: true });
  onScroll();

  /* mobile menu */
  const toggle = document.getElementById('navToggle');
  const menu = document.getElementById('navLinks');
  toggle.addEventListener('click', () => {
    toggle.setAttribute('aria-expanded', menu.classList.toggle('open'));
  });
  menu.querySelectorAll('a').forEach(a => a.addEventListener('click', () => {
    menu.classList.remove('open');
    toggle.setAttribute('aria-expanded', 'false');
  }));

  /* feature modal */
  const features = window.FEATURES || {};
  const modal = document.getElementById('modal');
  const body = document.getElementById('modalBody');
  const panel = modal.querySelector('.modal-panel');
  const prevBtn = modal.querySelector('.modal-prev');
  const nextBtn = modal.querySelector('.modal-next');
  let opener = null, currentId = null;

  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const icons = {
    image: '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="m21 16-5-5-8 8"/></svg>',
    video: '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m10 9 5 3-5 3z"/></svg>',
  };

  function mediaItem(m) {
    const cap = m.caption ? `<figcaption>${esc(m.caption)}</figcaption>` : '';
    if (m.type === 'slot') return `<div class="media-slot"><div>${icons[m.kind || 'video']}${esc(m.caption || 'Video')}</div></div>`;
    if (m.type === 'video') {
      const poster = m.poster ? ` poster="${esc(m.poster)}"` : '';
      return `<figure><video src="${esc(m.src)}"${poster} controls muted loop playsinline preload="metadata"></video>${cap}</figure>`;
    }
    if (m.type === 'youtube') return `<figure><iframe src="https://www.youtube-nocookie.com/embed/${esc(m.id)}" title="${esc(m.caption || 'Video')}" allowfullscreen loading="lazy"></iframe>${cap}</figure>`;
    return `<figure><img src="${esc(m.src)}" alt="${esc(m.caption || '')}" loading="lazy">${cap}</figure>`;
  }

  /* before/after pairs: "<name>-before.jpg" followed by "<name>-after.jpg"; still images only */
  const still = m => m && m.type === 'image' && /\.(jpe?g|png|webp)$/i.test(m.src);
  const isPair = (a, b) => still(a) && still(b) && /-before\.\w+$/i.test(a.src) &&
    b.src === a.src.replace(/-before(\.\w+)$/i, '-after$1');
  const stripLabel = (cap, word) => String(cap || '').replace(new RegExp('^(stock settings,\\s*)?' + word + '\\s*:\\s*', 'i'), (m, stock) => stock ? 'Stock settings: ' : '');

  function compareItem(a, b) {
    const before = stripLabel(a.caption, 'before'), after = stripLabel(b.caption, 'after');
    const cap = (before || after) ?
      `<figcaption>${before ? `<span><b>Before</b> ${esc(before)}</span>` : ''}${after ? `<span><b>After</b> ${esc(after)}</span>` : ''}</figcaption>` : '';
    return `<figure class="ba">
      <div class="ba-frame" style="--pos:50%">
        <img class="ba-after" src="${esc(b.src)}" alt="${esc(b.caption || 'After')}" loading="lazy" draggable="false">
        <img class="ba-before" src="${esc(a.src)}" alt="${esc(a.caption || 'Before')}" loading="lazy" draggable="false">
        <span class="ba-tag ba-tag-before" aria-hidden="true">Before</span>
        <span class="ba-tag ba-tag-after" aria-hidden="true">After</span>
        <div class="ba-handle" role="slider" tabindex="0" aria-label="Before and after divider" aria-valuemin="0" aria-valuemax="100" aria-valuenow="50"><span aria-hidden="true"></span></div>
      </div>${cap}</figure>`;
  }

  function mediaHtml(list) {
    if (!list.length) {
      const slot = (type, label) => `<div class="media-slot"><div>${icons[type]}${label}</div></div>`;
      return `<div class="media">${slot('image', 'Screenshot')}${slot('image', 'Screenshot')}${slot('video', 'Video')}</div>`;
    }
    const lead = [], pairs = [], rest = [];
    for (let i = 0; i < list.length; i++) {
      if (list[i].type === 'video' && list[i].lead) lead.push(list[i]);
      else if (isPair(list[i], list[i + 1])) { pairs.push(compareItem(list[i], list[i + 1])); i++; }
      else rest.push(list[i]);
    }
    let out = lead.length ? `<div class="media single lead-videos">${lead.map(mediaItem).join('')}</div>` : '';
    if (pairs.length) out += `<div class="media-compare">${pairs.join('')}</div>`;
    if (rest.length) {
      const cls = rest.length === 1 ? ' single' : rest.length === 2 ? ' two' : '';
      out += `<div class="media${cls}">${rest.map(mediaItem).join('')}</div>`;
    }
    return out;
  }

  function initCompare(frame) {
    const handle = frame.querySelector('.ba-handle');
    const set = pct => {
      pct = Math.max(0, Math.min(100, pct));
      frame.style.setProperty('--pos', pct + '%');
      handle.setAttribute('aria-valuenow', Math.round(pct));
    };
    const fromEvent = e => {
      const r = frame.getBoundingClientRect();
      set((e.clientX - r.left) / r.width * 100);
    };
    let dragging = false;
    frame.addEventListener('pointerdown', e => {
      if (e.button !== 0) return;
      dragging = true;
      frame.setPointerCapture(e.pointerId);
      frame.classList.add('dragging');
      fromEvent(e);
      e.preventDefault();
    });
    frame.addEventListener('pointermove', e => { if (dragging) fromEvent(e); });
    const stop = () => { dragging = false; frame.classList.remove('dragging'); };
    frame.addEventListener('pointerup', stop);
    frame.addEventListener('pointercancel', stop);
    handle.addEventListener('keydown', e => {
      const now = parseFloat(handle.getAttribute('aria-valuenow'));
      const step = e.shiftKey ? 10 : 2;
      if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') set(now - step);
      else if (e.key === 'ArrowRight' || e.key === 'ArrowUp') set(now + step);
      else if (e.key === 'Home') set(0);
      else if (e.key === 'End') set(100);
      else return;
      e.preventDefault();
      e.stopPropagation();
    });
  }

  /* prev / next: the cards of the same part of the page (graphics or Force powers), in page order */
  const cards = [...document.querySelectorAll('[data-feature]')];
  const sequence = id => {
    const card = cards.find(c => c.dataset.feature === id);
    const part = card && card.closest('section');
    return part ? cards.filter(c => c.closest('section') === part).map(c => c.dataset.feature) : [id];
  };
  function neighbours(id) {
    const seq = sequence(id), i = seq.indexOf(id);
    return { prev: i > 0 ? seq[i - 1] : null, next: i >= 0 && i < seq.length - 1 ? seq[i + 1] : null };
  }
  function setNav(btn, id) {
    btn.hidden = !id;
    if (id) btn.setAttribute('aria-label', (btn === prevBtn ? 'Previous: ' : 'Next: ') + features[id].title);
    btn.title = id ? features[id].title : '';
  }

  function open(id, el) {
    const f = features[id];
    if (!f) return;
    if (el !== undefined) opener = el || null;
    currentId = id;
    const multi = f.sections.length > 1;
    const badges = (f.rend2 ? `<span class="badge badge-rend2" title="${esc(f.rend2)}">Rend2</span>` : '') +
      (f.mod ? '<span class="badge badge-mod">For mod authors</span>' : '');
    body.querySelectorAll('video').forEach(v => v.pause());
    body.innerHTML =
      `<p class="modal-group">${esc(f.group)}</p>` +
      `<h2 id="modalTitle">${esc(f.title)}</h2>` +
      (badges ? `<p class="modal-badges">${badges}${f.rend2 ? `<span class="badge-note">${esc(f.rend2)}</span>` : ''}</p>` : '') +
      (f.cvar ? `<p class="modal-cvar"><code>${esc(f.cvar)}</code></p>` : '') +
      mediaHtml(f.media) +
      `<div class="doc">${f.sections.map(s => `<section>${multi ? `<h3>${esc(s.title)}</h3>` : ''}${s.html}</section>`).join('')}</div>`;
    body.querySelectorAll('.ba-frame').forEach(initCompare);
    const n = neighbours(id);
    setNav(prevBtn, n.prev);
    setNav(nextBtn, n.next);
    const wasHidden = modal.hidden;
    modal.hidden = false;
    document.body.classList.add('modal-open');
    panel.scrollTop = 0;
    if (wasHidden) modal.querySelector('.modal-close').focus();
    if (location.hash !== '#f/' + id) history.replaceState(null, '', '#f/' + id);
  }

  function step(dir) {
    if (!currentId) return;
    const n = neighbours(currentId);
    const id = dir < 0 ? n.prev : n.next;
    if (!id) return;
    open(id);
    // keep the opener in step, so closing returns focus to the card being shown
    const card = cards.find(c => c.dataset.feature === id);
    if (card) opener = card;
  }

  function close() {
    if (modal.hidden) return;
    modal.hidden = true;
    currentId = null;
    document.body.classList.remove('modal-open');
    body.querySelectorAll('video').forEach(v => v.pause());
    history.replaceState(null, '', location.pathname + location.search);
    if (opener) opener.focus({ preventScroll: false });
  }

  cards.forEach(card => {
    card.addEventListener('click', e => { if (!e.target.closest('a')) open(card.dataset.feature, card); });
    card.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(card.dataset.feature, card); }
    });
  });
  modal.addEventListener('click', e => { if (e.target.closest('[data-close]')) close(); });
  prevBtn.addEventListener('click', () => step(-1));
  nextBtn.addEventListener('click', () => step(1));
  addEventListener('keydown', e => {
    if (modal.hidden) return;
    if (e.key === 'Escape') close();
    // arrows page through the cards, unless a slider, video or text field has focus
    const t = document.activeElement;
    const busy = t && (t.matches('input, textarea, select, video, iframe, [role="slider"]'));
    if (!busy && !e.altKey && !e.ctrlKey && !e.metaKey) {
      if (e.key === 'ArrowLeft') { e.preventDefault(); step(-1); }
      if (e.key === 'ArrowRight') { e.preventDefault(); step(1); }
    }
    if (e.key === 'Tab') {
      const focusable = [...modal.querySelectorAll('.modal-panel button, .modal-panel a[href], .modal-panel video, .modal-panel iframe, .modal-panel [role="slider"], .modal-nav:not([hidden])')];
      const first = focusable[0], last = focusable[focusable.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  });

  /* swipe left / right on touch screens, outside the before/after sliders */
  let touch = null;
  panel.addEventListener('touchstart', e => {
    touch = e.touches.length === 1 && !e.target.closest('.ba-frame, video, iframe') ?
      { x: e.touches[0].clientX, y: e.touches[0].clientY } : null;
  }, { passive: true });
  panel.addEventListener('touchend', e => {
    if (!touch) return;
    const dx = e.changedTouches[0].clientX - touch.x, dy = e.changedTouches[0].clientY - touch.y;
    touch = null;
    if (Math.abs(dx) > 70 && Math.abs(dx) > 2 * Math.abs(dy)) step(dx < 0 ? 1 : -1);
  }, { passive: true });

  const fromHash = () => {
    const m = location.hash.match(/^#f\/([\w\/-]+)$/);
    if (m && features[m[1]]) open(m[1], document.querySelector(`[data-feature="${m[1]}"]`));
  };
  addEventListener('hashchange', fromHash);
  fromHash();
})();
