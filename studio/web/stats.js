/* VirtualHuman statistics engine (browser + Node). Mirrors worker/stats.py.
 * Formulas are in comments next to each function. Labels: 1 = good (swipe right), 0 = bad (left);
 * "unsure" (swipe up) is stored but excluded from every estimator below.
 */
(function (root) {
  // ---------- random ----------
  function rng(seed) { // mulberry32, deterministic
    let a = seed >>> 0;
    return function () { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  }
  function randn(r) { let u = 0; while (u === 0) u = r(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * r()); }

  // ---------- Beta-Bernoulli ----------
  function lgamma(x) { // Lanczos
    const g = 7, c = [0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059, 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
    if (x < 0.5) return Math.log(Math.PI / Math.sin(Math.PI * x)) - lgamma(1 - x);
    x -= 1; let s = c[0]; for (let i = 1; i < g + 2; i++) s += c[i] / (x + i);
    const t = x + g + 0.5; return 0.5 * Math.log(2 * Math.PI) + (x + 0.5) * Math.log(t) - t + Math.log(s);
  }
  function betacf(x, a, b) { // continued fraction (Numerical Recipes)
    const MAXIT = 300, EPS = 3e-14, FPMIN = 1e-300; let qab = a + b, qap = a + 1, qam = a - 1, c = 1, d = 1 - qab * x / qap;
    if (Math.abs(d) < FPMIN) d = FPMIN; d = 1 / d; let h = d;
    for (let m = 1; m <= MAXIT; m++) {
      const m2 = 2 * m; let aa = m * (b - m) * x / ((qam + m2) * (a + m2));
      d = 1 + aa * d; if (Math.abs(d) < FPMIN) d = FPMIN; c = 1 + aa / c; if (Math.abs(c) < FPMIN) c = FPMIN; d = 1 / d; h *= d * c;
      aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2));
      d = 1 + aa * d; if (Math.abs(d) < FPMIN) d = FPMIN; c = 1 + aa / c; if (Math.abs(c) < FPMIN) c = FPMIN; d = 1 / d;
      const del = d * c; h *= del; if (Math.abs(del - 1) < EPS) break;
    }
    return h;
  }
  function betaInc(x, a, b) { // regularized incomplete beta I_x(a,b)
    if (x <= 0) return 0; if (x >= 1) return 1;
    const bt = Math.exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * Math.log(x) + b * Math.log(1 - x));
    return x < (a + 1) / (a + b + 2) ? bt * betacf(x, a, b) / a : 1 - bt * betacf(1 - x, b, a) / b;
  }
  function betaQuantile(p, a, b) { let lo = 0, hi = 1; for (let i = 0; i < 60; i++) { const m = (lo + hi) / 2; if (betaInc(m, a, b) < p) lo = m; else hi = m; } return (lo + hi) / 2; }
  /* Prior Beta(1,1). k "good" of n binary swipes -> posterior Beta(1+k, 1+n-k).
     mean = (1+k)/(2+n); var = ab/((a+b)^2(a+b+1)); 95% CrI = [Q(.025), Q(.975)]. */
  function betaPosterior(k, n, a0 = 1, b0 = 1) {
    const a = a0 + k, b = b0 + n - k, lo = betaQuantile(0.025, a, b), hi = betaQuantile(0.975, a, b);
    return { a, b, k, n, mean: a / (a + b), var: a * b / ((a + b) ** 2 * (a + b + 1)), lo, hi, width: hi - lo };
  }

  // ---------- Dawid-Skene (binary, gold-anchored) ----------
  /* Latent truth z_u in {0,1} for unit u (= item x dimension), prevalence pi_d per dimension d.
     Rater j: sensitivity se_j = P(y=1|z=1), specificity sp_j = P(y=0|z=0), shared across dimensions.
     E-step: P(z_u=1|y) ∝ pi_d * prod_j se_j^y (1-se_j)^(1-y);  P(z_u=0|y) ∝ (1-pi_d) * prod_j (1-sp_j)^y sp_j^(1-y).
             Gold units are clamped to their known label (anchoring).
     M-step (MAP with Beta(2,2) prior to avoid 0/1 estimates):
             se_j = (1 + sum_u q_u y_uj) / (2 + sum_u q_u),  sp_j = (1 + sum_u (1-q_u)(1-y_uj)) / (2 + sum_u (1-q_u)).
     Raters in `exclude` (e.g. speeders) get weight 0. Low-reliability raters are down-weighted automatically
     because their log-likelihood ratio log(se/(1-sp)) is near 0. */
  function dawidSkene(resp, opts = {}) {
    const gold = opts.gold || new Map(), exclude = opts.exclude || new Set(), iters = opts.iters || 50;
    const units = new Map(), raters = new Map();
    for (const r of resp) {
      if (r.label !== 0 && r.label !== 1) continue; if (exclude.has(r.rater)) continue;
      if (!units.has(r.unit)) units.set(r.unit, { dim: r.dim, obs: [] });
      units.get(r.unit).obs.push([r.rater, r.label]);
      if (!raters.has(r.rater)) raters.set(r.rater, { se: 0.7, sp: 0.7, n: 0, nGold: 0, goldCorrect: 0 });
      raters.get(r.rater).n++;
    }
    const q = new Map(); const pi = {};
    for (const [u, o] of units) { // init with majority vote
      if (gold.has(u)) { q.set(u, gold.get(u)); continue; }
      q.set(u, (o.obs.reduce((s, x) => s + x[1], 0) + 0.5) / (o.obs.length + 1));
    }
    let ll = 0;
    for (let it = 0; it < iters; it++) {
      // M-step
      const acc = new Map(); for (const id of raters.keys()) acc.set(id, [1, 2, 1, 2]);
      const pd = {};
      for (const [u, o] of units) {
        const qu = q.get(u); (pd[o.dim] = pd[o.dim] || [1, 2]); pd[o.dim][0] += qu; pd[o.dim][1] += 1;
        for (const [j, y] of o.obs) { const a = acc.get(j); a[0] += qu * y; a[1] += qu; a[2] += (1 - qu) * (1 - y); a[3] += 1 - qu; }
      }
      for (const [j, a] of acc) { const r = raters.get(j); r.se = a[0] / a[1]; r.sp = a[2] / a[3]; }
      for (const d in pd) pi[d] = pd[d][0] / pd[d][1];
      // E-step
      let newll = 0;
      for (const [u, o] of units) {
        let l1 = Math.log(pi[o.dim]), l0 = Math.log(1 - pi[o.dim]);
        for (const [j, y] of o.obs) { const r = raters.get(j); l1 += y ? Math.log(r.se) : Math.log(1 - r.se); l0 += y ? Math.log(1 - r.sp) : Math.log(r.sp); }
        const m = Math.max(l1, l0); newll += m + Math.log(Math.exp(l1 - m) + Math.exp(l0 - m));
        q.set(u, gold.has(u) ? gold.get(u) : 1 / (1 + Math.exp(l0 - l1)));
      }
      if (it > 2 && Math.abs(newll - ll) < 1e-6) { ll = newll; break; } ll = newll;
    }
    for (const [u, o] of units) if (gold.has(u)) for (const [j, y] of o.obs) { const r = raters.get(j); r.nGold++; if (y === gold.get(u)) r.goldCorrect++; }
    for (const r of raters.values()) { r.weight = Math.log(r.se / (1 - r.sp)); r.balAcc = (r.se + r.sp) / 2; }
    return { post: q, raters, pi, ll };
  }

  // ---------- Speeders ----------
  /* A rater is flagged as a speeder when their median latency is below `ms` (default 1200 ms) over >= 5 swipes. */
  function speeders(resp, ms = 1200) {
    const by = new Map(); for (const r of resp) { if (!by.has(r.rater)) by.set(r.rater, []); by.get(r.rater).push(r.latency_ms || 0); }
    const out = new Set(); for (const [j, l] of by) { if (l.length < 5) continue; l.sort((a, b) => a - b); if (l[l.length >> 1] < ms) out.add(j); } return out;
  }

  // ---------- Krippendorff's alpha (nominal, binary) ----------
  /* Coincidence matrix over pairable values (units with >= 2 binary labels). For unit u with m_u values,
     each ordered pair of values from different raters adds 1/(m_u - 1) to o_ck.
     alpha = 1 - (n - 1) * sum_{c!=k} o_ck / sum_{c!=k} n_c n_k, n = total pairable values. */
  function krippAlpha(resp) {
    const units = new Map(); for (const r of resp) { if (r.label !== 0 && r.label !== 1) continue; if (!units.has(r.unit)) units.set(r.unit, []); units.get(r.unit).push(r.label); }
    let o01 = 0, n0 = 0, n1 = 0, nu = 0;
    for (const v of units.values()) { const m = v.length; if (m < 2) continue; nu++; const k1 = v.reduce((s, x) => s + x, 0), k0 = m - k1; o01 += (k0 * k1) / (m - 1); n0 += k0; n1 += k1; }
    const n = n0 + n1; if (n < 2 || n0 * n1 === 0) return { alpha: NaN, n, units: nu };
    return { alpha: 1 - (n - 1) * (2 * o01) / (2 * n0 * n1), n, units: nu };
  }

  // ---------- Paired comparison ----------
  /* Paired bootstrap: resample case indices with replacement B times; statistic = mean(b_i - a_i).
     95% CI = 2.5th and 97.5th percentiles. Two-sided p = 2 * min(share <= 0, share >= 0), floor 1/B. */
  function pairedBootstrap(a, b, B = 10000, seed = 7) {
    const n = a.length, r = rng(seed), d = a.map((x, i) => b[i] - x), obs = d.reduce((s, x) => s + x, 0) / n, bs = new Float64Array(B);
    for (let k = 0; k < B; k++) { let s = 0; for (let i = 0; i < n; i++) s += d[(r() * n) | 0]; bs[k] = s / n; }
    bs.sort(); let le = 0, ge = 0; for (const x of bs) { if (x <= 0) le++; if (x >= 0) ge++; }
    const sd = Math.sqrt(d.reduce((s, x) => s + (x - obs) ** 2, 0) / Math.max(1, n - 1));
    return { diff: obs, lo: bs[Math.floor(0.025 * B)], hi: bs[Math.ceil(0.975 * B) - 1], p: Math.max(1 / B, Math.min(1, 2 * Math.min(le, ge) / B)), dz: sd > 0 ? obs / sd : 0, n, B };
  }
  /* Exact McNemar on paired pass/fail. b = A pass & B fail, c = A fail & B pass.
     p = min(1, 2 * sum_{i<=min(b,c)} C(b+c, i) / 2^(b+c)). Effect sizes: risk difference (c-b)/n, odds ratio c/b (0.5 continuity). */
  function mcnemar(passA, passB) {
    let b = 0, c = 0; for (let i = 0; i < passA.length; i++) { if (passA[i] && !passB[i]) b++; if (!passA[i] && passB[i]) c++; }
    const m = b + c; let p = 1;
    if (m > 0) { let s = 0; for (let i = 0; i <= Math.min(b, c); i++) s += Math.exp(lgamma(m + 1) - lgamma(i + 1) - lgamma(m - i + 1) - m * Math.LN2); p = Math.min(1, 2 * s); }
    return { b, c, p, rd: (c - b) / passA.length, or: (c + 0.5) / (b + 0.5) };
  }
  /* Holm step-down: sort p ascending, adj_(i) = max_{k<=i} min(1, (m-k+1) p_(k)). */
  function holm(ps) {
    const m = ps.length, idx = ps.map((p, i) => [p, i]).sort((x, y) => x[0] - y[0]), out = new Array(m); let run = 0;
    idx.forEach(([p, i], k) => { run = Math.max(run, Math.min(1, (m - k) * p)); out[i] = run; }); return out;
  }
  function cohenKappa(x, y) { // binary
    const n = x.length; if (!n) return { kappa: NaN, acc: NaN, n: 0 };
    let a = 0, px = 0, py = 0; for (let i = 0; i < n; i++) { if (x[i] === y[i]) a++; px += x[i]; py += y[i]; }
    const po = a / n, pe = (px / n) * (py / n) + (1 - px / n) * (1 - py / n);
    return { kappa: pe === 1 ? 1 : (po - pe) / (1 - pe), acc: po, n };
  }

  // ---------- MRP (Bayesian logistic regression + poststratification) ----------
  /* logit P(agree) = b0 + a_age[k] + r_region[l]; priors b0 ~ N(0, 2.5^2), group effects ~ N(0, tau^2) with tau = 1
     (partial pooling with a FIXED group variance; a full MRP would also estimate tau). Fit = posterior mode by Newton-Raphson,
     uncertainty by the Laplace approximation N(mode, H^-1). Poststratify: theta = sum_cells N_cell * p_cell / sum N_cell,
     with N_cell from target margins (assumes independence of age and region). 95% interval from 2000 posterior draws. */
  function mrp(rows, levels, target, draws = 2000, seed = 11) {
    const ages = levels.age, regs = levels.region, P = 1 + ages.length + regs.length;
    const X = rows.map((r) => { const x = new Array(P).fill(0); x[0] = 1; x[1 + ages.indexOf(r.age)] = 1; x[1 + ages.length + regs.indexOf(r.region)] = 1; return x; });
    const y = rows.map((r) => r.y), prec = [1 / 6.25].concat(new Array(P - 1).fill(1));
    let beta = new Array(P).fill(0), H;
    for (let it = 0; it < 30; it++) {
      const g = beta.map((b, i) => -prec[i] * b); H = Array.from({ length: P }, (_, i) => Array.from({ length: P }, (_, j) => (i === j ? prec[i] : 0)));
      X.forEach((x, n) => { const eta = x.reduce((s, v, i) => s + v * beta[i], 0), p = 1 / (1 + Math.exp(-eta)), w = p * (1 - p);
        for (let i = 0; i < P; i++) { if (!x[i]) continue; g[i] += (y[n] - p) * x[i]; for (let j = 0; j < P; j++) if (x[j]) H[i][j] += w * x[i] * x[j]; } });
      const step = solve(H, g); beta = beta.map((b, i) => b + step[i]); if (Math.max(...step.map(Math.abs)) < 1e-8) break;
    }
    const L = chol(inv(H)), r = rng(seed), cells = [];
    for (const a of ages) for (const g of regs) cells.push({ a, g, w: target.age[a] * target.region[g] });
    const est = (b) => cells.reduce((s, c) => s + c.w / (1 + Math.exp(-(b[0] + b[1 + ages.indexOf(c.a)] + b[1 + ages.length + regs.indexOf(c.g)]))), 0);
    const th = []; for (let k = 0; k < draws; k++) { const z = beta.map(() => randn(r)); th.push(est(beta.map((b, i) => b + L[i].reduce((s, l, j) => s + l * z[j], 0)))); }
    th.sort((p, q) => p - q);
    const raw = y.reduce((s, v) => s + v, 0) / Math.max(1, y.length);
    const sampleShare = {}; for (const a of ages) sampleShare[a] = rows.filter((r) => r.age === a).length / Math.max(1, rows.length);
    for (const g of regs) sampleShare[g] = rows.filter((r) => r.region === g).length / Math.max(1, rows.length);
    // Representativeness gap = total variation distance between sample and target margins (avg of age and region).
    const tvd = (0.5 * ages.reduce((s, a) => s + Math.abs(sampleShare[a] - target.age[a]), 0) + 0.5 * regs.reduce((s, g) => s + Math.abs(sampleShare[g] - target.region[g]), 0)) / 2;
    return { est: est(beta), lo: th[Math.floor(0.025 * draws)], hi: th[Math.floor(0.975 * draws)], raw, n: rows.length, sampleShare, tvd, beta };
  }
  function solve(A, b) { const n = b.length, M = A.map((r, i) => r.concat([b[i]]));
    for (let i = 0; i < n; i++) { let p = i; for (let k = i + 1; k < n; k++) if (Math.abs(M[k][i]) > Math.abs(M[p][i])) p = k; [M[i], M[p]] = [M[p], M[i]];
      for (let k = i + 1; k < n; k++) { const f = M[k][i] / M[i][i]; for (let j = i; j <= n; j++) M[k][j] -= f * M[i][j]; } }
    const x = new Array(n); for (let i = n - 1; i >= 0; i--) { let s = M[i][n]; for (let j = i + 1; j < n; j++) s -= M[i][j] * x[j]; x[i] = s / M[i][i]; } return x; }
  function inv(A) { const n = A.length; return A.map((_, j) => solve(A, A.map((__, i) => (i === j ? 1 : 0)))).map((col, j, cols) => cols.map((c) => c[j])); }
  function chol(A) { const n = A.length, L = A.map(() => new Array(n).fill(0));
    for (let i = 0; i < n; i++) for (let j = 0; j <= i; j++) { let s = A[i][j]; for (let k = 0; k < j; k++) s -= L[i][k] * L[j][k]; L[i][j] = i === j ? Math.sqrt(Math.max(s, 1e-12)) : s / L[j][j]; } return L; }

  /* Zero failures in n tests: one-sided 95% upper bound = 1 - 0.05^(1/n) (exact), ~ 3/n ("rule of three"). */
  function ruleOfThree(n) { return n > 0 ? 1 - Math.pow(0.05, 1 / n) : 1; }
  const S = { ruleOfThree, rng, randn, betaInc, betaQuantile, betaPosterior, dawidSkene, speeders, krippAlpha, pairedBootstrap, mcnemar, holm, cohenKappa, mrp };
  if (typeof module !== 'undefined') module.exports = S; else root.Stats = S;
})(typeof window !== 'undefined' ? window : globalThis);
