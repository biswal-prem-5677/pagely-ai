/*! Pagely AI website widget – dependency-free, Shadow-DOM isolated.
 *  <script src="https://YOUR-HOST/widget.js" data-key="pgl_…" async></script>
 *  Optional attributes: data-api, data-title, data-color, data-position="right|left", data-greeting, data-open="true"
 *  Security: all text from the server is inserted with textContent / createTextNode; there is no innerHTML anywhere. */
(function () {
  'use strict';
  var script = document.currentScript;
  if (!script || window.__pglWidgetLoaded) return;
  window.__pglWidgetLoaded = true;

  var key = script.getAttribute('data-key') || '';
  var api = (script.getAttribute('data-api') || new URL(script.src, location.href).origin).replace(/\/+$/, '');
  var cfg = {
    title: script.getAttribute('data-title') || '',
    color: script.getAttribute('data-color') || '',
    position: script.getAttribute('data-position') === 'left' ? 'left' : 'right',
    greeting: script.getAttribute('data-greeting') || ''
  };
  var history = [];
  var busy = false;
  var sid = '';
  try { sid = sessionStorage.getItem('pgl_sid') || ''; if (!sid) { sid = Math.random().toString(36).slice(2, 12); sessionStorage.setItem('pgl_sid', sid); } } catch (e) { sid = Math.random().toString(36).slice(2, 12); }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function svgIcon(path) {
    var ns = 'http://www.w3.org/2000/svg';
    var s = document.createElementNS(ns, 'svg');
    s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('width', '26'); s.setAttribute('height', '26'); s.setAttribute('aria-hidden', 'true');
    var p = document.createElementNS(ns, 'path');
    p.setAttribute('d', path); p.setAttribute('fill', 'currentColor');
    s.appendChild(p);
    return s;
  }
  function textColorFor(hex) {
    var m = /^#?([0-9a-f]{6})$/i.exec(hex || '');
    if (!m) return '#ffffff';
    var n = parseInt(m[1], 16), r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
    return (0.299 * r + 0.587 * g + 0.114 * b) > 170 ? '#111827' : '#ffffff';
  }
  function req(method, path, body) {
    return fetch(api + path, {
      method: method,
      headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key },
      body: body ? JSON.stringify(body) : undefined
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) { var e = new Error((j.error && j.error.message) || ('HTTP ' + r.status)); e.status = r.status; throw e; }
        return j;
      });
    });
  }

  /* ---------- host + styles ---------- */
  var host = el('div');
  host.style.cssText = 'position:fixed;bottom:20px;' + cfg.position + ':20px;z-index:2147483000;';
  var root = host.attachShadow({ mode: 'open' });
  var style = el('style');
  style.textContent = [
    ':host{all:initial}*{box-sizing:border-box;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif}',
    '.launcher{width:58px;height:58px;border-radius:50%;border:0;cursor:pointer;background:var(--c);color:var(--t);box-shadow:0 6px 24px rgba(0,0,0,.25);display:flex;align-items:center;justify-content:center}',
    '.launcher:focus-visible,button:focus-visible,input:focus-visible{outline:3px solid #f59e0b;outline-offset:2px}',
    '.panel{position:absolute;bottom:70px;' + cfg.position + ':0;width:380px;max-width:calc(100vw - 24px);height:560px;max-height:calc(100vh - 110px);background:#fff;color:#111827;border-radius:16px;box-shadow:0 12px 48px rgba(0,0,0,.3);display:none;flex-direction:column;overflow:hidden}',
    '.panel.open{display:flex}',
    '.head{background:var(--c);color:var(--t);padding:14px 16px;display:flex;align-items:center;gap:10px}',
    '.head h2{font-size:16px;margin:0;flex:1}.head small{display:block;font-weight:400;opacity:.9;font-size:12px}',
    '.x{background:transparent;border:0;color:inherit;font-size:22px;cursor:pointer;line-height:1}',
    '.log{flex:1;overflow:auto;padding:14px;background:#f9fafb;display:flex;flex-direction:column;gap:12px}',
    '.msg{max-width:92%;font-size:14px;line-height:1.5;border-radius:14px;padding:10px 12px;word-wrap:break-word}',
    '.user{align-self:flex-end;background:var(--c);color:var(--t)}',
    '.bot{align-self:flex-start;background:#fff;border:1px solid #e5e7eb}',
    '.msg p{margin:0 0 6px}.msg ul{margin:4px 0 6px;padding-left:18px}.ref{color:var(--c);font-weight:700}',
    '.banner{font-size:12px;font-weight:600;border-radius:8px;padding:6px 8px;margin-bottom:8px}',
    '.b-conflict{background:#fef3c7;color:#92400e}.b-refused{background:#f3f4f6;color:#374151}.b-ok{background:#dcfce7;color:#166534}.b-warn{background:#fef9c3;color:#854d0e}',
    '.src{border:1px solid #e5e7eb;border-radius:8px;margin-top:6px;font-size:12px;background:#fafafa}',
    '.src summary{cursor:pointer;padding:6px 8px;font-weight:600}.src blockquote{margin:0;padding:6px 10px 8px;border-top:1px solid #e5e7eb;color:#374151}',
    '.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}',
    '.chip,.act{border:1px solid var(--c);color:var(--c);background:#fff;border-radius:999px;padding:5px 10px;font-size:12px;cursor:pointer}',
    '.row{display:flex;gap:8px;align-items:center;margin-top:8px;flex-wrap:wrap;font-size:12px;color:#6b7280}',
    '.row a{color:#6b7280}.trust{font-weight:600}.trust.verified{color:#166534}.trust.partial,.trust.unverified{color:#92400e}',
    'form.compose{display:flex;gap:8px;padding:10px;border-top:1px solid #e5e7eb;background:#fff}',
    'form.compose input{flex:1;border:1px solid #d1d5db;border-radius:10px;padding:10px;font-size:14px}',
    'form.compose button{background:var(--c);color:var(--t);border:0;border-radius:10px;padding:0 14px;font-weight:600;cursor:pointer}',
    'form.compose button:disabled{opacity:.5;cursor:default}',
    '.esc{display:flex;flex-direction:column;gap:6px;margin-top:8px}.esc input,.esc textarea{border:1px solid #d1d5db;border-radius:8px;padding:6px;font-size:13px}',
    '.foot{font-size:11px;color:#6b7280;text-align:center;padding:0 10px 8px;background:#fff}',
    '@media (max-width:480px){.panel{position:fixed;inset:0;width:100%;max-width:none;height:100%;max-height:none;border-radius:0}}'
  ].join('\n');
  root.appendChild(style);

  var launcher = el('button', 'launcher');
  launcher.type = 'button';
  launcher.setAttribute('aria-label', 'Open chat');
  launcher.appendChild(svgIcon('M12 3C6.5 3 2 6.9 2 11.7c0 2.4 1.1 4.5 3 6.1V22l4.3-2.4c.9.2 1.7.3 2.7.3 5.5 0 10-3.9 10-8.7S17.5 3 12 3z'));
  var panel = el('div', 'panel');
  panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-label', 'Chat');
  var head = el('div', 'head');
  var titleBox = el('h2'); var titleText = el('span', null, cfg.title || 'Ask us'); var sub = el('small', null, 'Answers come only from our documents');
  titleBox.appendChild(titleText); titleBox.appendChild(sub);
  var close = el('button', 'x', '×'); close.type = 'button'; close.setAttribute('aria-label', 'Close chat');
  head.appendChild(titleBox); head.appendChild(close);
  var log = el('div', 'log'); log.setAttribute('role', 'log'); log.setAttribute('aria-live', 'polite');
  var form = el('form', 'compose');
  var input = el('input'); input.type = 'text'; input.maxLength = 1000; input.placeholder = 'Type your question…'; input.setAttribute('aria-label', 'Your question');
  var send = el('button', null, 'Send'); send.type = 'submit';
  form.appendChild(input); form.appendChild(send);
  var foot = el('div', 'foot', 'Please don’t share personal details. Answers show their sources.');
  panel.appendChild(head); panel.appendChild(log); panel.appendChild(form); panel.appendChild(foot);
  root.appendChild(panel); root.appendChild(launcher);

  function applyColor(c) {
    var color = /^#[0-9a-f]{6}$/i.test(c) ? c : '#4f46e5';
    host.style.setProperty('--c', color); host.style.setProperty('--t', textColorFor(color));
    root.host.style.setProperty('--c', color); root.host.style.setProperty('--t', textColorFor(color));
  }
  applyColor(cfg.color);

  /* ---------- safe rich text ---------- */
  function inline(parent, text) {
    var re = /(\*\*[^*]+\*\*|\[S\d+\])/g, last = 0, m;
    while ((m = re.exec(text))) {
      if (m.index > last) parent.appendChild(document.createTextNode(text.slice(last, m.index)));
      var tok = m[0];
      if (tok.charAt(0) === '*') parent.appendChild(el('strong', null, tok.slice(2, -2)));
      else parent.appendChild(el('sup', 'ref', tok.slice(1, -1)));
      last = re.lastIndex;
    }
    if (last < text.length) parent.appendChild(document.createTextNode(text.slice(last)));
  }
  function rich(parent, text) {
    var ul = null;
    String(text || '').split(/\r?\n/).forEach(function (line) {
      var m = line.match(/^\s*[-*\u2022]\s+(.*)$/);
      if (m) { if (!ul) { ul = el('ul'); parent.appendChild(ul); } var li = el('li'); inline(li, m[1]); ul.appendChild(li); }
      else { ul = null; if (!line.trim()) return; var p = el('p'); inline(p, line); parent.appendChild(p); }
    });
  }

  /* ---------- messages ---------- */
  function scroll() { log.scrollTop = log.scrollHeight; }
  function addUser(text) { log.appendChild(el('div', 'msg user', text)); scroll(); }
  function addNote(text) { var d = el('div', 'msg bot', text); log.appendChild(d); scroll(); return d; }

  var TRUST = { verified: '✓ Verified against the documents', partial: '⚠ Verified with notes', unverified: '⚠ Could not fully verify' };

  function addAnswer(a, question) {
    var box = el('div', 'msg bot');
    if (a.status === 'conflict') box.appendChild(el('div', 'banner b-conflict', '⚠ The documents disagree' + (a.conflict && a.conflict.explanation ? ' – ' + a.conflict.explanation : '')));
    else if (a.status === 'refused') box.appendChild(el('div', 'banner b-refused', 'Not found in our documents'));
    else if (a.status === 'guarded') box.appendChild(el('div', 'banner b-warn', 'Outside what I can help with'));
    else if (a.status === 'partial') box.appendChild(el('div', 'banner b-warn', 'Partial answer'));
    if (a.as_of_note) box.appendChild(el('div', 'banner b-ok', '⏱ ' + a.as_of_note));
    rich(box, a.text);

    (a.citations || []).forEach(function (c) {
      var d = el('details', 'src');
      var s = el('summary', null, '📄 ' + c.filename + ' · page ' + c.page + (c.doc_status === 'superseded' ? ' · older version' : ''));
      d.appendChild(s);
      d.appendChild(el('blockquote', null, '“' + c.quote + '”'));
      box.appendChild(d);
    });

    if (a.clarify_options && a.clarify_options.length) {
      var chips = el('div', 'chips');
      a.clarify_options.forEach(function (o) {
        var b = el('button', 'chip', o); b.type = 'button';
        b.addEventListener('click', function () { ask(question + ' (' + o + ')'); });
        chips.appendChild(b);
      });
      box.appendChild(chips);
    }

    var row = el('div', 'row');
    var lvl = a.trust && a.trust.level;
    if (TRUST[lvl]) { var t = el('span', 'trust ' + lvl, TRUST[lvl]); t.title = (a.trust.checks || []).map(function (c) { return c.status.toUpperCase() + ': ' + c.label; }).join('\n'); row.appendChild(t); }
    if (a.receipt_id) { var r = el('a', null, 'Receipt'); r.href = api + '/r/' + encodeURIComponent(a.receipt_id); r.target = '_blank'; r.rel = 'noopener'; row.appendChild(r); }
    if (a.query_id) {
      ['👍', '👎'].forEach(function (e, i) {
        var f = el('button', 'act', e); f.type = 'button'; f.setAttribute('aria-label', i ? 'Not helpful' : 'Helpful');
        f.addEventListener('click', function () { req('POST', '/v1/feedback', { query_id: a.query_id, value: i ? -1 : 1 }).then(function () { f.disabled = true; f.textContent = '✓'; }).catch(function () {}); });
        row.appendChild(f);
      });
    }
    if (a.status === 'refused' || a.status === 'conflict' || a.status === 'guarded' || a.needs_human) {
      var h = el('button', 'act', '🧑‍💼 Talk to a human'); h.type = 'button';
      h.addEventListener('click', function () { h.remove(); escalationForm(box, a, question); });
      row.appendChild(h);
    }
    box.appendChild(row);
    log.appendChild(box); scroll();
  }

  function escalationForm(box, a, question) {
    var f = el('div', 'esc');
    var name = el('input'); name.placeholder = 'Your name'; name.maxLength = 80;
    var contact = el('input'); contact.placeholder = 'Email or phone'; contact.maxLength = 120;
    var note = el('textarea'); note.placeholder = 'Anything we should know?'; note.rows = 2; note.maxLength = 1000;
    var go = el('button', 'act', 'Create support ticket'); go.type = 'button';
    go.addEventListener('click', function () {
      go.disabled = true;
      req('POST', '/v1/escalate', { question: question, answer: a.text, status: a.status, query_id: a.query_id, receipt_id: a.receipt_id, name: name.value, contact: contact.value, note: note.value })
        .then(function (r) { f.replaceChildren(el('div', 'banner b-ok', 'Ticket ' + r.ticket_id + ' created. Our team will follow up.')); })
        .catch(function (e) { go.disabled = false; f.appendChild(el('div', 'banner b-warn', e.message)); });
    });
    [name, contact, note, go].forEach(function (n) { f.appendChild(n); });
    box.appendChild(f); scroll(); name.focus();
  }

  function ask(q) {
    q = (q || '').trim();
    if (!q || busy) return;
    busy = true; send.disabled = true; input.value = '';
    addUser(q);
    var wait = addNote('Checking the documents…');
    req('POST', '/v1/ask', { question: q, history: history.slice(-8), session_id: sid })
      .then(function (r) {
        wait.remove();
        addAnswer(r.answer, q);
        history.push({ role: 'user', content: q }, { role: 'assistant', content: r.answer.text });
      })
      .catch(function (e) {
        wait.remove();
        addNote(e.status === 429 ? 'You are sending messages too quickly. Please wait a moment.' : 'Sorry, something went wrong. Please try again.');
      })
      .then(function () { busy = false; send.disabled = false; input.focus(); });
  }

  /* ---------- wiring ---------- */
  function open() { panel.classList.add('open'); launcher.setAttribute('aria-label', 'Close chat'); input.focus(); }
  function shut() { panel.classList.remove('open'); launcher.setAttribute('aria-label', 'Open chat'); launcher.focus(); }
  launcher.addEventListener('click', function () { panel.classList.contains('open') ? shut() : open(); });
  close.addEventListener('click', shut);
  panel.addEventListener('keydown', function (e) { if (e.key === 'Escape') shut(); });
  form.addEventListener('submit', function (e) { e.preventDefault(); ask(input.value); });

  function boot(c) {
    cfg.title = cfg.title || c.assistant_name || 'Ask us';
    titleText.textContent = cfg.title;
    applyColor(cfg.color || c.brand_color);
    addNote(cfg.greeting || c.welcome_message || 'Hi! How can I help?');
    req('GET', '/v1/suggestions').then(function (s) {
      if (!s.suggestions || !s.suggestions.length) return;
      var chips = el('div', 'chips');
      s.suggestions.forEach(function (q) { var b = el('button', 'chip', q); b.type = 'button'; b.addEventListener('click', function () { ask(q); }); chips.appendChild(b); });
      log.appendChild(chips);
    }).catch(function () {});
    if (script.getAttribute('data-open') === 'true') open();
  }
  document.body.appendChild(host);
  req('GET', '/v1/config').then(boot).catch(function () { addNote('This chat is not available right now.'); });
})();
