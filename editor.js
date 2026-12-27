// PRESENTER Editor
(() => {
'use strict';
const h = (tag, cls, text, parent) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; if (parent) parent.append(e); return e; };
const $ = id => document.getElementById(id);
const clone = o => JSON.parse(JSON.stringify(o));
const uid = p => (p || 'e') + Math.random().toString(16).slice(2, 8);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const getp = (o, path) => path.split('.').reduce((a, k) => (a == null ? a : a[k]), o);
function setp(o, path, v) { const ks = path.split('.'); let a = o; while (ks.length > 1) { const k = ks.shift(); a = a[k] = a[k] || {}; } a[ks[0]] = v; }

async function api(method, url, body) {
  const r = await fetch(url, { method, headers: body !== undefined ? { 'Content-Type': 'application/json' } : {}, body: body !== undefined ? JSON.stringify(body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}

let M, P, C, MEDIA = [];
let tab = 'slides', selSlide = null, selEl = null, propTab = 'element';
let history = [], future = [], saveTimer = null, saving = false, snapOn = true, lastTouch = { k: '', t: 0 };
let scale = 1, clip = null;
// Speicherstand: rev = Zähler jeder Änderung, savedRev = zuletzt auf der Platte, committedRev = zuletzt als Verlaufseintrag
let rev = 0, savedRev = 0, committedRev = 0, HEAD = null, saveQ = Promise.resolve(), pendingNote = '';
let autoSave = false; try { autoSave = localStorage.getItem('praesi_autosave') === '1'; } catch (e) {}
const main = $('main');

// ───────── Status / Speichern / Verlauf ─────────
const setStatus = (t, bad) => {
  const s = $('status');
  if (!bad && /gespeichert|gesichert/i.test(t) && !/ungespeichert/i.test(t) && rev !== savedRev) t += ' · Folien ungespeichert';
  s.textContent = t; s.style.color = bad ? 'var(--bad)' : '';
};
// Änderung vermerken. Gespeichert wird NUR per Knopf/Strg+S – oder, wenn „Auto“ an ist, still im Hintergrund (ohne Verlaufseintrag).
function markDirty() {
  rev++; setStatus('Ungespeichert …'); updateSaveBtn();
  clearTimeout(saveTimer); saveTimer = null;
  if (autoSave) saveTimer = setTimeout(save, 1200);
}
// Alle Speichervorgänge laufen nacheinander (vorher konnten sich zwei Anfragen überholen)
function queued(job) { const p = saveQ.then(job, job); saveQ = p.catch(() => {}); return p; }
// Auto-Speichern: schreibt project.json, ohne offene Player neu zu laden und ohne Verlaufseintrag
async function save() {
  clearTimeout(saveTimer); saveTimer = null;
  let mine = rev;
  try {
    saving = true;
    await queued(async () => { mine = rev; await api('PUT', '/api/project?quiet=1', P); });
    savedRev = Math.max(savedRev, mine);
    setStatus(rev === mine ? 'Automatisch gesichert ✓' : 'Ungespeichert …');
  } catch (e) { setStatus('Fehler: ' + e.message, true); }
  saving = false; updateSaveBtn();
}
const flush = async () => { if (saveTimer) await save(); await saveQ; };
const fmtTs = ts => { const d = new Date(ts); return isNaN(d) ? String(ts || '') : d.toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' }); };
function updateSaveBtn() {
  const b = $('saveBtn'); if (!b) return;
  const un = rev !== committedRev;
  b.classList.toggle('dirty', un); b.textContent = un ? '💾 Speichern ●' : '💾 Speichern';
}
// „Speichern“ = Verlaufseintrag mit Notiz (wie ein Commit)
function openCommit() {
  const a = document.activeElement; if (a && a !== document.body && a.blur) a.blur();   // laufende Texteingabe zuerst übernehmen
  if (!$('modal').hidden) return;
  if (rev === committedRev && !pendingNote) { setStatus('Keine Änderungen seit dem letzten Speichern'); return; }
  let inp;
  modal(`<h3>💾 Speichern</h3><p class="hint">Kurze Notiz, was du geändert hast (optional). Sie erscheint mit deinem Namen und der Uhrzeit im Tab „Verlauf“.</p>
    <input id="cmNote" style="width:100%" maxlength="200" placeholder="z. B. Titelfolie überarbeitet" autocomplete="off">`,
    [['Speichern', () => commitNow(inp.value)], ['Abbrechen']]);
  inp = $('cmNote'); inp.value = pendingNote; inp.focus(); inp.select();
  inp.onkeydown = e => {
    if (e.key === 'Enter') { e.preventDefault(); $('modal').hidden = true; commitNow(inp.value); }
    else if (e.key === 'Escape') $('modal').hidden = true;
  };
}
async function commitNow(note, force) {
  clearTimeout(saveTimer); saveTimer = null;
  setStatus('Speichere …');
  try {
    const j = await queued(async () => {
      const mine = rev;
      const r = await fetch('/api/commit', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ project: P, note: note || '', base: HEAD, force: !!force }) });
      const j = await r.json().catch(() => ({}));
      if (r.status === 409 && j.conflict) return { conflict: j.conflict };
      if (!r.ok) throw new Error(j.error || r.statusText);
      return Object.assign({ mine }, j);
    });
    if (j.conflict) {
      const c = j.conflict;
      if (confirm(`${c.author} hat am ${fmtTs(c.ts)} gespeichert („${c.note || 'ohne Notiz'}“), seit du diese Präsentation geöffnet hast.\n\nOK = trotzdem speichern (überschreibt diese Änderungen; sie bleiben im Verlauf abrufbar)\nAbbrechen = nicht speichern`)) return commitNow(note, true);
      setStatus('Nicht gespeichert (Konflikt)', true); return;
    }
    HEAD = j.head; savedRev = committedRev = j.mine; pendingNote = '';
    setStatus(j.entry ? 'Gespeichert ✓ – Eintrag im Verlauf' : 'Gespeichert ✓ (keine Änderungen)');
    updateSaveBtn(); if (tab === 'history') render();
  } catch (e) { setStatus('Fehler: ' + e.message, true); }
}
// Vor Projektwechsel/Export: ungespeicherte Änderungen nicht stillschweigend verlieren
async function ensureSaved(reason) {
  await flush();
  if (rev === savedRev && rev === committedRev) return;
  if (rev === savedRev && autoSave) return;   // liegt schon auf der Platte
  const q = reason === 'export' ? 'Es gibt ungespeicherte Änderungen.\n\nOK = erst speichern, dann exportieren\nAbbrechen = letzten gespeicherten Stand exportieren'
    : 'Es gibt ungespeicherte Änderungen.\n\nOK = jetzt speichern\nAbbrechen = Änderungen verwerfen';
  if (confirm(q)) await commitNow(pendingNote || '');
}
// Vorschau: zeigt auch den noch ungespeicherten Stand (ohne zu speichern, ohne dass offene Player neu laden)
async function previewNow() {
  const base = '/?preview=1&slide=' + encodeURIComponent(selSlide || '');
  if (rev === savedRev && !saveTimer) { window.open(base, 'praesi_preview'); return; }
  const w = window.open('', 'praesi_preview'), was = $('status').textContent;
  setStatus('Vorschau wird vorbereitet …');
  try { await queued(() => api('PUT', '/api/draft', P)); } catch (e) { setStatus('Vorschau: ' + e.message, true); return; }
  setStatus(was);
  if (w) { w.location.href = base + '&draft=1'; w.focus(); } else window.open(base + '&draft=1', 'praesi_preview');
}
// Alte Variante: gespeicherten Stand zeigen (Umschalt+Klick auf „Vorschau“)
async function previewSaved() { await flush(); window.open('/?preview=1&slide=' + encodeURIComponent(selSlide || ''), 'praesi_preview'); }
function buildSaveUi() {
  if ($('saveBtn')) return;
  const ab = h('button', autoSave ? 'on' : '', autoSave ? '⏱ Auto: an' : '⏱ Auto: aus'); ab.id = 'autoBtn';
  ab.title = 'Auto-Speichern: sichert still im Hintergrund (ohne Verlaufseintrag). Aus = nur per „Speichern“.';
  ab.onclick = () => {
    autoSave = !autoSave; try { localStorage.setItem('praesi_autosave', autoSave ? '1' : '0'); } catch (e) {}
    ab.className = autoSave ? 'on' : ''; ab.textContent = autoSave ? '⏱ Auto: an' : '⏱ Auto: aus';
    if (autoSave && rev !== savedRev) { clearTimeout(saveTimer); saveTimer = setTimeout(save, 300); } else if (!autoSave) { clearTimeout(saveTimer); saveTimer = null; }
  };
  const sb = h('button', 'primary', '💾 Speichern'); sb.id = 'saveBtn'; sb.title = 'Speichern mit Notiz (Strg+S)'; sb.onclick = openCommit;
  $('status').before(ab, sb); updateSaveBtn();
  $('preview').title = 'Vorschau der aktuellen Folie – auch mit ungespeicherten Änderungen (Umschalt+Klick: gespeicherter Stand)';
}
// Strg+S überall im Editor (auch in Eingabefeldern); der Python-Tab behandelt Strg+S selbst
addEventListener('keydown', e => {
  if (!(e.ctrlKey || e.metaKey) || e.altKey || e.key.toLowerCase() !== 's' || e.defaultPrevented) return;
  e.preventDefault(); openCommit();
});
// Warnung, falls ungespeicherte Änderungen noch nicht auf der Platte liegen
addEventListener('beforeunload', e => { if (rev !== savedRev) { e.preventDefault(); e.returnValue = ''; } });
addEventListener('praesi:discard', () => { savedRev = committedRev = rev; clearTimeout(saveTimer); saveTimer = null; });
function pushHistory() { history.push(JSON.stringify(P)); if (history.length > 120) history.shift(); future = []; }
function touch(k) { const n = Date.now(); if (lastTouch.k !== k || n - lastTouch.t > 1500) pushHistory(); lastTouch = { k, t: n }; }
function restore(json) { P = JSON.parse(json); if (!P.slides.some(s => s.id === selSlide)) selSlide = (order()[0] || P.slides[0] || {}).id; selEl = null; markDirty(); render(); }
function undo() { if (!history.length) return; future.push(JSON.stringify(P)); restore(history.pop()); }
function redo() { if (!future.length) return; history.push(JSON.stringify(P)); restore(future.pop()); }

// ───────── Daten-Helfer ─────────
const order = () => P.slides.filter(s => s.pos).sort((a, b) => a.pos.r - b.pos.r || a.pos.c - b.pos.c);
const idxOf = s => { const i = order().indexOf(s); return i < 0 ? 0 : i + 1; };
const curSlide = () => P.slides.find(s => s.id === selSlide);
const curEl = () => { const s = curSlide(); return s && s.elements.find(e => e.id === selEl); };
const slideLabel = s => `${idxOf(s) || '–'} · ${s.name}`;
const mediaOf = kinds => MEDIA.filter(m => kinds.includes(m.kind));
const slideAt = (c, r) => P.slides.find(s => s.pos && s.pos.c === c && s.pos.r === r);

function freeCell() {
  for (let r = 0; r < P.grid.rows; r++) for (let c = 0; c < P.grid.cols; c++) if (!slideAt(c, r)) return { c, r };
  P.grid.rows++; return { c: 0, r: P.grid.rows - 1 };
}
function addSlide(copyOf) {
  pushHistory();
  const s = copyOf ? clone(copyOf) : clone(M.newSlide);
  s.id = uid('s'); s.pos = freeCell();
  s.name = copyOf ? copyOf.name + ' (Kopie)' : 'Folie ' + (P.slides.length + 1);
  s.elements.forEach(e => e.id = uid());
  P.slides.push(s); selSlide = s.id; selEl = null; markDirty(); render();
}
function deleteSlide() {
  const s = curSlide(); if (!s || P.slides.length < 2) return;
  if (!confirm(`Folie „${s.name}“ löschen?`)) return;
  pushHistory();
  P.slides = P.slides.filter(x => x !== s);
  if (P.start === s.id) P.start = (order()[0] || P.slides[0]).id;
  selSlide = (order()[0] || P.slides[0]).id; selEl = null; markDirty(); render();
}

// ───────── Render-Cache (serverseitiger Renderer) ─────────
const RC = new Map();
async function renderHtml(s) {
  const key = idxOf(s) + '|' + order().length + '|' + JSON.stringify(s);
  if (RC.has(key)) return RC.get(key);
  const p = api('POST', '/api/render', { slide: s }).then(j => j.html).catch(() => '');
  RC.set(key, p);
  if (RC.size > 400) RC.delete(RC.keys().next().value);
  return p;
}
function thumb(s, parent) {
  const t = h('div', 'thumb', null, parent), tin = h('div', 'tin', null, t);
  tin.style.width = P.stage.w + 'px'; tin.style.height = P.stage.h + 'px';
  renderHtml(s).then(html => { tin.innerHTML = html; fitThumb(t); });
  requestAnimationFrame(() => fitThumb(t));
  return t;
}
function fitThumb(t) {
  const w = t.clientWidth; if (!w) return;
  t.style.height = (w * P.stage.h / P.stage.w) + 'px';
  t.firstElementChild.style.transform = `scale(${w / P.stage.w})`;
}

// ───────── Formular-Bausteine ─────────
function colorField(f, obj, set) {
  const box = h('div', 'swatches');
  const cur = getp(obj, f.k);
  [...M.tokens, ...M.extraColors].forEach(([tok, label]) => {
    const b = h('button', 'swatch' + (cur === tok ? ' sel' : '') + (tok === 'transparent' ? ' tr' : ''), null, box);
    b.title = label;
    if (tok !== 'transparent') b.style.background = M.tokens.some(t => t[0] === tok) ? `var(--c-${tok})` : tok;
    b.onclick = () => { set(tok); box.querySelectorAll('.swatch').forEach(x => x.classList.remove('sel')); b.classList.add('sel'); };
  });
  return box;
}
function mediaField(f, obj, set, rerender) {
  const box = h('div'), val = getp(obj, f.k) || '';
  const sel = h('select', null, null, box);
  const isUrl = /^https?:/i.test(val);
  const opts = [['', '— keine —'], ...mediaOf(f.kinds).map(m => [m.name, m.name])];
  if (val && !isUrl && !opts.some(o => o[0] === val)) opts.push([val, val + ' (fehlt)']);
  opts.push(['__url', 'Externe URL …']);
  opts.forEach(([v, l]) => { const o = h('option', null, l, sel); o.value = v; });
  sel.value = isUrl ? '__url' : val;
  const url = h('input', null, null, box); url.placeholder = 'https://…'; url.style.display = isUrl ? '' : 'none'; url.style.marginTop = '4px'; url.value = isUrl ? val : '';
  sel.onchange = () => { if (sel.value === '__url') { url.style.display = ''; url.focus(); } else { url.style.display = 'none'; set(sel.value); } };
  url.oninput = () => set(url.value);
  const up = h('button', null, '⬆ Hochladen', box); up.style.marginTop = '4px';
  up.onclick = () => pickFiles(f.kinds.map(k => ({ image: 'image/*', video: 'video/*', audio: 'audio/*' }[k])).join(','), false, async files => {
    const r = await uploadFiles(files); if (r[0]) { set(r[0].name); rerender && rerender(); }
  });
  return box;
}
function row(f, obj, onchange, rerender) {
  const wrap = h('div', 'row' + (f.t === 'textarea' ? ' full' : ''));
  if (f.t !== 'textarea') h('span', 'lbl', f.label, wrap); else h('span', 'lbl', f.label, wrap);
  const set = v => { touch(f.k); setp(obj, f.k, v); onchange(f); };
  const val = getp(obj, f.k);
  let c;
  switch (f.t) {
    case 'textarea': c = h('textarea'); c.rows = f.rows || 4; c.value = val ?? ''; c.spellcheck = false; c.oninput = () => set(c.value); break;
    case 'number': c = h('input'); c.type = 'number'; ['min', 'max', 'step'].forEach(a => f[a] != null && (c[a] = f[a])); if (f.step == null) c.step = 1;
      c.value = val ?? 0; c.oninput = () => { const v = parseFloat(c.value); if (!isNaN(v)) set(v); }; break;
    case 'range': { c = h('div'); const r = h('input', null, null, c); r.type = 'range'; r.min = f.min; r.max = f.max; r.step = f.step; r.value = val ?? 1;
      const o = h('span', 'hint', String(r.value), c); r.oninput = () => { o.textContent = r.value; set(parseFloat(r.value)); }; break; }
    case 'select': c = h('select'); f.opts.forEach(([v, l]) => { const o = h('option', null, l, c); o.value = v; }); c.value = String(val); c.onchange = () => set(c.value); break;
    case 'bool': c = h('input'); c.type = 'checkbox'; c.checked = !!val; c.onchange = () => set(c.checked); break;
    case 'color': c = colorField(f, obj, set); break;
    case 'media': c = mediaField(f, obj, set, rerender); break;
    default: c = h('input'); c.value = val ?? ''; c.spellcheck = false; c.oninput = () => set(c.value);
  }
  wrap.append(c);
  if (f.hint) h('small', null, f.hint, wrap);
  return wrap;
}
function form(fields, obj, onchange, rerender) { const b = h('div'); fields.forEach(f => b.append(row(f, obj, onchange, rerender))); return b; }

// ───────── Medien ─────────
function pickFiles(accept, multiple, cb) {
  const i = h('input'); i.type = 'file'; i.accept = accept || ''; i.multiple = !!multiple;
  i.onchange = () => cb([...i.files]); i.click();
}
async function uploadFiles(files) {
  const out = [];
  for (const f of files) {
    setStatus('Lade hoch: ' + f.name);
    try {
      const r = await fetch('/api/upload?name=' + encodeURIComponent(f.name), { method: 'POST', body: f });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error);
      out.push(j);
    } catch (e) { alert(`„${f.name}“: ${e.message}`); }
  }
  MEDIA = await api('GET', '/api/media');
  setStatus('Hochgeladen ✓');
  return out;
}

// ───────── Tabs ─────────
const TABS = [['slides', 'Folien'], ['grid', 'Raster'], ['keys', 'Tasten'], ['media', 'Medien & Spuren'], ['design', 'Design'], ['settings', 'Einstellungen'], ['python', 'Python'], ['history', 'Verlauf']];
function buildTabs() {
  const n = $('tabs'); n.innerHTML = '';
  TABS.forEach(([id, l]) => { const b = h('button', tab === id ? 'on' : '', l, n); b.onclick = () => { tab = id; buildTabs(); render(); }; });
}
function render() {
  $('title').value = P.title;
  $('undo').disabled = !history.length; $('redo').disabled = !future.length;
  main.innerHTML = '';
  ({ slides: viewSlides, grid: viewGrid, keys: viewKeys, media: viewMedia, design: viewDesign, settings: viewSettings, python: viewPython, history: viewHistory })[tab]();
}

// ═════════════════════════ FOLIEN-ANSICHT ═════════════════════════
let canvas, box, wrap, sel, guides, rtoken = 0;

function viewSlides() {
  main.innerHTML = `
  <div class="v-slides">
    <aside class="list"><div class="bar"><button id="addS" class="primary">＋ Folie</button><button id="dupS">⧉</button><button id="delS" class="danger">🗑</button></div><div id="slideList"></div></aside>
    <section class="center">
      <div class="toolbar" id="tb"></div>
      <div id="stageWrap"><div id="stageBox"><div id="canvas"></div><div id="guides"></div><div id="sel"></div></div></div>
    </section>
    <aside class="props"><div class="ptabs"><button data-p="element">Element</button><button data-p="slide">Folie</button></div><div id="layers"></div><div id="props"></div></aside>
  </div>`;
  canvas = $('canvas'); box = $('stageBox'); wrap = $('stageWrap'); sel = $('sel'); guides = $('guides');
  $('addS').onclick = () => addSlide(); $('dupS').onclick = () => addSlide(curSlide()); $('delS').onclick = deleteSlide;
  main.querySelectorAll('.ptabs button').forEach(b => b.onclick = () => { propTab = b.dataset.p; renderProps(); });
  buildToolbar(); refreshList(); fitStage(); renderCanvas(); renderLayers(); renderProps();
  bindCanvas();
}

function buildToolbar() {
  const tb = $('tb'); tb.innerHTML = '';
  const g1 = h('div', 'grp', null, tb);
  [['text', 'T Text'], ['image', '🖼 Bild'], ['shape', '▭ Form'], ['video', '🎬 Video'], ['audio', '♪ Audio'], ['embed', '🌐 Web'], ['html', '</> HTML']].forEach(([t, l]) => {
    const b = h('button', null, l, g1); b.title = M.typeLabels[t] + ' einfügen';
    b.onclick = () => t === 'image' ? pickFiles('image/*', true, async fs => { const r = await uploadFiles(fs); for (const m of r) await addMediaElement(m); }) : addElement(t);
  });
  const g2 = h('div', 'grp', null, tb);
  const sn = h('label', null, null, g2); const cb = h('input', null, null, sn); cb.type = 'checkbox'; cb.checked = snapOn; cb.onchange = () => snapOn = cb.checked; sn.append(' Einrasten');
  const g3 = h('div', 'grp', null, tb);
  h('span', 'hint', 'Ziehen: bewegen · Griffe: Größe/Drehen · Doppelklick: Text bearbeiten · Entf · Strg+D/C/V · Pfeile = 1 px', g3);
}

function refreshList() {
  const l = $('slideList'); if (!l) return; l.innerHTML = '';
  const all = [...order(), ...P.slides.filter(s => !s.pos)];
  all.forEach(s => {
    const c = h('div', 'card-s' + (s.id === selSlide ? ' sel' : ''), null, l);
    thumb(s, c);
    const nm = h('div', 'nm', null, c); h('b', null, idxOf(s) || '–', nm); h('span', null, (s.id === P.start ? '★ ' : '') + s.name, nm);
    c.onclick = () => { selSlide = s.id; selEl = null; viewSlides(); };
  });
}
let listTimer = null;
const refreshListSoon = () => { clearTimeout(listTimer); listTimer = setTimeout(refreshList, 700); };

function fitStage() {
  if (!wrap) return;
  const W = P.stage.w, H = P.stage.h, aw = wrap.clientWidth - 40, ah = wrap.clientHeight - 40;
  scale = Math.max(0.05, Math.min(aw / W, ah / H));
  box.style.width = W + 'px'; box.style.height = H + 'px';
  box.style.transform = `translate(${(wrap.clientWidth - W * scale) / 2}px,${(wrap.clientHeight - H * scale) / 2}px) scale(${scale})`;
  box.style.setProperty('--inv', 1 / scale);
}
addEventListener('resize', () => { fitStage(); document.querySelectorAll('.thumb').forEach(fitThumb); });

async function renderCanvas() {
  const s = curSlide(); if (!canvas) return;
  if (!s) { canvas.innerHTML = ''; return; }
  const my = ++rtoken;
  await sleep(40);                       // viele Änderungen kurz hintereinander -> nur die letzte wird gerendert
  if (my !== rtoken || !canvas) return;
  const html = await renderHtml(s);
  if (my !== rtoken || !canvas) return;
  canvas.innerHTML = html;
  canvas.querySelectorAll('.el').forEach(n => { const e = s.elements.find(x => x.id === n.dataset.id); if (e && e.locked) n.classList.add('lockd'); });
  drawSel();
}
const elNode = id => canvas && canvas.querySelector(`.el[data-id="${id}"]`);

function drawSel() {
  const e = curEl();
  if (!e) { sel.style.display = 'none'; return; }
  Object.assign(sel.style, { display: 'block', left: e.x + 'px', top: e.y + 'px', width: e.w + 'px', height: e.h + 'px', transform: `rotate(${e.rot || 0}deg)` });
  if (!sel.firstChild) {
    h('div', 'rotL', null, sel); h('div', 'rotH', null, sel);
    [['nw', 0, 0], ['n', 50, 0], ['ne', 100, 0], ['e', 100, 50], ['se', 100, 100], ['s', 50, 100], ['sw', 0, 100], ['w', 0, 50]].forEach(([k, x, y]) => {
      const d = h('div', 'hd', null, sel); d.dataset.h = k; d.style.left = x + '%'; d.style.top = y + '%'; d.style.cursor = k + '-resize';
    });
  }
}

function addElement(type, extra) {
  const s = curSlide(); if (!s) return null;
  pushHistory();
  const z = s.elements.reduce((m, e) => Math.max(m, e.z || 0), -1) + 1;
  const el = Object.assign({ id: uid(), type }, clone(M.common), clone(M.defaults[type]), { z }, extra || {});
  if (!extra || extra.x == null) { el.x = Math.round((P.stage.w - el.w) / 2 + (z % 6) * 24); el.y = Math.round((P.stage.h - el.h) / 2 + (z % 6) * 24); }
  s.elements.push(el); selEl = el.id; propTab = 'element'; commit(true); return el;
}
async function addMediaElement(m, at) {
  const t = m.kind === 'image' ? 'image' : m.kind === 'video' ? 'video' : m.kind === 'audio' ? 'audio' : null; if (!t) return;
  const extra = { src: m.name };
  if (t === 'image') {
    await new Promise(res => { const im = new Image(); im.onload = () => { const k = Math.min(1, 900 / im.naturalWidth, 700 / im.naturalHeight); extra.w = Math.round(im.naturalWidth * k) || 600; extra.h = Math.round(im.naturalHeight * k) || 400; res(); }; im.onerror = res; im.src = 'media/' + encodeURIComponent(m.name); });
  }
  if (at) { extra.x = Math.round(at.x - (extra.w || 300) / 2); extra.y = Math.round(at.y - (extra.h || 200) / 2); }
  addElement(t, extra);
}
function commit(structural) {
  markDirty(); renderCanvas(); refreshListSoon();
  if (structural) { renderLayers(); renderProps(); }
}

// ── Ebenen
function normalizeZ(s) { s.elements.sort((a, b) => (a.z || 0) - (b.z || 0)).forEach((e, i) => e.z = i); }
function moveLayer(id, how) {
  const s = curSlide(); pushHistory(); normalizeZ(s);
  const i = s.elements.findIndex(e => e.id === id); if (i < 0) return;
  const j = how === 'up' ? i + 1 : how === 'down' ? i - 1 : how === 'top' ? s.elements.length - 1 : 0;
  if (j < 0 || j >= s.elements.length || j === i) return;
  const [e] = s.elements.splice(i, 1); s.elements.splice(j, 0, e);
  s.elements.forEach((x, k) => x.z = k); commit(true);
}
function renderLayers() {
  const l = $('layers'); if (!l) return; l.innerHTML = '';
  const s = curSlide(); if (!s) return;
  h('div', 'hint', 'Ebenen (oben = vorne)', l);
  [...s.elements].sort((a, b) => (b.z || 0) - (a.z || 0)).forEach(e => {
    const r = h('div', 'layer-row' + (e.id === selEl ? ' sel' : '') + (e.hidden ? ' off' : ''), null, l);
    h('span', null, { text: 'T', image: '🖼', video: '🎬', audio: '♪', shape: '▭', embed: '🌐', html: '<>' }[e.type], r);
    const nm = h('span', 'nm', e.name || (e.type === 'text' ? (e.text || '').split('\n')[0].slice(0, 28) : M.typeLabels[e.type]), r);
    nm.ondblclick = ev => { ev.stopPropagation(); const n = prompt('Ebenenname (auch als Ziel für Python: ctx.set_text)', e.name || ''); if (n !== null) { pushHistory(); e.name = n; commit(true); } };
    const btn = (t, tip, fn) => { const b = h('button', null, t, r); b.title = tip; b.onclick = ev => { ev.stopPropagation(); fn(); }; };
    btn('▲', 'Nach vorne', () => moveLayer(e.id, 'up')); btn('▼', 'Nach hinten', () => moveLayer(e.id, 'down'));
    btn(e.hidden ? '◌' : '👁', 'Sichtbarkeit', () => { pushHistory(); e.hidden = !e.hidden; commit(true); });
    btn(e.locked ? '🔒' : '🔓', 'Sperren', () => { pushHistory(); e.locked = !e.locked; commit(true); });
    r.onclick = () => { selEl = e.id; propTab = 'element'; renderLayers(); renderProps(); drawSel(); };
  });
}

// ── Eigenschaften
function renderProps() {
  const p = $('props'); if (!p) return; p.innerHTML = '';
  main.querySelectorAll('.ptabs button').forEach(b => b.classList.toggle('on', b.dataset.p === propTab));
  const s = curSlide(); if (!s) return;
  const e = curEl();
  if (propTab === 'element' && e) {
    h('div', 'hint', M.typeLabels[e.type] + (e.name ? ` „${e.name}“` : ''), p);
    const mk = (title, fields, rer) => { const g = h('div', 'fgroup', null, p); h('h4', null, title, g); g.append(form(fields, e, f => onElChange(f), rer)); return g; };
    mk('Inhalt', M.schema[e.type], renderProps);
    const gp = mk('Position', M.pos);
    const al = h('div', 'align', null, gp);
    [['⇤', 'Links', e => e.x = 0], ['⇹', 'Horizontal zentrieren', e => e.x = Math.round((P.stage.w - e.w) / 2)], ['⇥', 'Rechts', e => e.x = P.stage.w - e.w],
     ['⤒', 'Oben', e => e.y = 0], ['⇳', 'Vertikal zentrieren', e => e.y = Math.round((P.stage.h - e.h) / 2)], ['⤓', 'Unten', e => e.y = P.stage.h - e.h],
     ['⛶', 'Ganze Folie füllen', e => { e.x = 0; e.y = 0; e.w = P.stage.w; e.h = P.stage.h; }]].forEach(([t, tip, fn]) => {
      const b = h('button', null, t, al); b.title = tip; b.onclick = () => { pushHistory(); fn(e); commit(); renderProps(); };
    });
    mk('Animation', M.anim);
    const g = h('div', 'fgroup', null, p); h('h4', null, 'Ebene', g);
    const br = h('div', 'align', null, g);
    [['Ganz nach vorne', 'top'], ['Vor', 'up'], ['Zurück', 'down'], ['Ganz nach hinten', 'bottom']].forEach(([t, k]) => h('button', null, t, br).onclick = () => moveLayer(e.id, k));
    const row2 = h('div', 'align', null, g); row2.style.marginTop = '6px';
    h('button', null, 'Duplizieren', row2).onclick = dupEl;
    const d = h('button', 'danger', 'Löschen', row2); d.onclick = delEl;
    const nm = h('div', 'row', null, g); h('span', 'lbl', 'Ebenenname', nm); const ni = h('input', null, null, nm); ni.value = e.name || '';
    ni.oninput = () => { touch('ename'); e.name = ni.value; markDirty(); renderLayers(); canvas && renderCanvas(); };
  } else {
    h('div', 'hint', 'Folie „' + s.name + '“', p);
    p.append(form(M.slideFields, s, f => { commit(); if (f.k === 'name') renderLayers(); }, renderProps));
    const b = h('button', null, s.id === P.start ? '★ Ist die Startfolie' : '☆ Als Startfolie setzen', p);
    b.onclick = () => { pushHistory(); P.start = s.id; markDirty(); refreshList(); renderProps(); };
    if (!e) h('div', 'hint', 'Tipp: Elemente über die Werkzeugleiste einfügen oder Dateien auf die Folie ziehen.', p).style.marginTop = '12px';
  }
}
function onElChange(f) {
  markDirty(); renderCanvas(); refreshListSoon();
  if (f.k === 'x' || f.k === 'y' || f.k === 'w' || f.k === 'h' || f.k === 'rot') drawSel();
  if (f.k === 'text') renderLayers();
}
function dupEl() {
  const e = curEl(), s = curSlide(); if (!e) return;
  pushHistory(); const c = clone(e); c.id = uid(); c.x += 30; c.y += 30; c.z = s.elements.reduce((m, x) => Math.max(m, x.z || 0), 0) + 1; c.name = '';
  s.elements.push(c); selEl = c.id; commit(true);
}
function delEl() {
  const s = curSlide(); if (!curEl()) return; pushHistory();
  s.elements = s.elements.filter(e => e.id !== selEl); selEl = null; commit(true);
}
function selectEl(id) { if (selEl === id) return; selEl = id; propTab = 'element'; renderLayers(); renderProps(); drawSel(); }

// ── Maus-Interaktion auf dem Canvas
function bindCanvas() {
  const stagePt = e => { const r = box.getBoundingClientRect(); return { x: (e.clientX - r.left) / scale, y: (e.clientY - r.top) / scale }; };
  const line = (v, pos) => { const d = h('div', 'gl', null, guides); if (v === 'v') { d.style.left = pos + 'px'; d.style.top = 0; d.style.width = 'calc(2px*var(--inv))'; d.style.height = '100%'; } else { d.style.top = pos + 'px'; d.style.left = 0; d.style.height = 'calc(2px*var(--inv))'; d.style.width = '100%'; } };
  function snap(nx, ny, e, off) {
    guides.innerHTML = '';
    if (!snapOn || off || e.rot) return [nx, ny];
    const thr = 7 / scale, W = P.stage.w, H = P.stage.h, xs = [0, W / 2, W], ys = [0, H / 2, H];
    curSlide().elements.forEach(o => { if (o !== e && !o.hidden) { xs.push(o.x, o.x + o.w / 2, o.x + o.w); ys.push(o.y, o.y + o.h / 2, o.y + o.h); } });
    const best = (vals, targets) => { let b = null; vals.forEach(v => targets.forEach(t => { const d = t - v; if (Math.abs(d) < thr && (!b || Math.abs(d) < Math.abs(b.d))) b = { d, t }; })); return b; };
    const bx = best([nx, nx + e.w / 2, nx + e.w], xs), by = best([ny, ny + e.h / 2, ny + e.h], ys);
    if (bx) { nx += bx.d; line('v', bx.t); } if (by) { ny += by.d; line('h', by.t); }
    return [nx, ny];
  }
  function drag(ev, onMove, onEnd) {
    ev.preventDefault();
    let moved = false;
    const mv = m => { if (!moved) { moved = true; pushHistory(); } onMove(m); };
    const up = () => { removeEventListener('pointermove', mv); removeEventListener('pointerup', up); guides.innerHTML = ''; if (moved) { markDirty(); renderCanvas(); refreshListSoon(); renderProps(); } onEnd && onEnd(moved); };
    addEventListener('pointermove', mv); addEventListener('pointerup', up);
  }
  wrap.addEventListener('pointerdown', ev => {
    if (ev.button !== 0) return;
    const hd = ev.target.closest('.hd'), rt = ev.target.closest('.rotH'), node = ev.target.closest('.el');
    const e = curEl();
    if (e && hd) {
      const k = hd.dataset.h, hx = k.includes('e') ? 1 : k.includes('w') ? -1 : 0, hy = k.includes('s') ? 1 : k.includes('n') ? -1 : 0;
      const th = (e.rot || 0) * Math.PI / 180, cs = Math.cos(th), sn = Math.sin(th);
      const o = { x: e.x, y: e.y, w: e.w, h: e.h }, c0 = { x: o.x + o.w / 2, y: o.y + o.h / 2 }, p0 = stagePt(ev);
      drag(ev, m => {
        const p = stagePt(m), dx = p.x - p0.x, dy = p.y - p0.y, dxl = dx * cs + dy * sn, dyl = -dx * sn + dy * cs;
        let nw = hx ? Math.max(10, o.w + hx * dxl) : o.w, nh = hy ? Math.max(10, o.h + hy * dyl) : o.h;
        if (m.shiftKey && hx && hy) { const r = o.w / o.h; if (nw / o.w > nh / o.h) nh = nw / r; else nw = nh * r; }
        const lx = hx * (nw - o.w) / 2, ly = hy * (nh - o.h) / 2;
        const cx = c0.x + lx * cs - ly * sn, cy = c0.y + lx * sn + ly * cs;
        e.w = Math.round(nw); e.h = Math.round(nh); e.x = Math.round(cx - nw / 2); e.y = Math.round(cy - nh / 2);
        const n = elNode(e.id); if (n) Object.assign(n.style, { left: e.x + 'px', top: e.y + 'px', width: e.w + 'px', height: e.h + 'px' });
        drawSel();
      });
    } else if (e && rt) {
      const c = { x: e.x + e.w / 2, y: e.y + e.h / 2 };
      drag(ev, m => {
        const p = stagePt(m); let a = Math.atan2(p.y - c.y, p.x - c.x) * 180 / Math.PI + 90;
        if (m.shiftKey) a = Math.round(a / 15) * 15; a = Math.round(((a % 360) + 360) % 360); if (a > 180) a -= 360;
        e.rot = a; const n = elNode(e.id); if (n) n.style.transform = `rotate(${a}deg)`; drawSel();
      });
    } else if (node && !node.classList.contains('lockd')) {
      if (node.querySelector('[contenteditable]')) return;
      selectEl(node.dataset.id);
      const e2 = curEl(), p0 = stagePt(ev), o = { x: e2.x, y: e2.y };
      drag(ev, m => {
        const p = stagePt(m); let [nx, ny] = snap(o.x + p.x - p0.x, o.y + p.y - p0.y, e2, m.altKey);
        e2.x = Math.round(nx); e2.y = Math.round(ny);
        node.style.left = e2.x + 'px'; node.style.top = e2.y + 'px'; drawSel();
      });
    } else if (!ev.target.closest('#sel')) {
      if (selEl) { selEl = null; renderLayers(); renderProps(); drawSel(); }
    }
  });
  wrap.addEventListener('dblclick', ev => {
    const node = ev.target.closest('.el'); if (!node || node.dataset.type !== 'text') return;
    const e = curSlide().elements.find(x => x.id === node.dataset.id); if (!e || e.locked) return;
    const t = node.querySelector('.txt'); t.textContent = e.text; t.contentEditable = 'true'; t.style.whiteSpace = 'pre-wrap'; t.style.outline = 'none'; sel.style.display = 'none';
    t.focus(); getSelection().selectAllChildren(t);
    t.onpaste = x => { x.preventDefault(); document.execCommand('insertText', false, x.clipboardData.getData('text/plain')); };
    t.onkeydown = x => { x.stopPropagation(); if (x.key === 'Escape') t.blur(); };
    t.onblur = () => { const v = t.innerText.replace(/\u00a0/g, ' ').replace(/\n$/, ''); if (v !== e.text) { pushHistory(); e.text = v; } markDirty(); renderCanvas(); renderProps(); renderLayers(); refreshListSoon(); };
  });
  // Dateien auf die Folie ziehen
  wrap.addEventListener('dragover', e => { if (e.dataTransfer.types.includes('Files')) e.preventDefault(); });
  wrap.addEventListener('drop', async e => {
    if (!e.dataTransfer.files.length) return; e.preventDefault();
    const at = stagePt(e), r = await uploadFiles([...e.dataTransfer.files]);
    for (const m of r) await addMediaElement(m, at);
  });
}

// ── Globale Tastenkürzel (Folien-Tab)
addEventListener('keydown', e => {
  const t = e.target; if (t.matches && t.matches('input,textarea,select,[contenteditable]')) return;
  const mod = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
  if (mod && k === 'z') { e.preventDefault(); e.shiftKey ? redo() : undo(); return; }
  if (mod && k === 'y') { e.preventDefault(); redo(); return; }
  if (tab !== 'slides' || !$('modal').hidden) return;
  const el = curEl();
  if (mod && k === 'd') { e.preventDefault(); dupEl(); }
  else if (mod && k === 'c' && el) clip = clone(el);
  else if (mod && k === 'v' && clip) { e.preventDefault(); const s = curSlide(); pushHistory(); const c = clone(clip); c.id = uid(); c.x += 30; c.y += 30; c.z = s.elements.reduce((m, x) => Math.max(m, x.z || 0), 0) + 1; s.elements.push(c); selEl = c.id; clip = clone(c); commit(true); }
  else if (!el) return;
  else if (k === 'delete' || k === 'backspace') { e.preventDefault(); delEl(); }
  else if (k === 'escape') { selEl = null; renderLayers(); renderProps(); drawSel(); }
  else if (k === 'pageup') { e.preventDefault(); moveLayer(el.id, 'up'); }
  else if (k === 'pagedown') { e.preventDefault(); moveLayer(el.id, 'down'); }
  else if (k.startsWith('arrow') && !mod) {
    e.preventDefault(); touch('nudge'); const d = e.shiftKey ? 10 : 1;
    if (k === 'arrowleft') el.x -= d; if (k === 'arrowright') el.x += d; if (k === 'arrowup') el.y -= d; if (k === 'arrowdown') el.y += d;
    const n = elNode(el.id); if (n) { n.style.left = el.x + 'px'; n.style.top = el.y + 'px'; } drawSel(); markDirty(); refreshListSoon(); renderProps();
  }
});

// ═════════════════════════ RASTER ═════════════════════════
let gridScroll = [0, 0];
function viewGrid() {
  const root = h('div', 'pad', null, main);
  h('h2', null, 'Folien-Raster', root);
  h('p', 'hint', 'Ziehe Folien in Felder. Im Player bewegen die Pfeiltasten durch dieses Raster; die Folien wischen entgegen der Pfeilrichtung. ★ = Startfolie. Doppelklick = bearbeiten.', root);
  const bar = h('div', null, null, root); bar.style.cssText = 'display:flex;gap:8px;flex-wrap:wrap;align-items:center';
  const chg = (k, d) => { const used = d < 0 && P.slides.some(s => s.pos && (k === 'cols' ? s.pos.c : s.pos.r) >= P.grid[k] - 1); if (used) return alert('Die letzte Spalte/Zeile ist noch belegt.'); const v = P.grid[k] + d; if (v < 1 || v > 30) return; pushHistory(); P.grid[k] = v; markDirty(); render(); };
  h('button', null, '＋ Spalte', bar).onclick = () => chg('cols', 1); h('button', null, '− Spalte', bar).onclick = () => chg('cols', -1);
  h('button', null, '＋ Zeile', bar).onclick = () => chg('rows', 1); h('button', null, '− Zeile', bar).onclick = () => chg('rows', -1);
  h('span', 'hint', `${P.grid.cols} × ${P.grid.rows}`, bar);
  let zoom = 220; try { zoom = +localStorage.getItem('praesi_gridzoom') || 220; } catch (e) {}
  const zb = (label, f, title) => { const b = h('button', null, label, bar); b.title = title; b.onclick = () => {
    zoom = Math.round(Math.max(90, Math.min(640, zoom * f))); try { localStorage.setItem('praesi_gridzoom', zoom); } catch (e) {} applyZoom(); }; };
  h('span', 'hint', 'Ansicht', bar).style.marginLeft = '1em';
  zb('+', 1.25, 'Raster vergrößern'); zb('−', 0.8, 'Raster verkleinern');
  const view = h('div', null, null, root); view.style.cssText = 'overflow:auto;max-height:68vh;max-width:100%;overscroll-behavior:contain';
  const g = h('div', 'gridbox', null, view); g.style.width = 'max-content'; g.style.display = 'grid';
  const applyZoom = () => { g.style.gridTemplateColumns = `repeat(${P.grid.cols},${zoom}px)`; requestAnimationFrame(() => g.querySelectorAll('.thumb').forEach(fitThumb)); };
  applyZoom();
  view.onscroll = () => { gridScroll = [view.scrollLeft, view.scrollTop]; };      // Position bleibt beim Neuzeichnen erhalten
  requestAnimationFrame(() => requestAnimationFrame(() => view.scrollTo(...gridScroll)));
  const place = (id, pos) => {
    const s = P.slides.find(x => x.id === id); if (!s) return; pushHistory();
    if (pos) { const o = slideAt(pos.c, pos.r); if (o && o !== s) o.pos = s.pos ? { ...s.pos } : null; s.pos = pos; } else s.pos = null;
    markDirty(); render();
  };
  const card = (s, parent) => {
    const c = h('div', 'gslide' + (s.id === P.start ? ' start' : ''), null, parent); c.draggable = true;
    thumb(s, c);
    const nm = h('div', 'nm', null, c); h('span', null, `${idxOf(s) || '–'} · ${s.name}`, nm);
    const st = h('button', null, s.id === P.start ? '★' : '☆', nm); st.title = 'Startfolie'; st.onclick = ev => { ev.stopPropagation(); pushHistory(); P.start = s.id; markDirty(); render(); };
    c.ondragstart = e => e.dataTransfer.setData('text/plain', s.id);
    c.ondblclick = () => { selSlide = s.id; selEl = null; tab = 'slides'; buildTabs(); render(); };
  };
  for (let r = 0; r < P.grid.rows; r++) for (let cc = 0; cc < P.grid.cols; cc++) {
    const cell = h('div', 'gcell', null, g), s = slideAt(cc, r);
    if (s) card(s, cell); else h('span', 'hint', `${cc + 1}/${r + 1}`, cell);
    cell.ondragover = e => { e.preventDefault(); cell.classList.add('over'); }; cell.ondragleave = () => cell.classList.remove('over');
    cell.ondrop = e => { e.preventDefault(); place(e.dataTransfer.getData('text/plain'), { c: cc, r }); };
  }
  h('h3', null, 'Ablage – nicht im Raster', root);
  h('p', 'hint', 'Für Überlagerungen („Überlagerung ein-/ausblenden“) und Sprungziele. Pfeiltasten erreichen diese Folien nicht.', root);
  const pool = h('div', 'pool', null, root);
  P.slides.filter(s => !s.pos).forEach(s => card(s, pool));
  pool.ondragover = e => { e.preventDefault(); pool.classList.add('over'); }; pool.ondragleave = () => pool.classList.remove('over');
  pool.ondrop = e => { e.preventDefault(); place(e.dataTransfer.getData('text/plain'), null); };
}

// ═════════════════════════ TASTEN ═════════════════════════
function captureKey() {
  return new Promise(res => {
    const m = $('modal'); m.hidden = false; m.innerHTML = '<div class="box"><h3>Taste drücken …</h3><p class="hint">Beliebige Taste oder Kombination (Strg, Alt, Umschalt). Esc belegt Esc – zum Abbrechen unten klicken.</p><div class="btns"><button id="cx">Abbrechen</button></div></div>';
    const done = v => { removeEventListener('keydown', kd, true); m.hidden = true; res(v); };
    const kd = e => { e.preventDefault(); e.stopPropagation(); const k = keyName(e); if (k) done(k); };
    addEventListener('keydown', kd, true); $('cx').onclick = () => done(null);
  });
}
function argOptions(type) {
  if (type === 'slide') return P.slides.map(s => [s.id, slideLabel(s)]);
  if (type === 'track') return P.tracks.map(t => [t.id, t.name || t.id]);
  if (type === 'palette') return [['next', 'Nächstes'], ...Object.keys(C.palettes).map(n => [n.toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^-|-$/g, '') || 'x', n])];
  return M.argOptions[type] || null;
}
function argCell(type, b, key, td) {
  if (!type) return h('span', 'hint', '—', td);
  if (type === 'text') { const i = h('input', null, null, td); i.value = b[key] || ''; i.placeholder = key === 'arg' ? 'Funktionsname' : 'Parameter (optional)'; i.oninput = () => { touch('b' + key); b[key] = i.value; markDirty(); }; return i; }
  const opts = argOptions(type) || [];
  const s = h('select', null, null, td);
  opts.forEach(([v, l]) => { const o = h('option', null, l, s); o.value = v; });
  if (!opts.some(o => o[0] === b[key])) { if (b[key]) { const o = h('option', null, b[key] + ' (fehlt!)', s); o.value = b[key]; } else b[key] = opts[0] ? opts[0][0] : ''; }
  s.value = b[key]; s.onchange = () => { pushHistory(); b[key] = s.value; markDirty(); };
  return s;
}
function viewKeys() {
  const root = h('div', 'pad', null, main);
  h('h2', null, 'Tastenbelegung', root);
  h('p', 'hint', 'Jede Taste kann eine Aktion auslösen. Mehrere Aktionen auf derselben Taste laufen nacheinander (Makro). Die Pfeiltasten sind ganz normale Belegungen und lassen sich ändern.', root);
  const bar = h('div', null, null, root); bar.style.cssText = 'display:flex;gap:8px;margin:10px 0';
  h('button', 'primary', '＋ Belegung', bar).onclick = async () => { const k = await captureKey(); if (!k) return; pushHistory(); P.bindings.push({ key: k, action: 'goto', arg: P.slides[0].id, arg2: '' }); markDirty(); render(); };
  h('button', null, 'Standard ergänzen', bar).onclick = () => { pushHistory(); M.defaultBindings.forEach(d => { if (!P.bindings.some(b => b.key === d.key)) P.bindings.push(clone(d)); }); markDirty(); render(); };
  const t = h('table', 't', null, root);
  t.innerHTML = '<tr><th style="width:150px">Taste</th><th style="width:300px">Aktion</th><th>Parameter</th><th>Parameter 2</th><th></th></tr>';
  const counts = {}; P.bindings.forEach(b => counts[b.key] = (counts[b.key] || 0) + 1);
  P.bindings.forEach((b, i) => {
    const tr = h('tr', counts[b.key] > 1 ? 'warn' : '', null, t);
    const td0 = h('td', null, null, tr), kb = h('kbd', null, prettyKey(b.key), td0); kb.title = 'Klicken zum Ändern';
    kb.onclick = async () => { const k = await captureKey(); if (!k) return; pushHistory(); b.key = k; markDirty(); render(); };
    if (counts[b.key] > 1) td0.title = 'Mehrfach belegt – Makro';
    const td1 = h('td', null, null, tr), sa = h('select', null, null, td1);
    const groups = {}; M.actions.forEach(a => { (groups[a.group] = groups[a.group] || h('optgroup', null, null, sa)).label = a.group; const o = h('option', null, a.label, groups[a.group]); o.value = a.id; });
    sa.value = b.action;
    sa.onchange = () => { pushHistory(); b.action = sa.value; b.arg = ''; b.arg2 = ''; markDirty(); render(); };
    const meta = M.actions.find(a => a.id === b.action) || {};
    argCell(meta.arg, b, 'arg', h('td', null, null, tr)); argCell(meta.arg2, b, 'arg2', h('td', null, null, tr));
    const td4 = h('td', null, null, tr); h('button', 'danger', '✕', td4).onclick = () => { pushHistory(); P.bindings.splice(i, 1); markDirty(); render(); };
  });
  h('p', 'hint', 'Gelber Balken = Taste mehrfach belegt (Makro). Im Player zeigt „?“ die Übersicht.', root);
}

