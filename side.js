// Seitenleiste in /p/NAME/: Infos, Versionen, Like/Dislike, Merken. Stimmen und Gemerktes bleiben im Browser (praesi_store).
(() => {
  const KEY = 'praesi_store';
  let st = {};
  try { st = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) {}
  st.id = st.id || Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('');
  st.votes = st.votes || {}; st.saved = st.saved || [];
  const keep = () => { try { localStorage.setItem(KEY, JSON.stringify(st)); } catch (e) {} };
  const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(Object.assign({ vid: st.id }, body)) });
  const el = (tag, parent, text) => { const e = document.createElement(tag); if (text != null) e.textContent = text; parent.append(e); return e; };
  const date = s => s ? new Date(s).toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' }) : 'unbekannt';

  const css = el('style', document.head, `
#sideBtn,#side{position:fixed;z-index:2147483001;font:14px/1.5 'Courier New',monospace;color:#f0eeff;background:#08061c}
#sideBtn{left:0;top:40%;border:0;border-radius:0 6px 6px 0;padding:.8em .6em;cursor:pointer;opacity:0;transition:opacity .25s;box-shadow:3px 0 0 #3d8bff}
#sideBtn.on,#sideBtn:focus-visible{opacity:.9}
#side{left:0;top:0;bottom:0;width:min(84vw,300px);overflow:auto;padding:16px;box-sizing:border-box;border-right:2px solid #3d8bff;cursor:auto}
#side[hidden]{display:none}
#side h2{font-size:18px;margin:0 0 12px;overflow-wrap:anywhere} #side dl{margin:0 0 14px} #side dt{opacity:.65} #side dd{margin:0 0 8px;overflow-wrap:anywhere}
#side button{font:inherit;font-weight:700;color:inherit;background:#1d1951;border:2px solid transparent;border-radius:4px;padding:.4em .7em;margin:0 6px 8px 0;cursor:pointer}
#side button[aria-pressed=true]{border-color:#3dff9a} #side a{color:#3d8bff} #side a.on{color:#3dff9a} #side li{margin:.4em 0}
#side ul{padding-left:1.1em} #side summary{cursor:pointer;margin:8px 0}`);
  const btn = el('button', document.documentElement, 'Info'); btn.id = 'sideBtn';
  const box = el('aside', document.documentElement); box.id = 'side'; box.hidden = true;
  // Klicks und Wischen in der Leiste sollen keine Folie weiterschalten
  [btn, box].forEach(n => ['click', 'contextmenu', 'touchstart', 'touchend', 'keydown'].forEach(ev => n.addEventListener(ev, e => e.stopPropagation())));
  let t;
  const peek = () => { btn.classList.add('on'); clearTimeout(t); t = setTimeout(() => btn.classList.remove('on'), 2500); };
  ['mousemove', 'touchstart'].forEach(ev => addEventListener(ev, peek, { passive: true }));
  peek();

  function render(i) {
    const open = box.querySelector('details')?.open;
    box.textContent = '';
    el('button', box, 'Schließen').onclick = () => { box.hidden = true; };
    el('h2', box, i.title);
    const dl = el('dl', box);
    [['Folien', i.slides], ['Erstellt von', i.owner], ['Erstellt am', date(i.created)]].forEach(([k, v]) => { el('dt', dl, k); el('dd', dl, v); });
    const vote = v => async () => {
      const value = i.mine === v ? 0 : v, r = await post('api/vote', { value });
      if (!r.ok) return alert((await r.json()).error);
      if (value) st.votes[i.name] = value; else delete st.votes[i.name];
      keep(); render(Object.assign(await r.json(), { versions: i.versions }));
    };
    const up = el('button', box, `+ ${i.up}`); up.title = 'Gefällt mir'; up.ariaPressed = i.mine === 1; up.onclick = vote(1);
    const down = el('button', box, `− ${i.down}`); down.title = 'Gefällt mir nicht'; down.ariaPressed = i.mine === -1; down.onclick = vote(-1);
    el('div', box, `# ${i.score > 0 ? '+' : ''}${i.score}`);
    const save = el('button', box, i.saved ? 'Gemerkt' : 'Merken'); save.ariaPressed = i.saved;
    save.onclick = async () => {
      const on = !i.saved, r = await post('api/mark', { on });
      if (!r.ok) return alert((await r.json()).error);
      st.saved = st.saved.filter(n => n !== i.name); if (on) st.saved.push(i.name);
      keep(); render(Object.assign(await r.json(), { versions: i.versions }));
    };
    if (i.versions.length) {
      const d = el('details', box); d.open = !!open; el('summary', d, 'Version wechseln');
      const ul = el('ul', d), cur = new URLSearchParams(location.search).get('v') || '';
      [{ id: '', label: 'Aktuell' }, ...i.versions.map(v => ({ id: v.id, label: `${date(v.ts)}, ${v.slides} Folien${v.note ? ': ' + v.note : ''}` }))].forEach(v => {
        const a = el('a', el('li', ul), v.label); a.href = v.id ? '?v=' + encodeURIComponent(v.id) : './'; if (v.id === cur) a.className = 'on';
      });
    }
    const v = new URLSearchParams(location.search).get('v'), vq = v ? '?v=' + encodeURIComponent(v) : '';
    const ex = el('p', box, ''); ex.append('Export: '); [['PDF', 'print.html'], ['ODP', 'export.odp'], ['PRESENTER-Datei', 'export.zip']].forEach(([n, u]) => { el('a', ex, n).href = u + vq; ex.append('  '); });
    const nav = el('p', box); el('a', nav, 'Entdecken').href = '/entdecken'; nav.append('  '); el('a', nav, 'Gemerkt').href = '/gemerkt';
  }
  btn.onclick = async () => {
    if (!box.hidden) { box.hidden = true; return; }
    const r = await fetch('api/side?vid=' + st.id, { cache: 'no-store' });
    if (r.ok) { render(await r.json()); box.hidden = false; }
  };
  post('api/view').catch(() => {});
})();
