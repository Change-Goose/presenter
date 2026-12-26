// PRESENTER Player – läuft live (mit Server) und im statischen Export.
(() => {
'use strict';
const mk = (tag, cls, parent) => { const e = document.createElement(tag); if (cls) e.className = cls; if (parent) parent.append(e); return e; };
const $ = id => document.getElementById(id);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const qs = new URLSearchParams(location.search);
const DRAFT = qs.has('draft');   // Editor-Vorschau: ungespeicherten Stand des Bearbeiters laden
const V = qs.get('v');           // ältere Version einer veröffentlichten Präsentation
const SRC = (DRAFT ? '&draft=1' : '') + (V ? '&v=' + encodeURIComponent(V) : '');
let PRESENT = false, HOOKS = [];   // PRESENT = Bearbeiter/Fernbedienung: nur sie senden den Status

let P = null, LIVE = false, W = 1920, H = 1080, scale = 1;
let byId = {}, order = [], cur = null, curWrap = null, step = 0, navToken = 0, trans = null;
let started = false, autoplay = false, autoTimer = null, tStart = Date.now(), pal = null;
const master = { vol: 1, muted: false };
const tracks = {};
const overlays = new Map();
const cache = new Map();
let ui = {};

const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
const report = (event, extra) => {
  if (!LIVE) return;
  const body = Object.assign({ event, slide: cur && cur.id, step }, extra);
  if (PRESENT) post('api/state', body).catch(() => {});
  else if (HOOKS.includes(event)) viewerHook(body);
};
async function viewerHook(body) {
  try { const j = await (await post('api/event', body)).json(); for (const c of j.commands || []) await handleCmd(c); } catch (e) {}
}

// ───────── Keyframes ─────────
const IN = {
  fade: [{ opacity: 0 }, { opacity: 1 }],
  up: [{ opacity: 0, transform: 'translateY(90px)' }, { opacity: 1, transform: 'none' }],
  down: [{ opacity: 0, transform: 'translateY(-90px)' }, { opacity: 1, transform: 'none' }],
  left: [{ opacity: 0, transform: 'translateX(120px)' }, { opacity: 1, transform: 'none' }],
  right: [{ opacity: 0, transform: 'translateX(-120px)' }, { opacity: 1, transform: 'none' }],
  zoom: [{ opacity: 0, transform: 'scale(.55)' }, { opacity: 1, transform: 'none' }],
  flip: [{ opacity: 0, transform: 'perspective(900px) rotateY(-90deg)' }, { opacity: 1, transform: 'none' }],
  wipe: [{ clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0 0 0)' }],
  bounce: [{ opacity: 0, transform: 'translateY(-320px)', offset: 0 }, { opacity: 1, transform: 'translateY(0)', offset: .55 },
           { transform: 'translateY(-44px)', offset: .72 }, { transform: 'translateY(0)', offset: .86 },
           { transform: 'translateY(-14px)', offset: .94 }, { transform: 'none', offset: 1 }],
};
const OV = {
  fade: [{ opacity: 0 }, { opacity: 1 }],
  zoom: [{ opacity: 0, transform: 'scale(.7)' }, { opacity: 1, transform: 'none' }],
  up: [{ transform: 'translateY(100%)' }, { transform: 'none' }],
  down: [{ transform: 'translateY(-100%)' }, { transform: 'none' }],
  left: [{ transform: 'translateX(100%)' }, { transform: 'none' }],
  right: [{ transform: 'translateX(-100%)' }, { transform: 'none' }],
};
const DIRV = { right: [1, 0], left: [-1, 0], down: [0, 1], up: [0, -1] };

// ───────── Aufbau ─────────
async function boot() {
  let every = [];
  try {
    const r = await fetch('api/ping'), j = r.ok ? await r.json() : {};
    LIVE = j.praesi === true; PRESENT = !!j.present; HOOKS = j.events || []; every = j.every || [];
  } catch (e) { LIVE = false; }
  if (V) document.querySelectorAll('link[href^="theme.css"]').forEach(l => l.href = 'theme.css?v=' + encodeURIComponent(V));
  P = await (await fetch('project.json?' + Date.now() + SRC)).json();
  document.body.innerHTML = `
  <div id="viewport"><div id="stage">
    <div id="under" class="layer"></div><div id="slides" class="layer"></div><div id="over" class="layer"></div>
    <div id="overlays" class="layer"></div><canvas id="fx" class="layer"></canvas><canvas id="draw" class="layer"></canvas>
    <div id="progress"><i></i></div><div id="num"></div></div></div>
  <div id="laser"></div><div id="overview" hidden></div><div id="notes" hidden></div><div id="help" hidden></div>
  <div id="toasts"></div><div id="blackout"></div><div id="start" hidden></div>`;
  ['stage', 'under', 'slides', 'over', 'overlays', 'fx', 'draw', 'progress', 'num', 'laser', 'overview', 'notes', 'help', 'toasts', 'blackout', 'start']
    .forEach(k => ui[k] = $(k));
  applyProject(true);
  addEventListener('resize', fit);
  bindInput();
  setInterval(tick, 1000);
  if (LIVE && PRESENT) pollLoop();
  else every.forEach((sec, i) => setInterval(() => { if (started && cur) viewerHook({ event: 'every', i, slide: cur.id }); }, sec * 1000));
  const preview = qs.has('preview');
  const want = qs.get('slide');
  if (preview || !P.settings.startScreen) { await begin(want && byId[want] ? want : null); }
  else showStart();
}

function indexProject() {
  byId = {}; P.slides.forEach(s => byId[s.id] = s);
  order = P.slides.filter(s => s.pos).sort((a, b) => a.pos.r - b.pos.r || a.pos.c - b.pos.c);
  W = P.stage.w; H = P.stage.h;
}

function applyProject(first) {
  indexProject();
  document.title = P.title || 'Präsentation';
  ui.fx.width = ui.draw.width = W; ui.fx.height = ui.draw.height = H;
  document.documentElement.style.setProperty('--ar', W / H);
  if (!pal || !P._theme.palettes.some(p => p.slug === pal)) pal = null;
  if (pal) document.documentElement.dataset.palette = pal;
  fit();
  syncTracks();
  ui.progress.style.display = P.settings.progress ? '' : 'none';
}

function fit() {
  scale = Math.min(innerWidth / W, innerHeight / H);
  ui.stage.style.width = W + 'px'; ui.stage.style.height = H + 'px';
  ui.stage.style.transform = `translate(${(innerWidth - W * scale) / 2}px,${(innerHeight - H * scale) / 2}px) scale(${scale})`;
}

function showStart() {
  ui.start.hidden = false;
  ui.start.innerHTML = `<div><h1>${esc(P.title)}</h1><p>Klick oder Enter zum Starten</p><small>? = Tastenübersicht</small></div>`;
  ui.start.onclick = () => begin();
}

async function begin(slideId) {
  if (started) return;
  started = true; ui.start.hidden = true; tStart = Date.now();
  if (P.settings.fullscreenOnStart && !qs.has('preview') && document.documentElement.requestFullscreen)
    document.documentElement.requestFullscreen().catch(() => {});
  await show(slideId || P.start || (order[0] && order[0].id) || (P.slides[0] && P.slides[0].id), { instant: true });
  Object.values(tracks).forEach(t => t.def.autostart && playTrack(t));
  report('start');
}

// ───────── Folien laden ─────────
function slideHtml(id) {
  if (!cache.has(id)) {
    const url = `slides/${encodeURIComponent(id)}.html?${SRC}`;
    const load = () => fetch(url).then(r => { if (!r.ok) throw new Error('Folie fehlt'); return r.text(); });
    const p = load().catch(() => sleep(500).then(load));         // einmal neu versuchen
    p.catch(() => cache.delete(id));                              // Fehlschläge nie merken
    cache.set(id, p);
  }
  return cache.get(id);
}
async function buildSlide(s, o = {}) {
  const wrap = mk('div', 'sw'); wrap.dataset.id = s.id;
  wrap.innerHTML = await slideHtml(s.id);
  if (o.noSteps) wrap.querySelectorAll('.el').forEach(e => e.dataset.step = 0);
  tickClock(wrap);
  return wrap;
}
const inner = e => e.firstElementChild;
function prepareSteps(wrap, upTo) {
  wrap.querySelectorAll('.el').forEach(e => { if ((+e.dataset.step || 0) > upTo) inner(e).style.visibility = 'hidden'; });
}
function playIn(wrap, offset, filter) {
  wrap.querySelectorAll('.el').forEach(e => {
    const st = +e.dataset.step || 0;
    if (filter && !filter(st)) return;
    inner(e).style.visibility = '';
    const k = IN[e.dataset.in];
    if (k) inner(e).animate(k, { duration: +e.dataset.dur || 700, delay: (+e.dataset.delay || 0) + offset, easing: 'cubic-bezier(.22,.9,.3,1)', fill: 'backwards' });
  });
}

// ───────── Navigation ─────────
function neighbor(s, dir) {
  if (!s.pos) return null;
  const [dc, dr] = DIRV[dir];
  let c = s.pos.c + dc, r = s.pos.r + dr;
  const { cols, rows } = P.grid;
  while (c >= 0 && c < cols && r >= 0 && r < rows) {
    const n = order.find(x => x.pos.c === c && x.pos.r === r);
    if (n) return n;
    if (!P.settings.skipEmpty) return null;
    c += dc; r += dr;
  }
  return null;
}
function autoDir(a, b) {
  if (!a || !b || !a.pos || !b.pos) return null;
  const dc = b.pos.c - a.pos.c, dr = b.pos.r - a.pos.r;
  if (!dc && !dr) return null;
  return Math.abs(dc) >= Math.abs(dr) ? [Math.sign(dc), 0] : [0, Math.sign(dr)];
}
function pickTransition(prev, s, o) {
  let t = s.transition || 'inherit';
  if (t === 'inherit') t = o.dir ? 'slide' : (o.auto ? 'auto' : (P.settings.gotoMode || 'auto'));
  if (t === 'auto' || t === 'slide') {
    const d = o.dir ? DIRV[o.dir] : autoDir(prev, s);
    return d ? { type: 'slide', dx: d[0], dy: d[1] } : { type: 'fade' };
  }
  return { type: t };
}

async function show(id, o = {}) {
  const s = byId[id]; if (!s) return false;
  endTrans();
  const my = ++navToken;
  let wrap;
  try { wrap = await buildSlide(s); } catch (e) { toast('Folie konnte nicht geladen werden', 'err'); return false; }
  if (my !== navToken) return false;
  const prev = cur, prevWrap = curWrap, dur = P.settings.duration;
  cur = s; curWrap = wrap;
  const keep = o.keepStep ? o.step || 0 : 0;
  prepareSteps(wrap, o.revealAll ? 1e9 : keep);
  step = o.revealAll ? Math.max(0, ...stepList()) : keep;
  ui.slides.append(wrap);
  const T = (o.instant || !prev) ? { type: 'none' } : pickTransition(prev, s, o);
  if (prevWrap && (T.type === 'none' || !dur)) { killWrap(prevWrap); if (!o.keepStep) playIn(wrap, 0, st => st <= step); }
  else if (prevWrap) startTrans(prevWrap, wrap, T, dur);
  else if (!o.keepStep) playIn(wrap, 0, st => st <= step);
  if (P.settings.clearDrawing && !o.keepStep) clearDraw();
  afterEnter(prev, o);
  return true;
}

function startTrans(prevWrap, wrap, T, dur) {
  const o = { duration: dur, easing: P.settings.easing, fill: 'both' };
  const A = [];
  wrap.style.zIndex = 2; prevWrap.style.zIndex = 1;
  if (T.type === 'slide') {
    A.push(wrap.animate([{ transform: `translate(${T.dx * 100}%,${T.dy * 100}%)` }, { transform: 'translate(0,0)' }], o));
    A.push(prevWrap.animate([{ transform: 'translate(0,0)' }, { transform: `translate(${-T.dx * 100}%,${-T.dy * 100}%)` }], o));
  } else if (T.type === 'zoom') {
    A.push(wrap.animate([{ opacity: 0, transform: 'scale(1.18)' }, { opacity: 1, transform: 'none' }], o));
    A.push(prevWrap.animate([{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'scale(.86)' }], o));
  } else if (T.type === 'flip') {
    A.push(wrap.animate([{ opacity: 0, transform: 'perspective(1800px) rotateY(80deg)' }, { opacity: 1, transform: 'none' }], o));
    A.push(prevWrap.animate([{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'perspective(1800px) rotateY(-80deg)' }], o));
  } else {
    A.push(wrap.animate([{ opacity: 0 }, { opacity: 1 }], o));
  }
  trans = { anims: A, prev: prevWrap };
  Promise.all(A.map(a => a.finished)).then(() => { if (trans && trans.prev === prevWrap) endTrans(); }).catch(() => {});
  playIn(wrap, dur * 0.45, st => st <= step);
}
function endTrans() {
  if (!trans) return;
  const t = trans; trans = null;
  t.anims.forEach(a => { try { a.cancel(); } catch (e) {} });
  killWrap(t.prev);
  if (curWrap) curWrap.style.zIndex = '';
}
function killWrap(w) { w.querySelectorAll('video,audio').forEach(m => { try { m.pause(); } catch (e) {} }); w.remove(); }

function afterEnter(prev, o) {
  const idx = order.indexOf(cur);
  ui.progress.firstElementChild.style.width = idx >= 0 ? ((idx + 1) / order.length * 100) + '%' : '0';
  ui.num.textContent = P.settings.slideNumber && idx >= 0 ? `${idx + 1} / ${order.length}` : '';
  curWrap.querySelectorAll('video[data-autoplay],audio[data-autoplay]').forEach(m => { m.muted = master.muted; m.volume = master.vol; m.play().catch(() => {}); });
  clearTimeout(autoTimer);
  if (autoplay && +cur.autoAdvance > 0) autoTimer = setTimeout(() => A.advance(), cur.autoAdvance * 1000);
  renderNotes();
  if (!o.keepStep) report('slide_enter', { prev: prev && prev.id });
}

async function move(dir) {
  if (!cur) return;
  const n = neighbor(cur, dir);
  if (!n) { if (!cur.pos && order.length) return gotoRef(P.start || order[0].id); return bounce(dir); }
  return show(n.id, { dir });
}
function bounce(dir) {
  if (!P.settings.edgeBounce || !DIRV[dir]) return;
  const [dx, dy] = DIRV[dir];
  ui.slides.animate([{ transform: 'translate(0,0)' }, { transform: `translate(${-dx * 46}px,${-dy * 46}px)` }, { transform: 'translate(0,0)' }],
    { duration: 300, easing: 'ease-out' });
}
function resolveSlide(ref) {
  if (byId[ref]) return byId[ref];
  const l = String(ref).toLowerCase();
  return P.slides.find(s => (s.name || '').toLowerCase() === l) || null;
}
async function gotoRef(ref, o = {}) { const s = resolveSlide(ref); if (s) return show(s.id, o); toast('Folie nicht gefunden: ' + ref, 'err'); }
async function stepSlide(d) {
  const i = order.indexOf(cur);
  if (i < 0) return gotoRef(P.start || (order[0] && order[0].id), { auto: true });
  let j = i + d;
  if (j >= order.length || j < 0) {
    if (!P.settings.loopEnd) return bounce(d > 0 ? 'right' : 'left');
    j = (j + order.length) % order.length;
  }
  return show(order[j].id, { auto: true, revealAll: d < 0 });
}

// ───────── Einblend-Schritte ─────────
function stepList() {
  if (!curWrap) return [];
  return [...new Set([...curWrap.querySelectorAll('.el')].map(e => +e.dataset.step || 0).filter(n => n > 0))].sort((a, b) => a - b);
}
function nextStep() { const n = stepList().find(n => n > step); return n === undefined ? null : n; }
function revealStep(n) { step = n; playIn(curWrap, 0, st => st === n); report('reveal'); }
function hideStep() {
  const done = stepList().filter(n => n <= step);
  if (!done.length) return false;
  const n = done[done.length - 1];
  curWrap.querySelectorAll('.el').forEach(e => { if ((+e.dataset.step || 0) === n) inner(e).style.visibility = 'hidden'; });
  step = done.length > 1 ? done[done.length - 2] : 0;
  return true;
}
function reveal(mode) {
  if (!curWrap) return;
  if (mode === 'reset') { prepareSteps(curWrap, 0); step = 0; }
  else if (mode === 'all') { const s0 = step; step = Math.max(0, ...stepList()); playIn(curWrap, 0, st => st > s0); }
  else { const n = nextStep(); if (n !== null) revealStep(n); }
}

// ───────── Spuren (globale Audio-/Video-Schleifen) ─────────
function syncTracks() {
  const wanted = new Set(P.tracks.map(t => t.id));
  Object.keys(tracks).forEach(id => { if (!wanted.has(id)) { tracks[id].node.pause(); tracks[id].node.remove(); delete tracks[id]; } });
  P.tracks.forEach(def => {
    const sig = JSON.stringify(def);
    const old = tracks[def.id];
    if (old && old.sig === sig) return;
    if (old && old.def.src === def.src && old.def.type === def.type) { old.def = def; old.sig = sig; styleTrack(old); return; }
    if (old) { old.node.pause(); old.node.remove(); }
    if (!def.src) { delete tracks[def.id]; return; }
    const video = def.type === 'video';
    const node = mk(video ? 'video' : 'audio', video ? 'track-video' : '');
    node.src = /^https?:/i.test(def.src) ? def.src : 'media/' + encodeURIComponent(def.src.split('/').pop());
    node.preload = 'auto'; node.playsInline = true; node.volume = 0;
    (video ? (def.layer === 'under' ? ui.under : ui.over) : document.body).append(node);
    const t = { def, node, sig, on: false, timer: null };
    tracks[def.id] = t; styleTrack(t);
  });
}
function styleTrack(t) {
  const d = t.def, n = t.node;
  n.loop = d.loop !== false;
  if (n.tagName === 'VIDEO') {
    Object.assign(n.style, { left: d.x + 'px', top: d.y + 'px', width: d.w + 'px', height: d.h + 'px', objectFit: d.fit || 'cover', transitionDuration: (d.fade || 0) + 'ms' });
    (d.layer === 'under' ? ui.under : ui.over).append(n);
    n.style.opacity = t.on ? d.opacity : 0;
  }
}
function fadeVol(t, target, ms, done) {
  clearInterval(t.timer);
  const n = t.node, from = n.volume, t0 = performance.now();
  if (!ms) { n.volume = clampV(target); done && done(); return; }
  t.timer = setInterval(() => {
    const k = Math.min(1, (performance.now() - t0) / ms);
    n.volume = clampV(from + (target - from) * k);
    if (k >= 1) { clearInterval(t.timer); done && done(); }
  }, 30);
}
const clampV = v => Math.max(0, Math.min(1, v));
async function playTrack(t) {
  t.on = true; t.paused = false;
  t.node.muted = master.muted;
  if (t.node.tagName === 'VIDEO') t.node.style.opacity = t.def.opacity;
  try { await t.node.play(); fadeVol(t, t.def.volume * master.vol, t.def.fade); }
  catch (e) { if (!t.node.error) toast('Browser blockiert die Wiedergabe – bitte einmal klicken', 'err'); }   // fehlende Datei: still überspringen
}
function stopTrack(t) {
  t.on = false;
  if (t.node.tagName === 'VIDEO') t.node.style.opacity = 0;
  fadeVol(t, 0, t.def.fade, () => { if (!t.on) { t.node.pause(); if (t.def.reset !== false) t.node.currentTime = 0; } });
}
function trackCmd(ref, mode) {
  const t = tracks[ref] || Object.values(tracks).find(x => (x.def.name || '').toLowerCase() === String(ref).toLowerCase());
  if (!t) return toast('Spur nicht gefunden: ' + ref, 'err');
  if (mode === 'toggle') mode = t.on ? 'stop' : 'play';
  if (mode === 'play') playTrack(t);
  else if (mode === 'stop') stopTrack(t);
  else if (mode === 'pause') {
    if (t.node.paused) { t.node.play(); fadeVol(t, t.def.volume * master.vol, 200); }
    else fadeVol(t, 0, 200, () => t.node.pause());
  }
}
function applyVolume() {
  Object.values(tracks).forEach(t => { t.node.muted = master.muted; if (t.on) fadeVol(t, t.def.volume * master.vol, 150); });
  document.querySelectorAll('.sw video,.sw audio').forEach(m => { m.muted = master.muted; m.volume = master.vol; });
}

// ───────── Überlagerungen ─────────
async function overlayToggle(ref, anim) {
  const s = resolveSlide(ref); if (!s) return toast('Folie nicht gefunden: ' + ref, 'err');
  anim = OV[anim] ? anim : 'fade';
  const old = overlays.get(s.id);
  if (old) return overlayClose(s.id);
  const wrap = await buildSlide(s, { noSteps: true });
  wrap.className = 'ov';
  ui.overlays.append(wrap);
  overlays.set(s.id, { wrap, anim });
  wrap.animate(OV[anim], { duration: 500, easing: 'cubic-bezier(.22,.9,.3,1)', fill: 'backwards' });
  playIn(wrap, 150);
  wrap.querySelectorAll('video[data-autoplay],audio[data-autoplay]').forEach(m => m.play().catch(() => {}));
}
async function overlayClose(id) {
  const o = overlays.get(id); if (!o) return;
  overlays.delete(id);
  const a = o.wrap.animate([...OV[o.anim]].reverse(), { duration: 350, easing: 'ease-in', fill: 'forwards' });
  try { await a.finished; } catch (e) {}
  killWrap(o.wrap);
}

// ───────── Effekte, Zeichnen, Laser ─────────
function confetti() {
  const g = ui.fx.getContext('2d'), cs = getComputedStyle(document.documentElement);
  const cols = ['primary', 'secondary', 'accent', 'text'].map(n => cs.getPropertyValue('--c-' + n).trim() || '#fff');
  const ps = Array.from({ length: 240 }, () => ({ x: W / 2 + (Math.random() - .5) * 400, y: H * .95, vx: (Math.random() - .5) * 36,
    vy: -(20 + Math.random() * 32), r: 10 + Math.random() * 16, a: Math.random() * 6, va: (Math.random() - .5) * .5, c: cols[(Math.random() * cols.length) | 0] }));
  const t0 = performance.now();
  (function f(t) {
    g.clearRect(0, 0, W, H); let alive = 0;
    ps.forEach(p => {
      p.vy += .9; p.vx *= .99; p.x += p.vx; p.y += p.vy; p.a += p.va;
      if (p.y < H + 80) { alive++; g.save(); g.translate(p.x, p.y); g.rotate(p.a); g.fillStyle = p.c; g.fillRect(-p.r / 2, -p.r / 4, p.r, p.r / 2); g.restore(); }
    });
    if (alive && t - t0 < 7000) requestAnimationFrame(f); else g.clearRect(0, 0, W, H);
  })(t0);
}
function effect(name) {
  if (name === 'confetti') confetti();
  else if (name === 'flash') { const d = mk('div', '', ui.stage); d.style.cssText = 'position:absolute;inset:0;background:#fff;z-index:90;pointer-events:none'; d.animate([{ opacity: .95 }, { opacity: 0 }], { duration: 600 }).finished.then(() => d.remove()); }
  else if (name === 'shake') ui.stage.animate([{ transform: ui.stage.style.transform }, ...[-22, 20, -16, 12, -6, 0].map(x => ({ transform: ui.stage.style.transform + ` translateX(${x}px)` }))], { duration: 520 });
}
let pen = false, drawing = false, last = null;
function clearDraw() { ui.draw.getContext('2d').clearRect(0, 0, W, H); }
function penPt(e) { const r = ui.draw.getBoundingClientRect(); return [(e.clientX - r.left) * W / r.width, (e.clientY - r.top) * H / r.height]; }
function bindDraw() {
  const g = ui.draw.getContext('2d');
  ui.draw.addEventListener('pointerdown', e => { if (!pen) return; drawing = true; last = penPt(e); ui.draw.setPointerCapture(e.pointerId); });
  ui.draw.addEventListener('pointermove', e => {
    if (!drawing) return; const p = penPt(e);
    g.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue('--c-accent').trim() || '#f33';
    g.lineWidth = 8; g.lineCap = g.lineJoin = 'round';
    g.beginPath(); g.moveTo(last[0], last[1]); g.lineTo(p[0], p[1]); g.stroke(); last = p;
  });
  ui.draw.addEventListener('pointerup', () => drawing = false);
}

// ───────── Overlay-UI: Gitter, Notizen, Hilfe ─────────
async function toggleOverview() {
  const o = ui.overview;
  if (!o.hidden) { o.hidden = true; return; }
  o.hidden = false;
  const { cols, rows } = P.grid;
  o.innerHTML = `<h2>${esc(P.title)} – Foliengitter  <span style="color:#778;font-weight:400">(Klick = springen, Esc = schließen)</span></h2><div class="ov-grid" style="grid-template-columns:repeat(${cols},1fr)"></div>`;
  const grid = o.querySelector('.ov-grid');
  const cell = (s, parent) => {
    const c = mk('div', 'ov-cell' + (s === cur ? ' cur' : ''), parent);
    c.style.setProperty('--ar', W / H);
    const th = mk('div', 'ov-thumb', c); th.style.width = W + 'px'; th.style.height = H + 'px';
    slideHtml(s.id).then(h => { th.innerHTML = h; }).catch(() => {});
    mk('div', 'ov-label', c).textContent = (s.id === P.start ? '★ ' : '') + (order.indexOf(s) >= 0 ? order.indexOf(s) + 1 + ' · ' : '') + s.name;
    c.onclick = () => { o.hidden = true; show(s.id, { auto: true }); };
    return c;
  };
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
    const s = order.find(x => x.pos.c === c && x.pos.r === r);
    if (s) cell(s, grid); else mk('div', 'ov-cell empty', grid).style.setProperty('--ar', W / H);
  }
  const pool = P.slides.filter(s => !s.pos);
  if (pool.length) { const h2 = mk('h2', '', o); h2.style.marginTop = '24px'; h2.textContent = 'Nicht im Raster (Überlagerungen / Sprungziele)'; const pl = mk('div', 'ov-pool', o); pool.forEach(s => cell(s, pl)); }
  requestAnimationFrame(() => o.querySelectorAll('.ov-cell').forEach(c => { const th = c.querySelector('.ov-thumb'); if (th) th.style.transform = `scale(${c.clientWidth / W})`; }));
}
function renderNotes() {
  if (ui.notes.hidden) return;
  const idx = order.indexOf(cur), el = Math.floor((Date.now() - tStart) / 1000);
  const t = `${String(Math.floor(el / 60)).padStart(2, '0')}:${String(el % 60).padStart(2, '0')}`;
  ui.notes.innerHTML = `<div class="hd"><span>Folie ${idx >= 0 ? idx + 1 : '–'} / ${order.length} · ${esc(cur ? cur.name : '')}</span><span class="t">${t}</span></div><div class="body">${esc((cur && cur.notes) || '(keine Notizen)')}</div>`;
}
function toggleHelp() {
  const h = ui.help;
  if (!h.hidden) { h.hidden = true; return; }
  const rows = P.bindings.map(b => {
    let arg = b.arg;
    if (b.action === 'goto' || b.action === 'overlay') arg = (byId[b.arg] || {}).name || b.arg;
    if (b.action.startsWith('track_')) arg = ((P.tracks.find(t => t.id === b.arg) || {}).name) || b.arg;
    return `<tr><td><kbd>${esc(prettyKey(b.key))}</kbd></td><td>${esc((P._actions || {})[b.action] || b.action)}</td><td style="color:#9ab">${esc(arg || '')}</td></tr>`;
  }).join('');
  h.innerHTML = `<h2>Tastenübersicht <span style="color:#778;font-weight:400;font-size:16px">(Esc = schließen)</span></h2><table>${rows}</table>`;
  h.hidden = false;
}
function toast(text, kind) {
  const t = mk('div', 'toast' + (kind === 'err' ? ' err' : ''), ui.toasts); t.textContent = text;
  setTimeout(() => t.remove(), 2400);
}
function closeTop() {
  for (const k of ['help', 'overview']) if (!ui[k].hidden) { ui[k].hidden = true; return true; }
  return false;
}
function tickClock(root) {
  const s = new Date().toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
  (root || document).querySelectorAll('[data-var=clock]').forEach(n => n.textContent = s);
}
function tick() { tickClock(); renderNotes(); }

// ───────── Python / Live-Befehle ─────────
async function py(name, arg) {
  if (!LIVE) return toast('Python-Aktionen brauchen den laufenden Server (praesi.py)', 'err');
  try {
    const j = await (await post('api/action', { name, arg, slide: cur && cur.id })).json();
    if (j.error && !(j.commands || []).length) toast(j.error, 'err');
    for (const c of j.commands || []) await handleCmd(c);
  } catch (e) { toast('Server nicht erreichbar', 'err'); }
}
function setText(name, text) {
  const roots = [curWrap, ...[...overlays.values()].map(o => o.wrap)].filter(Boolean);
  roots.forEach(r => r.querySelectorAll('.el').forEach(e => {
    if (e.dataset.name !== name) return;
    const t = e.querySelector('.txt'); if (!t) return;
    t.replaceChildren(...String(text).split('\n').map(l => { const p = document.createElement('p'); p.textContent = l || '\u00a0'; return p; }));
  }));
}
async function handleCmd(c) {
  if (c.t === 'key') return handleKey(c.key);
  if (c.t === 'action') return run(c.action, c.arg, c.arg2);
  if (c.t === 'toast') return toast(c.text, c.kind);
  if (c.t === 'set') return setText(c.target, c.text);
  if (c.t === 'reload') return reload();
}
async function pollLoop() {
  let last = null;
  for (;;) {
    try {
      const r = await fetch('api/events' + (last === null ? '' : `?since=${last}&wait=1`));
      if (!r.ok) throw new Error('auth');
      const j = await r.json();
      if (last !== null) for (const e of j.events) { try { await handleCmd(e); } catch (err) { console.error(err); } }
      last = j.last;
    } catch (e) { await sleep(2000); }
  }
}
async function reload() {
  const id = cur && cur.id, st = step;
  P = await (await fetch('project.json?' + Date.now() + SRC)).json();
  cache.clear();
  document.querySelectorAll('link[href^="theme.css"]').forEach(l => l.href = 'theme.css?' + Date.now());
  applyProject();
  if (id && byId[id]) await show(id, { instant: true, keepStep: true, step: st });
  else if (started) await show(P.start || (order[0] && order[0].id), { instant: true });
  if (!ui.start.hidden) showStart();
}

// ───────── Aktionen & Tasten ─────────
function palette(a) {
  const ps = P._theme.palettes; if (!ps.length) return;
  let i = ps.findIndex(p => p.slug === (pal || P._theme.active));
  const hit = ps.find(p => p.slug === a || p.name === a);
  const n = hit || ps[(i + 1) % ps.length];
  pal = n.slug; document.documentElement.dataset.palette = pal; toast('Farbschema: ' + n.name);
}
const A = {
  move: a => move(a), goto: a => gotoRef(a), next: () => stepSlide(1), prev: () => stepSlide(-1),
  advance: async () => { const n = nextStep(); if (n !== null) revealStep(n); else await stepSlide(1); },
  back: async () => { if (!hideStep()) await stepSlide(-1); },
  start: () => gotoRef(P.start || (order[0] && order[0].id), { auto: true }),
  reveal: a => reveal(a),
  track_toggle: a => trackCmd(a, 'toggle'), track_play: a => trackCmd(a, 'play'), track_stop: a => trackCmd(a, 'stop'), track_pause: a => trackCmd(a, 'pause'),
  tracks_stop: () => Object.values(tracks).forEach(t => t.on && stopTrack(t)),
  mute: () => { master.muted = !master.muted; applyVolume(); toast(master.muted ? 'Ton aus' : 'Ton an'); },
  volume: a => { master.vol = clampV(master.vol + (a === 'down' ? -.1 : .1)); applyVolume(); toast('Lautstärke ' + Math.round(master.vol * 100) + ' %'); },
  overlay: (a, b) => overlayToggle(a, b), overlay_close: () => [...overlays.keys()].forEach(overlayClose),
  effect: a => effect(a),
  blackout: a => { const b = ui.blackout; const on = b.classList.contains('on') && b.classList.contains(a === 'white' ? 'white' : 'black'); b.classList.toggle('white', a === 'white'); b.classList.toggle('black', a !== 'white'); b.classList.toggle('on', !on); },
  palette: a => palette(a),
  overview: toggleOverview, notes: () => { ui.notes.hidden = !ui.notes.hidden; renderNotes(); },
  timer_reset: () => { tStart = Date.now(); renderNotes(); toast('Timer zurückgesetzt'); },
  laser: () => document.body.classList.toggle('laser'),
  draw: () => { pen = !pen; document.body.classList.toggle('pen', pen); toast(pen ? 'Zeichnen an (C = löschen)' : 'Zeichnen aus'); },
  draw_clear: clearDraw,
  fullscreen: () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen().catch(() => {}),
  autoplay: () => { autoplay = !autoplay; toast('Automatischer Ablauf ' + (autoplay ? 'an' : 'aus')); clearTimeout(autoTimer); if (autoplay && cur && +cur.autoAdvance > 0) autoTimer = setTimeout(() => A.advance(), cur.autoAdvance * 1000); },
  help: toggleHelp, python: (a, b) => py(a, b), reload: () => reload(),
};
async function run(action, arg, arg2) {
  const f = A[action];
  try { if (f) await f(arg, arg2); else toast('Unbekannte Aktion: ' + action, 'err'); } catch (e) { console.error(e); toast('Fehler: ' + e.message, 'err'); }
}
function handleKey(k) {
  const bs = (P.bindings || []).filter(b => b.key === k);
  if (!bs.length) return false;
  (async () => { for (const b of bs) await run(b.action, b.arg, b.arg2); })();
  return true;
}

function bindInput() {
  bindDraw();
  addEventListener('keydown', e => {
    const t = e.target;
    if (t && t.matches && t.matches('input,textarea,select,[contenteditable]')) return;
    if (!started) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); begin(); } return; }
    const k = keyName(e); if (!k) return;
    if (k === 'Escape' && closeTop()) { e.preventDefault(); return; }
    if (handleKey(k)) e.preventDefault();
  });
  let idle = null;
  addEventListener('mousemove', e => {
    ui.laser.style.left = e.clientX + 'px'; ui.laser.style.top = e.clientY + 'px';
    document.body.classList.remove('idle'); clearTimeout(idle);
    const ms = P.settings.cursorHideMs; if (ms > 0) idle = setTimeout(() => document.body.classList.add('idle'), ms);
  });
  addEventListener('click', e => {
    if (!started || !P.settings.clickAdvance || pen || e.target.closest('#overview,#help,#notes')) return;
    run('advance');
  });
  addEventListener('contextmenu', e => { if (started && P.settings.clickAdvance && !pen) { e.preventDefault(); run('back'); } });
  let tx = null, ty = null;
  addEventListener('touchstart', e => { tx = e.touches[0].clientX; ty = e.touches[0].clientY; }, { passive: true });
  addEventListener('touchend', e => {
    if (tx === null || !started) return;
    const dx = e.changedTouches[0].clientX - tx, dy = e.changedTouches[0].clientY - ty; tx = null;
    if (Math.max(Math.abs(dx), Math.abs(dy)) < 60) return;
    if (Math.abs(dx) > Math.abs(dy)) run('move', dx < 0 ? 'right' : 'left'); else run('move', dy < 0 ? 'down' : 'up');
  }, { passive: true });
}

// Fehlende Bilder/Videos/Töne werden einfach ausgeblendet
addEventListener('error', e => { const t = e.target; if (t && /^(IMG|VIDEO|AUDIO)$/.test(t.tagName)) t.style.display = 'none'; }, true);

boot().catch(e => { document.body.innerHTML = '<pre style="color:#fff;padding:20px">Fehler beim Laden: ' + esc(e.message) + '</pre>'; console.error(e); });
})();