// ═════════════════════════ MEDIEN & SPUREN ═════════════════════════
function viewMedia() {
  const root = h('div', 'pad', null, main);
  h('h2', null, 'Medien', root);
  const drop = h('div', 'drop', 'Dateien hierher ziehen oder klicken – Bilder, Video, Audio, Schriften (woff2/ttf/otf)', root); drop.style.cursor = 'pointer';
  const up = async fs => { await uploadFiles(fs); render(); };
  drop.onclick = () => pickFiles('', true, up);
  drop.ondragover = e => { e.preventDefault(); drop.classList.add('over'); }; drop.ondragleave = () => drop.classList.remove('over');
  drop.ondrop = e => { e.preventDefault(); drop.classList.remove('over'); up([...e.dataTransfer.files]); };
  const g = h('div', 'mgrid', null, root);
  MEDIA.forEach(m => {
    const c = h('div', 'mcard', null, g), pv = h('div', 'pv', null, c), url = 'media/' + encodeURIComponent(m.name);
    if (m.kind === 'image') h('img', null, null, pv).src = url; else if (m.kind === 'video') { const v = h('video', null, null, pv); v.src = url; v.muted = true; v.preload = 'metadata'; }
    else pv.textContent = m.kind === 'audio' ? '♪' : 'Aa';
    const mi = h('div', 'mi', `${m.name} · ${(m.size / 1024).toFixed(m.size > 1e6 ? 0 : 1)} KB`, c);
    const bar = h('div', 'bar', null, c);
    if (['image', 'video', 'audio'].includes(m.kind)) h('button', null, '＋ Folie', bar).onclick = () => { tab = 'slides'; buildTabs(); render(); addMediaElement(m); };
    if (['audio', 'video'].includes(m.kind)) h('button', null, '＋ Spur', bar).onclick = () => addTrack(m);
    h('button', 'danger', '🗑', bar).onclick = async () => { if (confirm(`„${m.name}“ löschen?`)) { await api('DELETE', '/api/media?name=' + encodeURIComponent(m.name)); MEDIA = await api('GET', '/api/media'); render(); } };
  });
  h('h2', null, 'Globale Spuren (Dauerschleifen)', root).style.marginTop = '26px';
  h('p', 'hint', 'Audio- oder Videospuren laufen über alle Folien hinweg. Im Tab „Tasten“: „Spur ein-/ausblenden“ auf eine Taste legen (z. B. H). Videos können unter oder über den Folien liegen.', root);
  h('button', 'primary', '＋ Spur', root).onclick = () => addTrack();
  P.tracks.forEach((t, i) => {
    const c = h('div', 'card', null, root);
    const hd = h('div', null, null, c); hd.style.cssText = 'display:flex;justify-content:space-between;align-items:center';
    h('b', null, `Spur ${i + 1} · ${t.type === 'video' ? '🎬' : '♪'} ${t.name}`, hd);
    h('button', 'danger', 'Entfernen', hd).onclick = () => { pushHistory(); P.tracks.splice(i, 1); markDirty(); render(); };
    const fields = t.type === 'video' ? M.trackSchema : M.trackSchema.filter(f => ['name', 'src', 'loop', 'volume', 'fade', 'autostart', 'reset'].includes(f.k));
    c.append(form(fields, t, f => { if (f.k === 'src') { const k = (MEDIA.find(m => m.name === t.src) || {}).kind; if (k === 'audio' || k === 'video') t.type = k; markDirty(); render(); } else markDirty(); }, () => {}));
  });
}
function addTrack(m) {
  pushHistory();
  const first = m || MEDIA.find(x => x.kind === 'audio' || x.kind === 'video');
  P.tracks.push({ id: uid('t'), name: first ? first.name.replace(/\.[^.]+$/, '') : 'Neue Spur', type: first ? first.kind : 'audio', src: first ? first.name : '', loop: true, volume: 0.8, fade: 600, autostart: false, reset: true, layer: 'over', x: 0, y: 0, w: P.stage.w, h: P.stage.h, opacity: 1, fit: 'cover' });
  markDirty(); tab = 'media'; buildTabs(); render();
}

