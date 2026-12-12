// Executes pagely/static/widget.js against a minimal fake DOM + fake API and checks behaviour and XSS-safety.
const fs = require('fs'), vm = require('vm');
const code = fs.readFileSync(__dirname + '/../pagely/static/widget.js', 'utf8');

class N {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.listeners = {}; this.parent = null; this.className = ''; this.value = ''; this.disabled = false;
    this.style = { cssText: '', setProperty() {} }; this._cls = new Set(); this.scrollTop = 0; this.scrollHeight = 0; this.host = null;
    const self = this; this.classList = { add: c => self._cls.add(c), remove: c => self._cls.delete(c), contains: c => self._cls.has(c) }; }
  appendChild(c) { c.parent = this; this.children.push(c); return c; }
  replaceChildren(...cs) { this.children = []; cs.forEach(c => this.appendChild(c)); }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter(c => c !== this); }
  setAttribute(k, v) { this.attrs[k] = v; }
  addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); }
  attachShadow() { const r = new N('#shadow'); r.host = this; this._shadow = r; return r; }
  focus() {}
  set textContent(t) { this.children = [Object.assign(new N('#text'), { text: String(t) })]; }
  get textContent() { return this.tag === '#text' ? this.text : this.children.map(c => c.textContent).join(''); }
}
const walk = (n, f) => { f(n); n.children.forEach(c => walk(c, f)); };
const find = (n, p) => { let r = []; walk(n, x => { if (p(x)) r.push(x); }); return r; };

const body = new N('body');
const calls = [];
const hostile = '<img src=x onerror=alert(1)> **bold** <script>alert(2)</script>\n- item one\n- item two [S1]';
const fakeFetch = (url, opt) => {
  calls.push({ url, opt });
  const reply = (obj, ok = true, status = 200) => Promise.resolve({ ok, status, json: () => Promise.resolve(obj) });
  if (url.endsWith('/v1/config')) return reply({ assistant_name: 'NexaCart Assistant', brand_color: '#4f46e5', welcome_message: 'Hi there' });
  if (url.endsWith('/v1/suggestions')) return reply({ suggestions: ['What is the return window?'] });
  if (url.endsWith('/v1/ask')) {
    const q = JSON.parse(opt.body).question;
    if (q === 'boom') return reply({ error: { message: 'x' } }, false, 429);
    return reply({ session_id: 's', answer: { status: 'conflict', text: hostile, conflict: { explanation: '<b>old</b> vs new' }, citations: [{ sid: 'S1', filename: 'a<script>.pdf', page: 2, quote: '<img src=x onerror=1>', doc_status: 'superseded' }],
      clarify_options: ['Laptop <i>x</i>'], trust: { level: 'partial', checks: [{ id: 'c', label: 'L', status: 'warn' }] }, receipt_id: 'R-ABCDEF0123456789', query_id: 'qabcdef0123', needs_human: true, as_of_note: 'as of 2025-06-15' } });
  }
  if (url.endsWith('/v1/feedback')) return reply({ ok: true });
  if (url.endsWith('/v1/escalate')) return reply({ ticket_id: 'T-ABC123' });
  return reply({}, false, 404);
};
const script = { getAttribute: k => ({ 'data-key': 'pgl_test', 'data-api': 'http://api.test' }[k] || null), src: 'http://api.test/widget.js' };
const sandbox = { document: { currentScript: script, body, createElement: t => new N(t), createElementNS: (_, t) => new N(t), createTextNode: t => Object.assign(new N('#text'), { text: t }) },
  window: {}, location: { href: 'http://site.test/' }, sessionStorage: { getItem: () => null, setItem() {} }, fetch: fakeFetch, URL, encodeURIComponent, setTimeout, console, Promise };
vm.runInNewContext(code, sandbox);

const tick = () => new Promise(r => setTimeout(r, 15));
(async () => {
  const fail = m => { console.error('FAIL:', m); process.exit(1); };
  await tick();
  const host = body.children[0];
  const sh = host && host._shadow;
  if (!sh) fail('shadow root not attached');
  const log = find(sh, n => n.attrs.role === 'log')[0];
  const form = find(sh, n => n.tag === 'form')[0];
  const input = find(sh, n => n.tag === 'input')[0];
  if (!log || !form || !input) fail('widget structure missing');

  if (!/Hi there/.test(log.textContent)) fail('greeting from /v1/config not shown');
  if (!/What is the return window\?/.test(log.textContent)) fail('suggestion chip not shown');
  if (!calls.some(c => c.opt.headers && c.opt.headers.Authorization === 'Bearer pgl_test')) fail('API key not sent');

  input.value = 'What is the return window?';
  form.listeners.submit[0]({ preventDefault() {} });
  await tick(); await tick();

  const tags = []; walk(log, n => tags.push(n.tag));
  if (tags.includes('img') || tags.includes('script') || tags.includes('i') || tags.includes('b')) fail('server text was turned into HTML elements: ' + tags.filter(t => ['img', 'script', 'i', 'b'].includes(t)));
  const text = log.textContent;
  for (const s of ['<img src=x onerror=alert(1)>', '<script>alert(2)</script>', 'a<script>.pdf', '<b>old</b> vs new']) if (!text.includes(s)) fail('hostile text not shown verbatim as text: ' + s);
  if (!tags.includes('strong')) fail('**bold** markup not rendered as <strong>');
  if (!tags.includes('li') || !tags.includes('sup')) fail('list/citation markers not rendered');
  if (!/documents disagree/.test(text) || !/older version/.test(text) || !/Verified with notes/.test(text) || !/as of 2025-06-15/.test(text)) fail('status/trust/as-of banners missing');
  const link = find(log, n => n.tag === 'a')[0];
  if (!link || link.href !== 'http://api.test/r/R-ABCDEF0123456789') fail('receipt link wrong: ' + (link && link.href));
  const ask = calls.filter(c => c.url.endsWith('/v1/ask')).pop();
  const sent = JSON.parse(ask.opt.body);
  if (sent.question !== 'What is the return window?' || !sent.session_id) fail('ask payload wrong');

  // clarification chip sends the combined question; feedback + escalation flows
  const chip = find(log, n => n.className === 'chip' && /Laptop/.test(n.textContent))[0];
  if (!chip) fail('clarify chip missing');
  chip.listeners.click[0](); await tick(); await tick();
  const second = JSON.parse(calls.filter(c => c.url.endsWith('/v1/ask')).pop().opt.body);
  if (!/What is the return window\? \(Laptop <i>x<\/i>\)/.test(second.question)) fail('chip question wrong: ' + second.question);
  if (second.history.length !== 2) fail('history not sent');

  const thumbs = find(log, n => n.className === 'act' && n.textContent === '👍')[0];
  thumbs.listeners.click[0](); await tick();
  if (!calls.some(c => c.url.endsWith('/v1/feedback') && JSON.parse(c.opt.body).value === 1)) fail('feedback not sent');

  const human = find(log, n => n.className === 'act' && /human/.test(n.textContent))[0];
  human.listeners.click[0](); await tick();
  const create = find(log, n => n.className === 'act' && /ticket/.test(n.textContent))[0];
  create.listeners.click[0](); await tick(); await tick();
  if (!/T-ABC123/.test(log.textContent)) fail('ticket confirmation missing');

  // rate limit message
  input.value = 'boom'; form.listeners.submit[0]({ preventDefault() {} }); await tick(); await tick();
  if (!/too quickly/.test(log.textContent)) fail('429 not handled');
  console.log('widget smoke test OK');
})().catch(e => { console.error('FAIL (exception):', e); process.exit(1); });
