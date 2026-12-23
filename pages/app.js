const T = new URLSearchParams(location.search).get('t') || '', $ = (q, e = document) => e.querySelector(q), main = $('#main');
const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`), url = p => `${p}?t=${encodeURIComponent(T)}`;
const time = s => { s = Math.max(0, s); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = String(Math.floor(s % 60)).padStart(2, '0'); return h ? `${h}:${String(m).padStart(2, '0')}:${x}` : `${m}:${x}`; };
const busy = v => ['waiting', 'looking', 'making'].includes(v.state), many = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
let V = null, view = 0, cur = 0, drag = null, quiet;

async function api(path, body, method) {
  let r;
  try { r = await fetch('/api/videos' + path, { method: method || (body ? 'POST' : 'GET'), headers: { 'x-token': T, 'content-type': 'application/json' }, body: body ? JSON.stringify(body) : undefined }); }
  catch { throw new Error('The program is not running any more. Start it again.'); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'That did not work.');
  return d;
}
function say(t) { $('#live').textContent = t; clearTimeout(quiet); quiet = setTimeout(() => $('#live').textContent = '', 7000); }
const tried = f => async (...a) => { try { return await f(...a); } catch (e) { say(e.message); } };

/* ---- start */
const states = v => busy(v) ? (v.state === 'waiting' ? 'Waiting for its turn' : `${v.step} ${Math.round(v.progress * 100)}%`) : v.state === 'ready' ? (v.made ? 'Upright video made' : v.check ? `${many(v.check, 'shot')} to check` : 'Ready to make') : v.message || 'Stopped';
async function start(id) {
  V = null; $('#where').textContent = ''; document.title = 'Verticalify';
  main.innerHTML = `<div class="start"><div class="drop"><div><h1>Turn a wide video upright</h1><p>It finds who or what each shot is about and moves an upright window over it. You check the shots it was not sure of.</p>
    <p id="how" hidden>Drop videos here, or choose them.</p><div class="acts" id="picks" hidden><button class="btn main" data-pick="files">Choose videos</button><button class="btn" data-pick="folder">Choose a folder</button></div>
    <form class="path"><label for="p">Path of a video or a folder</label><input type="text" id="p" autocomplete="off" spellcheck="false"><button class="btn main" id="add">Add it</button></form></div><div class="shapes" aria-hidden="true"><i></i></div></div>
    <div id="bad" class="say" role="alert" hidden></div><section aria-labelledby="l"><h2 id="l">Your videos</h2><div id="list"><p class="muted">Loading the list</p></div></section></div>`;
  const hasWindow = () => { if (window.pywebview?.api) $('#picks') && ($('#picks').hidden = false, $('#add').classList.remove('main'), $('#how').hidden = false); }; hasWindow(); addEventListener('pywebviewready', hasWindow, { once: true });
  $('.path').onsubmit = e => { e.preventDefault(); const p = $('#p').value.trim(); p ? addPaths([p]) : say('Paste the path first.'); };
  for (const b of main.querySelectorAll('[data-pick]')) b.onclick = async () => addPaths(await window.pywebview.api['pick_' + b.dataset.pick]());
  let last = '';
  while (id === view) {
    try {
      const vs = await api(''); if (id !== view) return; const now = JSON.stringify(vs);
      if (now !== last) { last = now; const had = document.activeElement?.dataset?.rm; $('#list').innerHTML = vs.length ? `<ul class="list">${vs.map(v => `<li>${v.count ? `<img src="${url(`/api/videos/${encodeURIComponent(v.id)}/picture/${Math.floor(v.seconds * v.fps / 3)}`)}" alt="" width="128" height="72">` : '<span class="blank"></span>'}<div><a href="#/v/${encodeURIComponent(v.id)}">${esc(v.name)}</a><p class="small muted">${time(v.seconds)}, ${esc(states(v))}</p></div><button class="btn" data-rm="${esc(v.id)}" aria-label="Remove ${esc(v.name)} from the list" ${busy(v) ? 'disabled' : ''}>Remove</button></li>`).join('')}</ul>` : '<p class="muted">Nothing here yet. Add a video above. The original is only read, never changed.</p>';
        for (const b of main.querySelectorAll('[data-rm]')) { b.onclick = tried(async () => { await api('/' + encodeURIComponent(b.dataset.rm), null, 'DELETE'); say('Removed from the list. The original and finished videos are still where they were.'); last = ''; }); if (b.dataset.rm === had) b.focus(); } }
    } catch (e) { $('#list').innerHTML = `<p class="say bad">${esc(e.message)}</p>`; last = ''; }
    await new Promise(r => setTimeout(r, 1000));
  }
}
window.addPaths = tried(async ps => {
  if (!ps?.length) return; if (location.hash.length > 2) { location.hash = '#/'; await new Promise(r => setTimeout(r, 50)); }
  const r = await api('', { paths: ps }), b = $('#bad'); if (b) { b.hidden = !r.problems.length; b.textContent = r.problems.join(' '); }
  if (r.new.length) { if ($('#p')) $('#p').value = ''; if (r.new.length === 1 && !r.problems.length) location.hash = '#/v/' + encodeURIComponent(r.new[0]); else say(`${many(r.new.length, 'video')} added.`); }
});
addEventListener('dragover', e => { e.preventDefault(); $('.drop')?.classList.add('over'); }); addEventListener('dragleave', e => { if (!e.relatedTarget) $('.drop')?.classList.remove('over'); });
addEventListener('drop', e => { e.preventDefault(); $('.drop')?.classList.remove('over'); if (!window.pywebview) say('A browser does not tell where a dropped file is. Paste its path instead.'); });

/* ---- one video */
const path = () => '/' + encodeURIComponent(V.id);
async function video(name, id) {
  main.innerHTML = '<p class="muted">Opening the video</p>'; V = null; let was = '';
  while (id === view) {
    try {
      if (!V || busy(V)) {
        const v = await api('/' + encodeURIComponent(name)); if (id !== view) return; const first = !V; V = v; document.title = `${v.name}, Verticalify`; $('#where').textContent = v.name;
        const kind = busy(v) || !v.count ? 'wait' : 'desk';
        if (kind === 'wait') wait(was !== 'wait'); else if (was !== 'desk' || first) desk();
        if (was === 'wait' && kind === 'desk' && v.made && !v.message) { say('The upright video is ready.'); }
        was = kind;
      }
    } catch (e) { if (id !== view) return; main.innerHTML = `<p class="say bad">${esc(e.message)}</p><a class="btn" href="#/">Back to your videos</a>`; return; }
    await new Promise(r => setTimeout(r, 500));
    if (V && busy(V)) was = 'wait';
  }
}
function wait(fresh) {
  if (fresh || !$('.wait')) { main.innerHTML = '<div class="wait"><h1></h1><p id="st"></p><progress max="1"></progress><div class="acts"><button class="btn" id="go"></button><a class="btn" href="#/">Back to your videos</a></div></div>'; }
  const b = busy(V), making = V.state === 'making' || V.count; $('h1', main).textContent = b ? (making ? 'Making the upright video' : 'Looking at the video') : 'This video is not ready';
  $('#st').textContent = V.state === 'waiting' ? 'Waiting for its turn.' : b ? `${V.step}, ${Math.round(V.progress * 100)}%` : V.message; const p = $('progress'); p.hidden = !b; p.value = V.progress; p.setAttribute('aria-label', V.step || 'Waiting');
  const g = $('#go'); g.textContent = b ? 'Stop' : 'Try again'; g.onclick = tried(async () => { V = await api(`${path()}/${b ? 'stop' : 'look'}`, {}); if (b) { V.state = 'waiting'; } wait(false); });
}
const at = (s, t) => { const k = s.keys; if (t <= k[0][0]) return k[0].slice(1); for (let i = 1; i < k.length; i++) if (t <= k[i][0]) { const a = k[i - 1], b = k[i], q = (t - a[0]) / (b[0] - a[0] || 1); return [1, 2, 3].map(j => a[j] + (b[j] - a[j]) * q); } return k.at(-1).slice(1); };
const film = () => $('video'), frame = () => Math.min(Math.floor(film().currentTime * V.fps + .01), V.shots.at(-1).b - 1), shotAt = f => { let a = 0, b = V.shots.length - 1; while (a < b) { const m = (a + b + 1) >> 1; V.shots[m].a <= f ? a = m : b = m - 1; } return a; };
function seek(f) { film().currentTime = (Math.max(0, Math.min(f, V.shots.at(-1).b - 1)) + .5) / V.fps; }
function open(n) { cur = Math.max(0, Math.min(n, V.shots.length - 1)); const s = V.shots[cur]; film().pause(); seek(s.a + Math.min(Math.floor((s.b - s.a) / 3), Math.round(V.fps * 2))); shot(); }

function desk() {
  main.innerHTML = `<h1 class="skip">${esc(V.name)}</h1><div id="msg"></div><div class="desk"><div><div class="pair"><div class="wide" style="aspect-ratio:${V.w}/${V.h}"><video src="${url(`/api/videos${path()}/play`)}" preload="auto" playsinline width="${V.w}" height="${V.h}" aria-label="The original"></video>
      <div class="win" tabindex="0" role="slider" aria-label="Upright window, left and right" aria-valuemin="0" aria-valuemax="100"></div></div><canvas width="540" height="960" role="img" aria-label="The upright picture"></canvas></div>
    <div class="film" tabindex="0" role="slider" aria-label="Shots of the video" aria-valuemin="1"></div>
    <div class="bar"><button class="btn" id="play">Play</button><output id="clock"></output><button class="btn" id="prev">Shot before</button><button class="btn" id="next">Next shot</button><button class="btn" id="undo">Undo</button></div>
    <section class="shot" aria-labelledby="sh"><div><h2 id="sh"></h2><p id="why" class="muted"></p><p id="hint" class="small muted"></p></div><div class="acts" id="tools"></div></section></div>
    <aside class="slip" id="slip"></aside></div>`;
  const v = film(), w = $('.win'), wide = $('.wide'); let later = 0;               // an arrow move that is not saved yet
  $('#play').onclick = () => v.paused ? v.play() : v.pause(); v.onplay = v.onpause = () => { $('#play').textContent = v.paused ? 'Play' : 'Pause'; tick(); };
  v.onseeked = v.onloadeddata = () => draw(); v.onerror = () => say('The picture cannot be shown. Is the original still there?');
  $('#prev').onclick = () => open(cur - 1); $('#next').onclick = () => open(cur + 1); $('#undo').onclick = tried(async () => { if (later) { clearTimeout(later); later = 0; drag = null; all(); draw(); say('Undone.'); return; } V = await api(path() + '/undo', {}); cur = Math.min(cur, V.shots.length - 1); all(); open(cur); say('Undone.'); });
  /* drag the window */
  w.onpointerdown = e => { if (V.shots[cur].whole) return; e.preventDefault(); w.focus(); v.pause(); w.setPointerCapture(e.pointerId); const [x, y, z] = now(), r = wide.getBoundingClientRect(); drag = { px: e.clientX, py: e.clientY, x, y, z, r, at: [x, y, z], moved: false }; };
  w.onpointermove = e => { if (!drag) return; drag.moved ||= Math.hypot(e.clientX - drag.px, e.clientY - drag.py) > 3; drag.at = clamp(drag.x + (e.clientX - drag.px) / drag.r.width, drag.y + (e.clientY - drag.py) / drag.r.height, drag.z); draw(); };
  w.onpointerup = w.onpointercancel = e => { if (!drag) return; const d = drag; if (d.moved && e.type === 'pointerup') fix('move', { x: d.at[0], y: d.at[1], zoom: d.z }).finally(() => { drag = null; draw(); }); else { drag = null; draw(); } };
  w.onkeydown = e => { const s = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]; if (!s || V.shots[cur].whole) return; e.preventDefault(); v.pause(); const [x, y, z] = drag ? drag.at : now(), q = e.shiftKey ? .05 : .01; drag = { at: clamp(x + s[0] * q, y + s[1] * q, z), z }; draw(); $('#undo').disabled = false; clearTimeout(later); later = setTimeout(() => { later = 0; const d = drag; if (d) fix('move', { x: d.at[0], y: d.at[1], zoom: d.z }).finally(() => { drag = null; draw(); }); }, 500); };
  const f = $('.film'), go = e => { const r = f.getBoundingClientRect(); seek(Math.round((e.clientX - r.left) / r.width * V.shots.at(-1).b)); }; f.onpointerdown = e => { f.setPointerCapture(e.pointerId); v.pause(); go(e); }; f.onpointermove = e => { if (f.hasPointerCapture(e.pointerId)) go(e); };
  f.onkeydown = e => { const d = { ArrowLeft: -1, ArrowRight: 1, PageUp: -10, PageDown: 10 }[e.key]; if (d) { e.preventDefault(); open(cur + d); } else if (e.key === 'Home') { e.preventDefault(); open(0); } else if (e.key === 'End') { e.preventDefault(); open(1e9); } };
  $('#msg').innerHTML = V.message ? `<p class="say${/^(Stopped|The program was closed)/.test(V.message) ? '' : ' bad'}" role="alert">${esc(V.message)}</p>` : '';
  all(); open(Math.max(0, V.shots.findIndex(s => !s.ok)));
}
const clamp = (x, y, z) => { const a = Math.min(V.cw, 1) / z / 2, b = .5 / z; return [Math.min(Math.max(x, a), 1 - a), Math.min(Math.max(y, b), 1 - b), z]; };
const now = () => { if (drag) return drag.at; const f = frame(), s = V.shots[shotAt(f)]; return at(s, (f - s.a) / V.fps); };

function all() {                                                   // film and slip, after every correction
  const n = V.shots.at(-1).b; $('.film').innerHTML = V.shots.map(s => { const [x, , z] = at(s, (s.b - s.a) / V.fps / 2), w = s.whole ? 1 : V.cw / z; return `<i class="${s.ok ? '' : 'un'}" style="flex-grow:${s.b - s.a};--x:${((s.whole ? .5 : x) - w / 2) * 100};--w:${w * 100}"></i>`; }).join('') + '<b></b>'; $('.film').setAttribute('aria-valuemax', V.shots.length);
  $('#undo').disabled = !V.undo; const un = V.shots.map((s, i) => [s, i]).filter(([s]) => !s.ok), slip = $('#slip'), scroll = $('ol', slip)?.scrollTop || 0, keep = ['project', 'original'].map(x => $(`#${x}`)?.checked ?? true), had = document.activeElement?.id;
  slip.innerHTML = `<h2>${un.length ? `${many(un.length, 'shot')} to check` : 'No shots left to check'}</h2>${un.length ? `<ol>${un.slice(0, 100).map(([s, i]) => `<li><button data-n="${i}"><img src="${url(`/api/videos${path()}/picture/${Math.floor((s.a + s.b) / 2)}`)}" alt="" width="80" height="45" loading="lazy"><span><b>${time(s.a / V.fps)}</b>${esc(s.why)}</span></button></li>`).join('')}</ol>` : `<p class="muted">${many(V.shots.length, 'shot')} in ${time(n / V.fps)}. You can still move any of them.</p>`}
    <fieldset><label><input type="checkbox" id="project" ${keep[0] ? 'checked' : ''}><b>Premiere project</b><span class="small">Your wide original, cut into these shots. Every crop can be moved.</span></label><label><input type="checkbox" id="original" ${keep[1] ? 'checked' : ''} ${keep[0] ? '' : 'disabled'}><b>Put the original into the package</b><span class="small">Takes no extra space on the same disk.</span></label></fieldset>
    <button class="btn${un.length ? '' : ' main'}" id="make">Make the upright video</button>${V.made ? `<div><p class="small">Made: ${esc(V.made.folder)}${V.made.lost ? `. ${many(V.made.lost, 'picture')} could not be read, the one before stands still there.` : ''}</p><button class="btn" id="folder">Open the folder</button></div>` : ''}`;
  if ($('ol', slip)) $('ol', slip).scrollTop = scroll; for (const b of slip.querySelectorAll('[data-n]')) b.onclick = () => open(+b.dataset.n); $('#project').onchange = e => $('#original').disabled = !e.target.checked;
  $('#make').onclick = tried(async () => { film().pause(); const p = $('#project').checked; V = { ...V, ...await api(path() + '/make', { project: p, original: p && $('#original').checked }) }; wait(true); });
  if ($('#folder')) $('#folder').onclick = tried(() => api(path() + '/open', {})); if (had && slip.querySelector('#' + CSS.escape(had))) $('#' + CSS.escape(had)).focus();
}
function shot() {
  const s = V.shots[cur], [, , z] = at(s, 0), keep = $('#same')?.checked, had = document.activeElement?.dataset?.do; $('#sh').textContent = `Shot ${cur + 1} of ${V.shots.length}`; $('#why').textContent = `${time(s.a / V.fps)} to ${time(s.b / V.fps)}, ${s.whole ? 'the whole picture is shown' : s.mine ? 'placed by you' : s.why}${!s.whole && s.keys.length > 1 ? ', the window moves along' : ''}`;
  $('#hint').textContent = s.whole ? '' : 'Drag the bright window to move it, or use the arrow keys on it.';
  $('#tools').innerHTML = `${s.ok ? '' : '<button class="btn main" data-do="ok">This one is good</button>'}${s.people.length > 1 ? s.people.map((x, i) => `<button class="btn" data-do="person" data-x="${x}">${s.people.length === 2 ? ['Left person', 'Right person'][i] : `Person ${i + 1} from the left`}</button>`).join('') : ''}<button class="btn" data-do="whole" aria-pressed="${s.whole}">Show the whole picture</button><button class="btn" data-do="split">Split the shot here</button><button class="btn" data-do="back" ${s.mine || s.whole ? '' : 'disabled'}>Back to the automatic crop</button>
    <label for="zoom">Closer <input type="range" id="zoom" min="1" max="2" step="0.05" value="${z}" ${s.whole ? 'disabled' : ''}></label><label><input type="checkbox" id="same" ${keep ? 'checked' : ''}> Also for shots from the same angle</label>`;
  for (const b of main.querySelectorAll('[data-do]')) { b.onclick = () => { const d = b.dataset.do; b.disabled = true; fix(d, d === 'person' ? { x: +b.dataset.x } : d === 'whole' ? { on: !s.whole } : d === 'split' ? { frame: frame() } : {}); }; if (b.dataset.do === had && !b.disabled) b.focus(); }
  $('#zoom').oninput = e => { const [x, y] = now(); drag = { at: clamp(x, y, +e.target.value), z: +e.target.value }; draw(); }; $('#zoom').onchange = e => { const [x, y] = now(); fix('move', { x, y, zoom: +e.target.value }).finally(() => { drag = null; draw(); }); };
  for (const [i, e] of [...main.querySelectorAll('.film i')].entries()) e.classList.toggle('on', i === cur); $('.film').setAttribute('aria-valuenow', cur + 1); $('.film').setAttribute('aria-valuetext', `Shot ${cur + 1}, ${s.ok ? 'checked' : 'to check'}`); for (const b of main.querySelectorAll('#slip [data-n]')) b.setAttribute('aria-current', +b.dataset.n === cur);
}
async function fix(what, body) {
  const n = cur, f = frame();
  try { V = await api(`${path()}/shots/${n}/${what}`, { ...body, same: $('#same')?.checked && ['move', 'person', 'whole'].includes(what) }); all(); if (what === 'ok') { const u = V.shots.findIndex((s, i) => i > n && !s.ok), k = u < 0 ? V.shots.findIndex(s => !s.ok) : u; if (k >= 0) return open(k); say('No shots left to check.'); } cur = shotAt(f); shot(); draw(); }
  catch (e) { say(e.message); shot(); }
}
function draw() {
  const v = film(); if (!v || !V?.shots?.length) return; const f = frame(), n = shotAt(f); if (n !== cur && !drag) { cur = n; shot(); } const s = V.shots[n], [x, y, z] = now(), w = V.cw / z, h = 1 / z, b = $('.win'), c = $('canvas'), g = c.getContext('2d'), W = v.videoWidth, H = v.videoHeight;
  b.classList.toggle('off', s.whole); b.style.cssText = s.whole ? 'width:100%;height:100%' : `left:${(x - w / 2) * 100}%;top:${(y - h / 2) * 100}%;width:${w * 100}%;height:${h * 100}%`; b.setAttribute('aria-valuenow', Math.round(x * 100)); b.setAttribute('aria-valuetext', `${Math.round(x * 100)} percent from the left`);
  if (W) { if (s.whole) { g.filter = 'blur(24px) brightness(.5)'; g.drawImage(v, (.5 - V.cw / 2) * W, 0, V.cw * W, H, -40, -40, 620, 1040); g.filter = 'none'; const q = 540 * V.h / V.w; g.drawImage(v, 0, (960 - q) / 2, 540, q); } else g.drawImage(v, (x - w / 2) * W, (y - h / 2) * H, w * W, h * H, 0, 0, 540, 960); }
  $('.film b').style.left = `${f / V.shots.at(-1).b * 100}%`; $('#clock').textContent = `${time(f / V.fps)} of ${time(V.seconds)}`;
}
function tick() { const v = film(); if (!v || v.paused || v.ended) return draw(); draw(); requestAnimationFrame(tick); }

function route() { view++; const m = location.hash.match(/^#\/v\/(.+)$/); m ? video(decodeURIComponent(m[1]), view) : start(view); if (view > 1) main.focus(); }
addEventListener('hashchange', route); route();