// ═════════════════════════ DESIGN ═════════════════════════
let cfgTimer = null;
function saveCfg() { clearTimeout(cfgTimer); cfgTimer = setTimeout(async () => { try { await api('PUT', '/api/config', C); $('themeLink').href = 'theme.css?' + Date.now(); setStatus('Design gespeichert ✓'); } catch (e) { setStatus(e.message, true); } }, 250); }
function viewDesign() {
  const root = h('div', 'pad', null, main);
  h('h2', null, 'Design – Farbschemata', root);
  h('p', 'hint', 'Folien verwenden nie feste Farben, sondern Variablen (Primär, Sekundär, Akzent …). Die Werte stehen in config.json. Hier wechselst du das ganze Schema – auch live im Player mit der Taste „P“.', root);
  const top = h('div', null, null, root); top.style.cssText = 'display:flex;gap:8px;align-items:center;margin:12px 0;flex-wrap:wrap';
  const ps = h('select', null, null, top);
  Object.keys(C.palettes).forEach(n => { const o = h('option', null, (n === C.palette ? '● ' : '') + n, ps); o.value = n; });
  ps.value = viewDesign.sel && C.palettes[viewDesign.sel] ? viewDesign.sel : C.palette; viewDesign.sel = ps.value;
  ps.onchange = () => { viewDesign.sel = ps.value; render(); };
  h('button', 'primary', 'Als aktives Schema', top).onclick = () => { C.palette = ps.value; saveCfg(); render(); };
  h('button', null, 'Duplizieren', top).onclick = () => { const n = prompt('Name des neuen Schemas', ps.value + ' 2'); if (!n || C.palettes[n]) return; C.palettes[n] = clone(C.palettes[ps.value]); viewDesign.sel = n; saveCfg(); render(); };
  h('button', null, 'Umbenennen', top).onclick = () => { const n = prompt('Neuer Name', ps.value); if (!n || n === ps.value || C.palettes[n]) return; const o = {}; for (const k of Object.keys(C.palettes)) o[k === ps.value ? n : k] = C.palettes[k]; C.palettes = o; if (C.palette === ps.value) C.palette = n; viewDesign.sel = n; saveCfg(); render(); };
  h('button', 'danger', 'Löschen', top).onclick = () => { if (Object.keys(C.palettes).length < 2) return; delete C.palettes[ps.value]; if (C.palette === ps.value) C.palette = Object.keys(C.palettes)[0]; viewDesign.sel = null; saveCfg(); render(); };
  const pal = h('div', 'pal card', null, root), cur = C.palettes[ps.value];
  M.tokens.forEach(([tok, label]) => {
    const c = h('div', 'c', null, pal), i = h('input', null, null, c); i.type = 'color'; i.value = /^#[0-9a-f]{6}$/i.test(cur[tok]) ? cur[tok] : '#888888';
    h('span', null, label, c);
    i.oninput = () => { cur[tok] = i.value; saveCfg(); };
  });
  h('h3', null, 'Schriften', root);
  const fc = h('div', 'card', null, root);
  const fonts = [...M.fontChoices, ...MEDIA.filter(m => m.kind === 'font').map(m => m.name.replace(/\.[^.]+$/, ''))];
  [['heading', 'Überschriften'], ['body', 'Fließtext'], ['mono', 'Code / Mono']].forEach(([k, l]) => {
    const r = h('div', 'row', null, fc); h('span', 'lbl', l, r); const s = h('select', null, null, r);
    fonts.forEach(f => { const o = h('option', null, f, s); o.value = f; }); s.value = C.fonts[k]; s.onchange = () => { C.fonts[k] = s.value; saveCfg(); };
  });
  h('p', 'hint', 'Eigene Schriften: Datei (woff2/ttf/otf) im Tab „Medien“ hochladen, dann hier auswählen.', fc);
  h('h3', null, 'Vorschau', root);
  const pv = h('div', 'card', null, root); pv.style.cssText = 'padding:26px;background:var(--c-background);color:var(--c-text);font-family:var(--f-body)';
  pv.innerHTML = '<div style="font:800 44px var(--f-heading)">Überschrift</div><p style="color:var(--c-muted)">Gedämpfter Text</p><p>Fließtext mit <b style="color:var(--c-primary)">Primärfarbe</b> und <b style="color:var(--c-accent)">Akzent</b>.</p><div style="display:inline-block;padding:8px 18px;border-radius:10px;background:var(--c-secondary)">Sekundär-Fläche</div>';
  pv.querySelector('div').parentElement.dataset.note = 'zeigt das aktive Schema';
}

