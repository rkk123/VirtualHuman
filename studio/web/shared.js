/* Shared state, database and routing for the studio and the game (one page, two apps: #play opens the game). */
{
const A = (window.App = {});
A.$ = (s, el = document) => el.querySelector(s);
A.esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
A.pct = (x, d = 0) => (x == null || isNaN(x) ? '–' : (100 * x).toFixed(d) + '%');
A.f2 = (x) => (x == null || isNaN(x) ? '–' : x.toFixed(2));
A.pfmt = (p) => (p == null || isNaN(p) ? '–' : p < 0.001 ? '<0.001' : p.toFixed(3));
A.ls = { get(k, d) { try { const v = localStorage.getItem('vh5.' + k); return v ? JSON.parse(v) : d; } catch { return d; } }, set(k, v) { try { localStorage.setItem('vh5.' + k, JSON.stringify(v)); } catch {} } };
A.uid = () => Math.random().toString(36).slice(2, 8) + Date.now().toString(36).slice(-4);
A.today = () => { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
A.use = (n) => { try { return window.claude ? claude.use(n) : Promise.resolve(null); } catch { return Promise.resolve(null); } };
A.URL = 'https://claude.ai/artifact/HUs24Tkj1LknmQw7utYKMB';
A.dimName = (d) => (Bank.DIMS.find((x) => x.id === d) || {}).short || d;
A.dimFull = (d) => (Bank.DIMS.find((x) => x.id === d) || {}).name || d;
A.db = null; A.user = null; A.me = { id: null, name: '' }; A.role = 'analyst'; A.dbState = 'connecting';
A.questions = []; A.players = []; A.popsDb = []; A.studiesDb = []; A.agentsDb = []; A.humansDb = []; A.auditLog = [];
A.importedAgents = () => A.agentsDb.filter((a) => a.kind === 'standin' && Array.isArray(a.flaws));
A.reSim = () => { A.sim = Engine.simulateCrowd(4242, A.importedAgents()); };
A.reSim();
A.allAgents = () => Bank.AGENTS.map((a) => ({ ...a, seeded: true })).concat(A.agentsDb);
A.allStudies = () => Bank.SEED_STUDIES.concat(A.studiesDb);
A.allPops = () => Bank.POPULATIONS.concat(A.popsDb);
A.popById = (id) => A.allPops().find((p) => p.id === id) || Bank.POPULATIONS[0];
A.allHumans = () => Bank.HUMANS.map((h) => ({ ...h, seeded: true })).concat(A.humansDb);
A.realResponses = () => { const out = [];
  for (const p of A.players) for (const x of p.responses || []) { if (!x || typeof x.unit !== 'string') continue; out.push({ id: String(x.id), player: 'u:' + p.id, unit: x.unit, flag: x.flag === 1 ? 1 : 0, sentence: Number.isInteger(x.sentence) ? x.sentence : null, latency_ms: +x.latency_ms || 0, ts: +x.ts || 0, simulated: false, role: String(p.role || ''), study: typeof x.study === 'string' ? x.study : null }); }
  return out; };
A.audit = async (what, extra = {}) => { const e = { who: A.me.id || 'local', what: String(what).slice(0, 200), ts: Date.now(), ...extra }; A.auditLog = [e].concat(A.auditLog);
  if (A.db) try { await A.db.collection('audit').add(e); } catch {} };
A.listeners = [];
A.onData = (fn) => A.listeners.push(fn);
const fire = () => { for (const f of A.listeners) try { f(); } catch (e) { console.error(e); } };
let t = 0, pend = null; A.changed = () => { const n = Date.now(); if (n - t < 700) { clearTimeout(pend); pend = setTimeout(A.changed, 750); return; } t = n; fire(); };
A.route = () => { const h = (location.hash || '').slice(1); const game = h === 'play' || h.startsWith('play-');
  if (game !== document.body.classList.contains('gm')) { const md = document.getElementById('modal'); if (md) { md.innerHTML = ''; md.className = ''; } } document.body.classList.toggle('gm', game); document.body.classList.toggle('st', !game);
  if (game) window.Game && Game.show(h.slice(5)); else window.Studio && Studio.show(h); };
addEventListener('hashchange', A.route);
(async () => {
  const timer = setTimeout(() => { if (A.dbState === 'connecting') { A.dbState = 'not reachable yet'; fire(); } }, 10000);
  try { [A.db, A.user] = await Promise.all([A.use('db'), A.use('user')]); } catch { A.db = null; }
  try { if (A.user) { const me = await A.user.me(); A.me = { id: await A.user.id(), name: (me && me.name) || '' }; A.role = (await A.user.isOwner()) || (await A.user.canEdit()) ? 'admin' : 'analyst'; } } catch {}
  if (!A.db) { clearTimeout(timer); A.dbState = 'off'; fire(); return; }
  const coll = (name, set) => A.db.collection(name).onSnapshot((s) => { clearTimeout(timer); A.dbState = 'ok'; set(s.docs.filter((d) => d.exists).map((d) => ({ ...(d.data() || {}), id: d.id }))); A.changed(); }, (e) => { A.dbState = 'error ' + (e && e.code); fire(); });
  coll('players', (l) => (A.players = l));
  coll('studies', (l) => (A.studiesDb = l.filter((s) => Array.isArray(s.agents) && Array.isArray(s.dims) && typeof s.name === 'string')));
  coll('agents', (l) => { A.agentsDb = l.filter((a) => typeof a.name === 'string'); A.reSim(); });
  coll('vhumans', (l) => { A.humansDb = l.filter((h) => typeof h.name === 'string' && h.kind !== 'population' && h.kind !== 'question'); A.questions = l.filter((h) => h.kind === 'question' && typeof h.q === 'string' && Array.isArray(h.opts)).map((h) => ({ ...h, ts: +h.ts || 0 })); A.popsDb = l.filter((h) => h.kind === 'population' && typeof h.name === 'string' && h.shares && typeof h.shares === 'object'); });
  A.db.collection('audit').orderBy('ts', 'desc').limit(500).onSnapshot((s) => { A.auditLog = s.docs.map((d) => d.data()); A.changed(); }, () => {});
  fire();
})();
}
