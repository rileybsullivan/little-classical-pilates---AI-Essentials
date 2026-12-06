/* Auto-player for the tour demo. The demo server adds this script to every page it serves (demo only).
 *
 * It does nothing in a normal tab. A tab becomes a "demo tab" when /__demo/play/<n> sets
 * sessionStorage "demo:section". The prompter window then starts a run by writing localStorage "demo:run"
 * ({section, at, token}); this script waits until time `at`, then follows the section's beats.
 * Every beat starts at at + t seconds, so the cursor and the prompter stay in step without talking to each other.
 * The script survives page loads: before each step it saves the next step's position in sessionStorage.
 */
(function () {
  if (window.__demoLoaded) return;
  window.__demoLoaded = true;
  var SECTION = parseInt(sessionStorage.getItem('demo:section') || '0', 10);
  if (!SECTION) return;

  var DATA = null, running = false;
  var sleep = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };
  var norm = function (s) { return (s || '').replace(/\s+/g, ' ').trim().toLowerCase(); };
  var NEVER = new Promise(function () {});   // a page that is navigating away just stops here

  /* ---------- the fake cursor (the real one never moves, because the clicks are scripted) ---------- */
  var style = document.createElement('style');
  style.textContent =
    'html, html * { cursor: none !important; }' +
    '#demo-cursor { position: fixed; left: 0; top: 0; width: 28px; height: 28px; z-index: 2147483647; pointer-events: none;' +
    '  filter: drop-shadow(1px 2px 2px rgba(0,0,0,.35)); will-change: transform; }' +
    '.demo-ripple { position: fixed; z-index: 2147483646; pointer-events: none; width: 14px; height: 14px; margin: -7px 0 0 -7px;' +
    '  border-radius: 50%; border: 3px solid #d9480f; animation: demo-ripple .45s ease-out forwards; }' +
    '@keyframes demo-ripple { from { transform: scale(.4); opacity: 1; } to { transform: scale(3.2); opacity: 0; } }' +
    '#demo-hl { position: absolute; z-index: 2147483645; pointer-events: none; border: 4px solid #e8590c; border-radius: 10px;' +
    '  box-shadow: 0 0 0 6px rgba(232,89,12,.22); animation: demo-pulse 1s ease-in-out infinite alternate; }' +
    '@keyframes demo-pulse { from { box-shadow: 0 0 0 3px rgba(232,89,12,.30); } to { box-shadow: 0 0 0 10px rgba(232,89,12,.10); } }';
  document.head.appendChild(style);

  var cursor = document.createElement('div');
  cursor.id = 'demo-cursor';
  cursor.innerHTML = '<svg viewBox="0 0 28 28" width="28" height="28"><path d="M4 2 L4 22 L9.5 17 L13.5 26 L17 24.5 L13 15.8 L21 15.5 Z" ' +
    'fill="#111" stroke="#fff" stroke-width="2" stroke-linejoin="round"/></svg>';
  document.body.appendChild(cursor);
  var pos = JSON.parse(sessionStorage.getItem('demo:cursor') || 'null') || { x: innerWidth * 0.62, y: innerHeight * 0.78 };
  var place = function () { cursor.style.transform = 'translate(' + pos.x + 'px,' + pos.y + 'px)'; };
  place();

  function glide(x, y) {
    var from = { x: pos.x, y: pos.y }, dist = Math.hypot(x - from.x, y - from.y);
    var ms = Math.max(450, Math.min(950, dist * 1.1)), t0 = performance.now();
    return new Promise(function (done) {
      (function frame(now) {
        var k = Math.min(1, (now - t0) / ms), e = k < .5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
        pos = { x: from.x + (x - from.x) * e, y: from.y + (y - from.y) * e };
        place();
        if (k < 1) setTimeout(function () { frame(performance.now()); }, 16);   // timers, not animation frames, so the glide never stalls
        else { sessionStorage.setItem('demo:cursor', JSON.stringify(pos)); done(); }
      })(t0);
    });
  }
  window.addEventListener('pagehide', function () { sessionStorage.setItem('demo:cursor', JSON.stringify(pos)); });

  /* ---------- finding elements: "css", "css::text", and "outer >> inner" ---------- */
  function visible(e) {
    if (!e.getClientRects().length) return false;
    var cs = getComputedStyle(e);
    return cs.visibility !== 'hidden' && cs.display !== 'none';
  }
  function look(part, root) {
    var bits = part.split('::'), css = bits[0].trim(), text = bits.length > 1 ? norm(bits.slice(1).join('::')) : null;
    var els = Array.prototype.slice.call(root.querySelectorAll(css));
    if (text !== null) els = els.filter(function (e) { return norm(e.textContent).indexOf(text) !== -1; });
    return els.filter(visible)[0] || null;
  }
  function lookup(target) {
    var root = document, el = null, parts = target.split('>>');
    for (var i = 0; i < parts.length; i++) {
      el = look(parts[i], root);
      if (!el) return null;
      root = el;
    }
    return el;
  }
  async function find(target) {
    for (var i = 0; i < 80; i++) {
      var el = lookup(target);
      if (el) return el;
      await sleep(100);
    }
    console.error('[demo] could not find', target);
    note('missing target: ' + target);
    throw new Error('missing target ' + target);
  }

  /* ---------- actions ---------- */
  async function reveal(el) {
    if (el.closest('dialog')) return;
    var r = el.getBoundingClientRect();
    if (r.top >= 70 && r.top <= innerHeight - 140) return;   // its top is already on screen
    var tall = r.height > innerHeight * 0.6;
    var top = tall ? scrollY + r.top - 130 : scrollY + r.top + r.height / 2 - innerHeight / 2;
    scrollTo({ top: Math.max(0, top), behavior: 'smooth' });
    await sleep(800);
  }
  async function pointAt(el, wide) {
    await reveal(el);
    var r = el.getBoundingClientRect();
    var x = r.left + (wide ? Math.min(r.width * 0.5, 260) : r.width / 2);
    var y = r.top + (wide ? Math.min(r.height / 2, 46) : r.height / 2);
    await glide(x, y);
  }
  function ripple() {
    var d = document.createElement('div');
    d.className = 'demo-ripple';
    d.style.left = pos.x + 'px';
    d.style.top = pos.y + 'px';
    document.body.appendChild(d);
    setTimeout(function () { d.remove(); }, 500);
  }
  function setValue(el, v) {
    el.value = v;
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }
  async function outline(el, ms) {
    var began = Date.now();   // `ms` is the whole time the outline stays, glide included
    await reveal(el);
    var r = el.getBoundingClientRect(), box = document.createElement('div');
    box.id = 'demo-hl';
    box.style.left = (r.left + scrollX - 6) + 'px';
    box.style.top = (r.top + scrollY - 6) + 'px';
    box.style.width = (r.width + 12) + 'px';
    box.style.height = (r.height + 12) + 'px';
    document.body.appendChild(box);
    var t1 = Date.now() - began;
    await pointAt(el, true);
    var t2 = Date.now() - began;
    if (t2 > ms) note('outline setup took ' + t2 + ' ms (reveal ' + t1 + ', point ' + (t2 - t1) + ') for ' + ms);
    await sleep(Math.max(0, ms - (Date.now() - began)));
    box.remove();
  }
  var willNavigate = function (el) {
    return el.matches('button[type=submit], button:not([type]), input[type=submit], a[href]') ||
           !!el.closest('a[href]');
  };

  async function runStep(st) {
    var k = st[0], el;
    if (k === 'wait') return sleep(st[1]);
    if (k === 'park') { await glide(innerWidth * st[1], innerHeight * st[2]); return; }
    if (k === 'goto') { await sleep(250); location.href = st[1]; return NEVER; }
    if (k === 'addfield') {
      el = await find(st[1]);
      var inp = document.createElement('input');
      inp.type = 'hidden'; inp.name = st[2]; inp.value = st[3];
      el.appendChild(inp);
      return;
    }
    if (k === 'hlbg') {   // outline stays in the background until section time st[2] (seconds), while later steps carry on
      var target = await find(st[1]), rb = target.getBoundingClientRect(), bg = document.createElement('div');
      bg.className = 'demo-hl-extra';
      bg.style.cssText = 'position:absolute;z-index:2147483645;pointer-events:none;border:4px solid #e8590c;border-radius:10px;' +
        'box-shadow:0 0 0 6px rgba(232,89,12,.22);left:' + (rb.left + scrollX - 6) + 'px;top:' + (rb.top + scrollY - 6) + 'px;' +
        'width:' + (rb.width + 12) + 'px;height:' + (rb.height + 12) + 'px';
      document.body.appendChild(bg);
      var run = readRun();
      setTimeout(function () { bg.remove(); }, Math.max(0, (run ? run.at : Date.now()) + st[2] * 1000 - Date.now()));
      return;
    }
    if (k === 'hlmany') {   // outline several elements at once: ["hlmany", [targets], ms]
      var began = Date.now(), boxes = [], first = null;
      for (var j = 0; j < st[1].length; j++) {
        var one = await find(st[1][j]);
        if (!first) { first = one; await reveal(one); }
        var rr = one.getBoundingClientRect(), bx = document.createElement('div');
        bx.id = j ? '' : 'demo-hl';
        bx.className = 'demo-hl-extra';
        bx.style.cssText = 'position:absolute;z-index:2147483645;pointer-events:none;border:4px solid #e8590c;border-radius:10px;' +
          'box-shadow:0 0 0 6px rgba(232,89,12,.22);left:' + (rr.left + scrollX - 6) + 'px;top:' + (rr.top + scrollY - 6) + 'px;' +
          'width:' + (rr.width + 12) + 'px;height:' + (rr.height + 12) + 'px';
        document.body.appendChild(bx); boxes.push(bx);
      }
      await pointAt(first, true);
      await sleep(Math.max(0, st[2] - (Date.now() - began)));
      boxes.forEach(function (b) { b.remove(); });
      return;
    }
    el = await find(st[1]);
    if (k === 'hl') return outline(el, st[2]);
    if (k === 'scroll') { await reveal(el); return; }
    if (k === 'move') return pointAt(el, false);
    if (k === 'click' || k === 'check') {
      await pointAt(el, false);
      ripple();
      await sleep(250);
      var nav = willNavigate(el);
      el.click();
      if (nav) { await sleep(3000); }   // the page leaves before this ends; if it does not, carry on
      return;
    }
    if (k === 'type') {
      await pointAt(el, false); ripple(); el.focus();
      await sleep(200);
      for (var i = 0; i < st[2].length; i++) { setValue(el, el.value + st[2][i]); await sleep(45); }
      return;
    }
    if (k === 'set') { await pointAt(el, false); ripple(); setValue(el, st[2]); return; }
    if (k === 'select') {
      await pointAt(el, false); ripple();
      var want = norm(st[2]);
      var opt = Array.prototype.filter.call(el.options, function (o) { return norm(o.textContent).indexOf(want) !== -1; })[0];
      if (opt) setValue(el, opt.value);
      return;
    }
    if (k === 'file') {
      await pointAt(el, false); ripple();
      var blob = await (await fetch(st[2])).blob();
      var dt = new DataTransfer();
      dt.items.add(new File([blob], st[3], { type: blob.type || 'text/csv' }));
      el.files = dt.files;
      el.dispatchEvent(new Event('change', { bubbles: true }));
      return;
    }
    console.error('[demo] unknown step', st);
  }

  /* ---------- the run ---------- */
  function readRun() { try { return JSON.parse(localStorage.getItem('demo:run') || 'null'); } catch (e) { return null; } }
  function progress(run) {
    var p = JSON.parse(sessionStorage.getItem('demo:progress') || 'null');
    return p && p.token === run.token ? p : { token: run.token, beat: 0, step: 0 };
  }
  function save(run, beat, step) { sessionStorage.setItem('demo:progress', JSON.stringify({ token: run.token, beat: beat, step: step })); }
  function note(text) {
    var log = JSON.parse(localStorage.getItem('demo:log') || '[]');
    log.push({ at: Date.now(), section: SECTION, text: text });
    localStorage.setItem('demo:log', JSON.stringify(log.slice(-200)));
    if (navigator.sendBeacon) navigator.sendBeacon('/__demo/log', text);
  }

  async function play(run) {
    if (running) return;
    running = true;
    var sec = DATA.filter(function (s) { return s.n === SECTION; })[0];
    var p = progress(run), beat = p.beat, step = p.step;
    for (; beat < sec.beats.length; beat++) {
      var b = sec.beats[beat], due = run.at + b.t * 1000;
      await sleep(Math.max(0, due - Date.now()));
      var late = Date.now() - due;
      if (step === 0 && late > 400) note('beat ' + beat + ' started ' + (late / 1000).toFixed(1) + ' s late');
      for (; step < b.steps.length; step++) {
        save(run, beat, step + 1);
        var began = Date.now();
        await runStep(b.steps[step]);
        var took = Date.now() - began;
        if (took > 4200) note('beat ' + beat + ' step ' + step + ' (' + b.steps[step][0] + ') took ' + (took / 1000).toFixed(1) + ' s');
      }
      step = 0;
      save(run, beat + 1, 0);
    }
    var secs = ((Date.now() - run.at) / 1000).toFixed(1);
    note('section ' + SECTION + ' finished at ' + secs + ' s (budget ' + sec.budget + ' s)');
    localStorage.setItem('demo:done', JSON.stringify({ token: run.token, secs: parseFloat(secs) }));
  }

  function maybeStart() {
    var run = readRun();
    if (run && run.section === SECTION && run.at && DATA) play(run).catch(function (e) { console.error(e); note('error: ' + e.message); });
  }

  window.addEventListener('storage', function (e) {
    if (e.key === 'demo:run') maybeStart();
    if (e.key === 'demo:reset' && e.newValue) {   // the prompter wants a fresh take
      sessionStorage.removeItem('demo:progress');
      sessionStorage.removeItem('demo:cursor');
      location.href = sessionStorage.getItem('demo:start') || '/';
    }
  });

  fetch('/__demo/data.json').then(function (r) { return r.json(); }).then(function (d) { DATA = d; maybeStart(); });
})();