// ═════════════════════════ EINSTELLUNGEN ═════════════════════════
function viewSettings() {
  const root = h('div', 'pad', null, main);
  h('h2', null, 'Einstellungen', root);
  h('h3', null, 'Bühne (Seitenverhältnis)', root);
  const c = h('div', 'card', null, root), bar = h('div', 'align', null, c);
  M.stagePresets.forEach(([l, w, hh]) => { const b = h('button', P.stage.w === w && P.stage.h === hh ? 'on' : '', l, bar); b.onclick = () => { pushHistory(); P.stage = { w, h: hh }; markDirty(); render(); }; });
  c.append(form([{ k: 'w', label: 'Breite (px)', t: 'number', min: 320, max: 7680 }, { k: 'h', label: 'Höhe (px)', t: 'number', min: 240, max: 4320 }], P.stage, () => markDirty()));
  h('p', 'hint', 'Alle Positionen sind Pixel auf dieser Bühne; im Player wird sie automatisch skaliert.', c);
  h('h3', null, 'Ablauf & Darstellung', root);
  h('div', 'card', null, root).append(form(M.settingsSchema, P.settings, () => markDirty()));
  h('h3', null, 'Veröffentlichen', root);
  const fc = h('div', 'card', null, root), fh = h('p', 'hint', 'Wird geladen …', fc), fb = h('button', 'primary', 'Veröffentlichen', fc);
  fb.disabled = true;
  const show = j => {
    fh.textContent = j.published ? 'Veröffentlicht: unter „Entdecken“ zu finden, samt aller gespeicherten Versionen.'
      : 'Nicht veröffentlicht: nur über den Link erreichbar.';
    if (!j.can_manage) fh.textContent += ' Ändern kann das nur der Ersteller.';
    fb.textContent = j.published ? 'Veröffentlichung zurücknehmen' : 'Veröffentlichen'; fb.disabled = !j.can_manage;
    fb.onclick = async () => { fb.disabled = true; try { show(await api('POST', '/api/publish', { on: !j.published })); } catch (e) { fh.textContent = e.message; fb.disabled = false; } };
  };
  api('GET', '/api/publish').then(show).catch(e => { fh.textContent = e.message; });
  h('h3', null, 'Projekt', root);
  const pc = h('div', 'card', null, root);
  h('p', 'hint', `Ordner: projects/${$('projSel').value}/ (project.json, config.json, hooks.py, media/)`, pc);
}

