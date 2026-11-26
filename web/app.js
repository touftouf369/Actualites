/* Brief du Matin — interface (servie par GitHub Pages, affichée dans l'appli Android). */
(() => {
  const $ = (id) => document.getElementById(id);
  const bridge = window.Android || null; // pont natif fourni par l'appli Android

  const store = {
    get(key, fallback) {
      try { const v = localStorage.getItem(key); return v === null ? fallback : JSON.parse(v); } catch { return fallback; }
    },
    set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* stockage indisponible */ } },
  };

  let dates = [];
  let pos = 0; // 0 = brief le plus récent, 1 = la veille, etc.
  let current = null;
  const closedThemes = new Set(store.get('closedThemes', []));
  const closedItems = new Set();
  const hiddenThemes = new Set(store.get('hiddenThemes', []));

  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const chevron = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg>';

  function todayISO() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }
  function dayLabel(iso) {
    const d = new Date(iso + 'T12:00:00');
    const txt = d.toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' });
    const diff = Math.round((new Date(todayISO() + 'T12:00:00') - d) / 86400000);
    if (diff === 0) return `Aujourd'hui · ${txt}`;
    if (diff === 1) return `Hier · ${txt}`;
    return txt;
  }

  async function getJSON(path) {
    const res = await fetch(path, { cache: 'no-store' });
    if (!res.ok) throw new Error(res.status);
    return res.json();
  }

  async function loadIndex() {
    try {
      dates = (await getJSON('data/index.json')).dates || [];
      store.set('dates', dates);
    } catch {
      dates = store.get('dates', []);
    }
  }

  async function loadBrief(direction) {
    $('status').textContent = '';
    if (!dates.length) { $('status').textContent = "Aucun brief disponible pour l'instant. Le premier arrivera demain matin."; return; }
    const date = dates[pos];
    let doc = null;
    try {
      doc = await getJSON(`data/${date}.json`);
      store.set('brief:' + date, doc);
    } catch {
      doc = store.get('brief:' + date, null);
      if (!doc) { $('status').textContent = 'Hors ligne : ce brief n’a pas encore été téléchargé.'; return; }
    }
    current = doc;
    const el = $('brief');
    if (direction) {
      el.classList.add(direction > 0 ? 'slide-right' : 'slide-left');
      await new Promise((r) => setTimeout(r, 180));
    }
    render();
    el.classList.remove('slide-right', 'slide-left');
    window.scrollTo({ top: 0 });
  }

  function itemHTML(it, key) {
    const closed = closedItems.has(key) ? ' closed' : '';
    const src = (it.sources || []).map((s) => `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a>`).join('');
    return `<article class="item${closed}" data-item="${esc(key)}">
      <button class="item-head" aria-expanded="${!closed}"><span>${esc(it.title)}</span>${chevron}</button>
      <div class="item-body"><p>${esc(it.summary)}</p>${it.perspective ? `<p class="perspective"><b>Regard critique</b>${esc(it.perspective)}</p>` : ''}<div class="sources">${src}</div></div>
    </article>`;
  }

  function themeHTML(t) {
    const closed = closedThemes.has(t.id) ? ' closed' : '';
    const n = t.items.length;
    const words = t.items.reduce((a, i) => a + i.summary.split(/\s+/).length, 0);
    const meta = `${n} sujet${n > 1 ? 's' : ''} · ${Math.max(1, Math.round(words / 180))} min`;
    return `<section class="card theme${closed}" data-theme="${esc(t.id)}">
      <button class="theme-head" aria-expanded="${!closed}">
        <span class="dot" style="background:${esc(t.color)}"></span>
        <span class="theme-title"><b>${esc(t.name)}</b><small>${meta}</small></span>
        <span class="chev">${chevron}</span>
      </button>
      <div class="theme-body">${t.items.map((it, i) => itemHTML(it, `${t.id}-${i}`)).join('')}</div>
    </section>`;
  }

  function render() {
    const doc = current;
    const isLatest = pos === 0;
    $('hero').classList.toggle('past', !isLatest);
    syncBars();
    $('dateLabel').textContent = dayLabel(doc.date);
    $('headline').textContent = isLatest ? greeting() : 'Le brief de ce jour-là';
    $('readTime').textContent = `${doc.reading_minutes} min de lecture`;
    const themes = [{ id: 'top', name: 'À la une', color: 'var(--ink)', items: doc.top || [] }, ...doc.themes]
      .filter((t) => t.items.length && !hiddenThemes.has(t.id));
    $('themeCount').textContent = `${themes.length} thèmes · sans politique`;

    let html = '';
    themes.forEach((t, i) => {
      html += themeHTML(t);
      if (i === 0 && doc.figure && doc.figure.value && doc.figure.value !== '—') {
        html += `<section class="card figure"><span class="label">Le chiffre du jour</span>
          <span class="value">${esc(doc.figure.value)}</span><p>${esc(doc.figure.explanation)}</p></section>`;
      }
    });
    html += `<div class="done"><b>Vous êtes à jour</b>${isLatest ? 'Prochain brief demain matin' : 'Glissez vers la gauche pour revenir'}</div>`;
    $('brief').innerHTML = html;

    $('prevBtn').hidden = pos >= dates.length - 1;
    $('nextBtn').hidden = pos === 0;
    $('prevBtn').textContent = pos === 0 ? '‹ Brief d’hier' : '‹ Jour précédent';
    $('hint').textContent = pos === 0
      ? 'Glissez vers la droite pour voir l’actualité de la veille.'
      : 'Glissez vers la gauche pour revenir au brief plus récent.';
    updateToggleAll();
    $('weather').hidden = !(isLatest && store.get('weatherOn', true) && $('weather').dataset.ready === '1');
  }

  function greeting() {
    const h = new Date().getHours();
    return h < 18 ? 'Bonjour, voici votre brief' : 'Bonsoir, voici le brief du jour';
  }

  function updateToggleAll() {
    const ids = [...document.querySelectorAll('[data-theme]')].map((e) => e.dataset.theme);
    const allClosed = ids.length && ids.every((id) => closedThemes.has(id));
    $('toggleAllBtn').textContent = allClosed ? 'Tout déplier' : 'Tout réduire';
  }

  // Ouvrir / réduire un thème ou un sujet
  $('brief').addEventListener('click', (e) => {
    const th = e.target.closest('.theme-head');
    if (th) {
      const sec = th.parentElement, id = sec.dataset.theme;
      sec.classList.toggle('closed');
      const closed = sec.classList.contains('closed');
      th.setAttribute('aria-expanded', String(!closed));
      closed ? closedThemes.add(id) : closedThemes.delete(id);
      store.set('closedThemes', [...closedThemes]);
      updateToggleAll();
      return;
    }
    const ih = e.target.closest('.item-head');
    if (ih) {
      const art = ih.parentElement, key = art.dataset.item;
      art.classList.toggle('closed');
      const closed = art.classList.contains('closed');
      ih.setAttribute('aria-expanded', String(!closed));
      closed ? closedItems.add(key) : closedItems.delete(key);
    }
  });

  $('toggleAllBtn').addEventListener('click', () => {
    const secs = [...document.querySelectorAll('[data-theme]')];
    const allClosed = secs.every((s) => closedThemes.has(s.dataset.theme));
    secs.forEach((s) => {
      const id = s.dataset.theme;
      allClosed ? closedThemes.delete(id) : closedThemes.add(id);
      s.classList.toggle('closed', !allClosed);
    });
    store.set('closedThemes', [...closedThemes]);
    updateToggleAll();
  });

  // Navigation entre les jours : swipe à droite = veille
  function go(delta) {
    const next = pos + delta;
    if (next < 0 || next >= dates.length) return;
    pos = next;
    loadBrief(delta);
  }
  $('prevBtn').addEventListener('click', () => go(1));
  $('nextBtn').addEventListener('click', () => go(-1));

  let sx = 0, sy = 0, tracking = false;
  document.addEventListener('touchstart', (e) => {
    if (!$('settings').hidden || e.touches.length !== 1) return;
    sx = e.touches[0].clientX; sy = e.touches[0].clientY; tracking = true;
  }, { passive: true });
  document.addEventListener('touchend', (e) => {
    if (!tracking) return;
    tracking = false;
    const t = e.changedTouches[0];
    const dx = t.clientX - sx, dy = t.clientY - sy;
    if (Math.abs(dx) < 70 || Math.abs(dy) > Math.abs(dx) * 0.6) return;
    go(dx > 0 ? 1 : -1);
  }, { passive: true });

  $('refreshBtn').addEventListener('click', async () => { await loadIndex(); pos = 0; loadBrief(0); loadWeather(); });

  // Météo : Open-Meteo, position arrondie, rien n'est envoyé ailleurs
  const WMO = (c) => (c === 0 ? 'Ensoleillé' : c <= 2 ? 'Éclaircies' : c === 3 ? 'Couvert' : c <= 48 ? 'Brouillard'
    : c <= 67 ? 'Pluie' : c <= 77 ? 'Neige' : c <= 82 ? 'Averses' : c <= 86 ? 'Averses de neige' : 'Orages');
  function loadWeather() {
    if (!store.get('weatherOn', true) || !navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(async (p) => {
      const lat = p.coords.latitude.toFixed(1), lon = p.coords.longitude.toFixed(1);
      try {
        const w = await getJSON(`https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}`
          + '&current=temperature_2m,weather_code&daily=temperature_2m_min,temperature_2m_max'
          + '&hourly=precipitation_probability&forecast_days=1&timezone=auto');
        const hour = new Date().getHours();
        const rainIdx = w.hourly.precipitation_probability.findIndex((v, i) => i >= hour && v >= 50);
        const el = $('weather');
        el.innerHTML = `<svg role="img" aria-label="Météo" viewBox="0 0 24 24"><path d="M12 3v2M5.6 5.6l1.4 1.4M3 12h2M18.4 5.6 17 7"/><path d="M8 12a4 4 0 0 1 7.5-2"/><path d="M17.5 20H8a4 4 0 1 1 .9-7.9A5 5 0 0 1 18 13.5a3.3 3.3 0 0 1-.5 6.5z"/></svg>
          <div class="grow"><small>Météo du jour</small><span class="big">${Math.round(w.current.temperature_2m)}° <small>${WMO(w.current.weather_code)}</small></span></div>
          <div class="right"><span>Min ${Math.round(w.daily.temperature_2m_min[0])}° · Max ${Math.round(w.daily.temperature_2m_max[0])}°</span>
          <span class="alert">${rainIdx >= 0 ? `Pluie vers ${rainIdx}h` : 'Pas de pluie prévue'}</span></div>`;
        el.dataset.ready = '1';
        el.hidden = pos !== 0;
      } catch { /* météo indisponible : on n'affiche rien */ }
    }, () => {}, { enableHighAccuracy: false, maximumAge: 3 * 3600 * 1000, timeout: 15000 });
  }

  // Réglages
  function openSettings() {
    const sched = bridge ? JSON.parse(bridge.getSchedule()) : store.get('schedule', { hour: 8, minute: 0, weekend: true });
    const hhmm = `${String(sched.hour).padStart(2, '0')}:${String(sched.minute).padStart(2, '0')}`;
    document.querySelectorAll('#times button').forEach((b) => b.classList.toggle('on', b.dataset.time === hhmm));
    $('customTime').value = hhmm;
    $('weekend').checked = !!sched.weekend;
    $('nativeNote').hidden = !!bridge;
    $('fontSize').value = String(store.get('fontSize', 15));
    $('themeMode').value = store.get('themeMode', 'auto');
    $('weatherOn').checked = store.get('weatherOn', true);
    const names = current ? [{ id: 'top', name: 'À la une' }, ...current.themes] : [];
    $('themeToggles').innerHTML = names.map((t) => `<label class="row"><span>${esc(t.name)}</span>
      <input type="checkbox" data-hide="${esc(t.id)}" ${hiddenThemes.has(t.id) ? '' : 'checked'}></label>`).join('');
    $('versionInfo').textContent = bridge ? `Application version ${bridge.appVersion()}` : '';
    $('settings').hidden = false;
  }
  function saveSchedule(hhmm) {
    const [hour, minute] = hhmm.split(':').map(Number);
    const sched = { hour, minute, weekend: $('weekend').checked };
    store.set('schedule', sched);
    if (bridge) bridge.setSchedule(hour, minute, sched.weekend);
    document.querySelectorAll('#times button').forEach((b) => b.classList.toggle('on', b.dataset.time === hhmm));
    $('customTime').value = hhmm;
  }
  $('settingsBtn').addEventListener('click', openSettings);
  $('closeSettings').addEventListener('click', () => { $('settings').hidden = true; render(); });
  $('settings').addEventListener('click', (e) => { if (e.target.id === 'settings') { $('settings').hidden = true; render(); } });
  $('times').addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) saveSchedule(b.dataset.time); });
  $('customTime').addEventListener('change', (e) => e.target.value && saveSchedule(e.target.value));
  $('weekend').addEventListener('change', () => saveSchedule($('customTime').value || '08:00'));
  $('fontSize').addEventListener('change', (e) => applyFont(Number(e.target.value)));
  $('weatherOn').addEventListener('change', (e) => { store.set('weatherOn', e.target.checked); if (e.target.checked) loadWeather(); });
  $('themeToggles').addEventListener('change', (e) => {
    const id = e.target.dataset.hide;
    if (!id) return;
    e.target.checked ? hiddenThemes.delete(id) : hiddenThemes.add(id);
    store.set('hiddenThemes', [...hiddenThemes]);
  });
  // Thème clair / sombre
  const darkQuery = window.matchMedia('(prefers-color-scheme: dark)');
  function applyTheme(mode) {
    store.set('themeMode', mode);
    if (mode === 'auto') document.documentElement.removeAttribute('data-theme');
    else document.documentElement.dataset.theme = mode;
    syncBars();
  }
  function syncBars() {
    // Couleur de la barre d'état Android assortie à l'en-tête
    requestAnimationFrame(() => {
      const css = getComputedStyle(document.documentElement);
      const isDark = css.colorScheme.trim() === 'dark';
      const hero = getComputedStyle($('hero')).backgroundColor;
      document.querySelector('meta[name=theme-color]').setAttribute('content', hero);
      if (bridge && bridge.setBars) bridge.setBars(hero, css.getPropertyValue('--bg').trim(), isDark);
    });
  }
  darkQuery.addEventListener('change', syncBars);
  $('themeMode').addEventListener('change', (e) => applyTheme(e.target.value));

  function applyFont(px) { store.set('fontSize', px); document.documentElement.style.setProperty('--fs', px + 'px'); }

  // Bouton retour Android
  window.briefBack = () => {
    if (!$('settings').hidden) { $('settings').hidden = true; render(); return true; }
    if (pos > 0) { go(-1); return true; }
    return false;
  };

  applyFont(store.get('fontSize', 15));
  applyTheme(store.get('themeMode', 'auto'));
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
  loadIndex().then(() => loadBrief(0));
  loadWeather();
})();