// ═════════════════════════ PYTHON ═════════════════════════
async function viewPython() {
  const root = h('div', 'pad', null, main);
  h('h2', null, 'Python-Logik (hooks.py)', root);
  h('p', 'hint', 'Hier schreibst du eigene Funktionen. @action("name") lässt sich im Tab „Tasten“ an eine Taste binden; @on("slide_enter") und @every(30) laufen automatisch. Läuft mit dem Server, nicht im statischen Export. Achtung: Der Code läuft mit deinen Rechten – nur eigene Skripte verwenden.', root);
  let d = await api('GET', '/api/hooks');
  const ta = h('textarea', null, null, root); ta.rows = 24; ta.value = d.code; ta.spellcheck = false; ta.style.minHeight = '380px'; ta.style.tabSize = 4;
  ta.onkeydown = e => { if (e.key === 'Tab') { e.preventDefault(); document.execCommand('insertText', false, '    '); } if ((e.ctrlKey || e.metaKey) && e.key === 's') { e.preventDefault(); sv.click(); } };
  const bar = h('div', null, null, root); bar.style.cssText = 'display:flex;gap:10px;align-items:center;margin:10px 0';
  const sv = h('button', 'primary', 'Speichern & neu laden (Strg+S)', bar), st = h('span', 'hint', '', bar);
  const ap = h('button', null, 'Bewilligen', bar);
  const info = h('div', null, null, root);
  ap.onclick = async () => { try { d = await api('POST', '/api/hooks', { approve: d.sha }); show(d); st.textContent = 'Bewilligt ✓'; } catch (e) { st.textContent = e.message; } };
  const show = d => {
    info.innerHTML = '';
    ap.hidden = !(d.admin && d.pending);
    if (d.pending) { h('p', 'hint', 'Wartet auf Bewilligung durch einen Admin. Bis dahin läuft die zuletzt bewilligte Fassung.', info); h('pre', null, d.diff, info); }
    if (d.error) h('pre', 'err', d.error, info);
    else h('p', 'hint', `Geladen: ${d.actions.length} Aktion(en) [${d.actions.join(', ')}], Ereignisse [${d.events.join(', ') || '–'}], @every: ${d.every.length}`, info);
  };
  show(d);
  sv.onclick = async () => { try { d = await api('POST', '/api/hooks', { code: ta.value }); show(d); st.textContent = d.error ? 'Fehler im Code' : 'Gespeichert ✓'; } catch (e) { st.textContent = e.message; } };
}

// ═════════════════════════ VERLAUF ═════════════════════════
async function viewHistory() {
  const root = h('div', 'pad', null, main);
  h('h2', null, 'Verlauf', root);
  h('p', 'hint', 'Jedes „Speichern“ (💾 / Strg+S) ist ein Eintrag mit Notiz, Name und Uhrzeit – wie ein Commit. „Wiederherstellen“ lädt den Stand in den Editor (mit Rückgängig); erst beim Speichern entsteht ein neuer Eintrag. Hochgeladene Dateien werden nicht versioniert.', root);
  let d;
  try { d = await api('GET', '/api/history'); } catch (e) { h('pre', 'err', e.message, root); return; }
  HEAD = d.head;
  if (!d.entries.length) { h('p', 'hint', 'Noch keine Einträge. Der erste entsteht beim ersten Speichern.', root); return; }
  d.entries.forEach((en, i) => {
    const c = h('div', 'card hcard', null, root), top = h('div', 'hrow', null, c);
    h('b', 'hnote', en.note || '(ohne Notiz)', top);
    if (i === 0) h('span', 'hbadge', 'neuester', top);
    h('div', 'hint', `${en.author === 'system' ? 'System' : en.author} · ${fmtTs(en.ts)} · ${en.slides ?? '?'} Folien`, c);
    const ch = en.changes || [];
    if (ch.length) {
      const ul = h('ul', 'hchg', null, c); ch.slice(0, 6).forEach(x => h('li', null, x, ul));
      if (ch.length > 6) { const dt = h('details', null, null, c); h('summary', 'hint', `… ${ch.length - 6} weitere Änderungen`, dt); const u2 = h('ul', 'hchg', null, dt); ch.slice(6).forEach(x => h('li', null, x, u2)); }
    }
    const bar = h('div', 'hbtns', null, c);
    h('button', null, '▶ Stand ansehen', bar).onclick = () => previewSnapshot(en.id);
    if (i > 0) h('button', null, '↺ Wiederherstellen', bar).onclick = () => restoreSnapshot(en.id, en);
  });
}
async function previewSnapshot(id) {
  const w = window.open('', 'praesi_preview');
  try {
    const d = await api('GET', '/api/history?id=' + encodeURIComponent(id));
    await queued(() => api('PUT', '/api/draft', d.project));
    const u = '/?preview=1&draft=1&slide=' + encodeURIComponent(d.project.start || '');
    if (w) { w.location.href = u; w.focus(); } else window.open(u, 'praesi_preview');
  } catch (e) { setStatus('Vorschau: ' + e.message, true); }
}
async function restoreSnapshot(id, en) {
  if (!confirm('Diesen Stand in den Editor laden?\n\nDeine jetzigen Änderungen bleiben über „Rückgängig“ erreichbar. Gespeichert wird erst, wenn du auf „Speichern“ klickst.')) return;
  try {
    const d = await api('GET', '/api/history?id=' + encodeURIComponent(id));
    pushHistory(); tab = 'slides'; buildTabs();
    pendingNote = 'Wiederhergestellt: ' + (en.note || fmtTs(en.ts));
    restore(JSON.stringify(d.project));
  } catch (e) { setStatus('Wiederherstellen: ' + e.message, true); }
}

// ═════════════════════════ Kopfzeile ═════════════════════════
function modal(html, buttons) {
  const m = $('modal'); m.hidden = false; m.innerHTML = '<div class="box"></div>'; const b = m.firstChild; b.innerHTML = html;
  const bar = h('div', 'btns', null, b); (buttons || [['Schließen']]).forEach(([l, fn]) => h('button', fn ? 'primary' : '', l, bar).onclick = () => { m.hidden = true; fn && fn(); });
  m.onclick = e => { if (e.target === m) m.hidden = true; };
  return b;
}
async function boot() {
  [M, P, C, MEDIA] = await Promise.all([api('GET', '/api/meta'), api('GET', '/api/project'), api('GET', '/api/config'), api('GET', '/api/media')]);
  selSlide = P.start || (P.slides[0] || {}).id;
  const pl = await api('GET', '/api/projects'), ps = $('projSel');
  pl.projects.forEach(n => { const o = h('option', null, n, ps); o.value = n; }); h('option', null, '＋ Neues Projekt …', ps).value = '__new'; ps.value = pl.current;
  ps.onchange = async () => {
    if (ps.value === '__new') { const n = prompt('Name des neuen Projekts (Buchstaben, Zahlen, - _)'); ps.value = pl.current; if (!n) return; try { await ensureSaved('switch'); await api('POST', '/api/projects', { name: n }); location.reload(); } catch (e) { alert(e.message); } }
    else { await ensureSaved('switch'); await api('POST', '/api/open', { name: ps.value }); location.reload(); }
  };
  $('title').oninput = e => { touch('title'); P.title = e.target.value; markDirty(); };
  $('undo').onclick = undo; $('redo').onclick = redo;
  $('preview').onclick = ev => ev.shiftKey ? previewSaved() : previewNow();
  buildSaveUi();
  try { HEAD = (await api('GET', '/api/history')).head; } catch (e) {}
  $('remoteBtn').onclick = async () => {
    const i = await api('GET', '/api/info'), net = i.host !== '127.0.0.1' && i.host !== 'localhost';
    const b = modal(`<h3>📱 Handy-Fernbedienung</h3>${net ? `<p>Im selben WLAN öffnen:</p><code>http://${i.lan}:${i.port}/remote?token=${i.token}</code><p>Beamer-Rechner / zweiter Bildschirm:</p><code>http://${i.lan}:${i.port}/?token=${i.token}</code>`
      : `<p>Der Server läuft nur lokal. Für die Fernbedienung neu starten mit:</p><code>python praesi.py ${i.project} --host 0.0.0.0</code><p class="hint">Dann zeigt das Terminal die Adressen mit Token. Lokal: <a href="/remote" target="_blank" style="color:var(--acc)">/remote</a></p>`}
      <p class="hint">Die Fernbedienung steuert den geöffneten Player (Pfeile, Weiter/Zurück, alle belegten Tasten) und zeigt Notizen.</p>`);
  };
  $('exportBtn').onclick = () => modal(`<h3>⬇ Export</h3><p><b>PDF</b> und <b>ODP</b> sind zum Offline-Zeigen; Animationen und Python-Aktionen entfallen. Die <b>PRESENTER-Datei</b> lässt sich wieder importieren.</p>`,
    [['PDF', async () => { const w = window.open('', '_blank'); await ensureSaved('export'); const u = '/p/' + encodeURIComponent($('projSel').value) + '/print.html'; if (w) w.location = u; else location.href = u; }],
     ['ODP', async () => { await ensureSaved('export'); location.href = '/export.odp'; }],
     ['PRESENTER-Datei (.zip)', async () => { await ensureSaved('export'); location.href = '/export.zip'; }],
     ['In Server-Ordner', async () => { await ensureSaved('export'); try { const r = await api('POST', '/api/export', {}); modal('<h3>Exportiert</h3><p>Auf dem Server gespeichert.</p>'); } catch (e) { alert(e.message); } }],
     ['Abbrechen']]);
  buildTabs(); render(); setStatus('Bereit');
}
boot().catch(e => { main.innerHTML = '<pre class="err" style="padding:20px">Fehler beim Laden: ' + esc(e.message) + '</pre>'; console.error(e); });
// Farbschema wechseln: jeder Klick nimmt das nächste
document.getElementById('schemeBtn').onclick = () => {
  const n = Object.keys(C.palettes);
  C.palette = viewDesign.sel = n[(n.indexOf(C.palette) + 1) % n.length];
  document.getElementById('schemeBtn').title = 'Farbschema: ' + C.palette;
  saveCfg(); render(); setStatus('Farbschema: ' + C.palette);
};
})();

// Tutorial beim ersten Besuch (je Browser)
(() => {
  try { if (localStorage.getItem('tutorial')) return; } catch { return; }
  const S = [['Willkommen', 'Kurzer Rundgang durch den Editor.'], ['Folien', 'Lege Folien an, ordne sie im Raster und wähle die Startfolie. Im Player wechselst du mit den Pfeiltasten.'],
    ['Elemente', 'Füge Texte, Bilder, Medien und Formen ein. Ebenen bestimmen, was oben liegt.'], ['Speichern', 'Speichere deine Änderungen. Der Verlauf zeigt, wer was geändert hat.'],
    ['Teilen', 'In den Einstellungen lädst du andere ein und veröffentlichst. Export gibt es als PDF, ODP oder ZIP.']];
  let i = 0; const d = document.createElement('dialog'); document.body.append(d);
  const done = () => { localStorage.setItem('tutorial', '1'); d.remove(); };
  const show = () => {
    d.innerHTML = `<h3>${S[i][0]}</h3><p>${S[i][1]}</p><button>Überspringen</button> <button>Zurück</button> <button>${i < S.length - 1 ? 'Weiter' : 'Fertig'}</button>`;
    const [skip, back, next] = d.querySelectorAll('button'); back.disabled = !i;
    skip.onclick = done; back.onclick = () => { i--; show(); }; next.onclick = () => ++i < S.length ? show() : done();
  };
  show(); d.showModal(); d.oncancel = done;
})();
