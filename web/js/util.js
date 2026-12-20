// Utilidades: datos, formato, cuotas, distribuciones y evaluación de picks (réplica de nfledge/picks.py y risk.py).
export const $ = (s, el = document) => el.querySelector(s);
export const $$ = (s, el = document) => [...el.querySelectorAll(s)];
export const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// ---------------------------------------------------------------- datos
const cache = new Map();
export async function getJSON(path) {
  if (cache.has(path)) return cache.get(path);
  const p = fetch(path, { cache: "no-cache" }).then(r => { if (!r.ok) throw new Error(path + " " + r.status); return r.json(); });
  cache.set(path, p);
  p.catch(() => cache.delete(path));
  return p;
}
export async function getSims(game) {
  if (!game.sims) return null;
  const key = "sims:" + game.id;
  if (cache.has(key)) return cache.get(key);
  const p = fetch(game.sims.file).then(r => r.arrayBuffer()).then(buf => {
    const n = game.sims.n, cols = {};
    game.sims.cols.forEach((k, i) => { cols[k] = new Uint16Array(buf, i * n * 2, n); });
    return { n, cols };
  });
  cache.set(key, p);
  return p;
}

// ---------------------------------------------------------------- almacenamiento local (líneas, parlay, ajustes)
export const store = {
  get(k, d) { try { const v = localStorage.getItem("ze_" + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("ze_" + k, JSON.stringify(v)); } catch { /* modo privado */ } },
};

// ---------------------------------------------------------------- formato
export const pct = (x, d = 1) => (x == null || isNaN(x)) ? "–" : (x * 100).toFixed(d) + "%";
export const f1 = (x, d = 1) => (x == null || isNaN(x)) ? "–" : Number(x).toFixed(d);
export const sgn = (x, d = 1) => (x == null || isNaN(x)) ? "–" : (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x).toFixed(d);
export const am = o => o == null ? "–" : (o > 0 ? "+" + Math.round(o) : String(Math.round(o)));
export function ago(iso) {
  if (!iso) return "?";
  const t = new Date(/Z|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso + "Z");
  const m = (Date.now() - t.getTime()) / 60000;
  if (m < 2) return "hace un momento"; if (m < 90) return `hace ${Math.round(m)} min`;
  if (m < 2880) return `hace ${Math.round(m / 60)} h`; return `hace ${Math.round(m / 1440)} días`;
}
export function kickoff(iso, opts = { weekday: "short", hour: "numeric", minute: "2-digit" }) {
  if (!iso) return "";
  const d = new Date(/Z|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso + "Z");
  return d.toLocaleString("es-MX", opts);
}
const TEAM_COL = { ARI: "#97233F", ATL: "#A71930", BAL: "#4B2E83", BUF: "#00338D", CAR: "#0085CA", CHI: "#0B162A", CIN: "#E8590C", CLE: "#E8590C", DAL: "#1B3A6B", DEN: "#F26B21", DET: "#0076B6", GB: "#1F5C3F", HOU: "#0B2A4A", IND: "#1D5FA8", JAX: "#00778B", KC: "#C8102E", LAC: "#1B6EC2", LA: "#2A4C9B", LV: "#4A4F55", MIA: "#008E97", MIN: "#4F2683", NE: "#1B2D5C", NO: "#8A7A4B", NYG: "#0B2265", NYJ: "#125740", PHI: "#00676B", PIT: "#C9A100", SEA: "#2B6B2B", SF: "#AA0000", TB: "#C0392B", TEN: "#4B92DB", WAS: "#7A1F2B" };
export const teamBadge = (t, size = 38) => `<span class="tlogo" style="background:${TEAM_COL[t] || "#33414f"};width:${size}px;height:${size}px;font-size:${Math.round(size / 3.1)}px">${esc(t)}</span>`;
export const STAT = { pass_yds: "Yardas por pase", pass_att: "Intentos", cmp: "Completos", pass_td: "TD de pase", int: "Intercepciones", rush_yds: "Yardas por tierra", rush_att: "Acarreos", rec: "Recepciones", rec_yds: "Yardas por recepción", tgt: "Targets", any_td: "TD en cualquier momento" };
export const STAT_SHORT = { pass_yds: "Yds pase", pass_att: "Intentos", cmp: "Comp.", pass_td: "TD pase", int: "Intercep.", rush_yds: "Yds tierra", rush_att: "Acarreos", rec: "Rec.", rec_yds: "Yds rec.", tgt: "Targets", any_td: "TD cualq." };

// ---------------------------------------------------------------- cuotas
export function parseOdds(x) {   // americano (+150, -110) o decimal (1.91) → decimal
  if (x == null) return null;
  let s = String(x).trim().replace("−", "-").replace(",", ".");
  if (!s) return null;
  if (/^(ev|even|pk)$/i.test(s)) return 2;
  const v = parseFloat(s);
  if (isNaN(v)) return null;
  if (Math.abs(v) >= 100) return v > 0 ? 1 + v / 100 : 1 + 100 / Math.abs(v);
  if (v > 1 && v < 100) return v;
  return null;
}
export const dec2am = d => d >= 2 ? Math.round((d - 1) * 100) : Math.round(-100 / (d - 1));
export const implied = d => 1 / d;
export function twoWayNoVig(da, db) {   // método de potencia
  const pa = 1 / da, pb = 1 / db;
  let lo = 0.5, hi = 3;
  for (let i = 0; i < 60; i++) { const k = (lo + hi) / 2; (Math.pow(pa, k) + Math.pow(pb, k) > 1) ? lo = k : hi = k; }
  const k = (lo + hi) / 2;
  return [Math.pow(pa, k), Math.pow(pb, k), pa + pb - 1];
}
export const breakeven = (d, pPush = 0) => (1 - pPush) / d;
export const evOf = (p, d, pPush = 0) => p * (d - 1) - (1 - p - pPush);
export const fairDec = (p, pPush = 0) => p > 0 ? 1 + (1 - p - pPush) / p : Infinity;
export const kelly = (p, d, pPush = 0, frac = 0.25, cap = 0.02) => { const b = d - 1, l = 1 - p - pPush; const f = b > 0 ? (p * b - l) / b : 0; return Math.max(0, Math.min(cap, f * frac)); };
export function light(p) { const x = p * 100; return x >= 70 ? { c: "verde", t: "Probabilidad alta" } : x >= 60 ? { c: "amarillo", t: "Probabilidad media-alta" } : x >= 50 ? { c: "naranja", t: "Probabilidad media" } : { c: "rojo", t: "Probabilidad baja" }; }

// ---------------------------------------------------------------- distribuciones
function cdfQ(q, x) {
  if (x < q[0]) return 0; if (x >= q[q.length - 1]) return 1;
  let lo = 0, hi = q.length;
  while (lo < hi) { const m = (lo + hi) >> 1; if (q[m] <= x) lo = m + 1; else hi = m; }
  const i = lo, a = q[i - 1], b = q[i];
  return (i - 1 + (b > a ? (x - a) / (b - a) : 0)) / 100;
}
export function overPush(dist, line, shift = 0) {
  let pushOk;
  if (shift) { line = line / (1 + shift); pushOk = false; } else pushOk = Math.abs(line - Math.round(line)) < 1e-9;
  if (dist.pmf) {
    const pmf = dist.pmf; let over = 0;
    for (let k = 0; k < pmf.length; k++) if (k > line + 1e-12) over += pmf[k];
    const r = Math.round(line);
    return [over, (pushOk && r >= 0 && r < pmf.length) ? pmf[r] : 0];
  }
  const q = dist.q;
  if (pushOk) { const a = cdfQ(q, line + 0.5), b = cdfQ(q, line - 0.5); return [1 - a, Math.max(a - b, 0)]; }
  return [shift ? 1 - cdfQ(q, line) : 1 - cdfQ(q, Math.floor(line) + 0.5), 0];
}
export function densityBins(dist, nbins = 28) {   // para dibujar la distribución
  if (dist.pmf) { const pm = dist.pmf; return pm.map((p, k) => ({ x0: k - 0.5, x1: k + 0.5, p, label: k })); }
  const q = dist.q, lo = q[0], hi = q[q.length - 1] || 1;
  const step = Math.max(1, Math.ceil((hi - lo) / nbins / 5) * 5);
  const out = []; let prev = cdfQ(q, lo - 1);
  for (let x = Math.floor(lo / step) * step; x <= hi + step; x += step) {
    const c = cdfQ(q, x + step - 0.5); out.push({ x0: x - 0.5, x1: x + step - 0.5, p: Math.max(c - prev, 0), label: x }); prev = c;
  }
  return out;
}

// ---------------------------------------------------------------- recomendación (réplica de risk.recommend)
export function recommend({ p, pLo, ev, evLo, edge, marginErr, conf, provenMarket = true }) {
  const alerts = [];
  if (edge < marginErr) alerts.push("El edge estimado es menor que el margen de error del modelo en este mercado.");
  if (conf < 50) alerts.push("Confianza baja: la estimación depende de pocos datos o de variables muy inciertas.");
  if (!provenMarket) alerts.push("El backtest NO ha demostrado ventaja del modelo en este tipo de mercado.");
  let tier, why;
  const extreme = p >= 0.85;
  if (extreme) alerts.push("Probabilidad extrema (≥85 %) frente a una línea de mercado: casi siempre significa un dato faltante (lesión, cambio de rol) o una línea mal escrita. Verifica antes de confiar.");
  if (evLo > 0 && conf >= 50 && provenMarket && !extreme) { tier = "VALOR POSIBLE"; why = "El EV sigue siendo positivo aun descontando el margen de error del modelo."; }
  else if (extreme && ev > 0.01 && provenMarket) { tier = "VIGILAR"; why = "Edge enorme: se limita a VIGILAR hasta confirmar que la línea y los datos del jugador son correctos."; }
  else if (ev > 0.01 && conf >= 35 && edge >= marginErr && provenMarket) { tier = "VIGILAR"; why = "EV positivo con la estimación central, pero no es robusto al error del modelo."; }
  else if (ev < -0.05) { tier = "EVITAR"; why = "El valor esperado es claramente negativo."; }
  else { tier = "NO BET"; why = "No hay evidencia suficiente de valor."; }
  return { tier, why, alerts };
}
// Probabilidades moderadas frente a la línea de mercado (misma fórmula que picks.anchored_over en Python).
const logit = p => { p = Math.min(Math.max(p, 0.005), 0.995); return Math.log(p / (1 - p)); };
export function anchoredOver(dist, line, anchor, cal, shift = 0) {
  const [o0, pu0] = overPush(dist, anchor), m0 = logit(o0 / Math.max(1 - pu0, 1e-9));
  const [o, pu] = overPush(dist, line), m = logit(o / Math.max(1 - pu, 1e-9));
  let z = cal.a + cal.b * Math.min(Math.max(m0, -1.1), 1.1) + (m - m0);     // 1.1 = logit(0.75)
  if (shift) z += cal.b * (logit(overPush(dist, line, shift)[0]) - m);
  return [(1 / (1 + Math.exp(-z))) * (1 - pu), pu];
}
export function evaluateProp(dist, stat, line, side, oddsDec, conf, meta, pNoVig = null, anchor = null) {
  const margin = meta.error_margin[stat] ?? 0.10, cal = meta.market_cal, anchored = !!cal && anchor != null;
  const over = sh => anchored ? anchoredOver(dist, line, anchor, cal, sh) : overPush(dist, line, sh);
  const [ov, pu] = over(0);
  const p = side === "over" ? ov : 1 - ov - pu;
  const raw = overPush(dist, line), pRaw = side === "over" ? raw[0] : 1 - raw[0] - raw[1];
  const ps = [p];
  for (const sh of [-margin, margin]) { const [o2] = over(sh); ps.push(side === "over" ? o2 : 1 - o2); }
  if (anchored) ps.push(p - 0.035);                       // incertidumbre del propio ajuste
  const pLo = Math.min(...ps);
  const ev = evOf(p, oddsDec, pu), evLo = evOf(pLo, oddsDec, pu), be = breakeven(oddsDec, pu), edge = p - be;
  const rec = recommend({ p, pLo, ev, evLo, edge, marginErr: margin * 0.5, conf });
  if (anchored) {
    const [o0, pu0] = overPush(dist, anchor), mo = o0 / Math.max(1 - pu0, 1e-9);
    if (Math.max(mo, 1 - mo) >= 0.80) {
      const msg = "El modelo discrepa demasiado del mercado. En partidos pasados esos casos acertaron cerca de la mitad: suele faltar un dato (lesión, cambio de rol).";
      rec.alerts.push(msg);
      if (rec.tier === "VALOR POSIBLE" || rec.tier === "VIGILAR") { rec.tier = "NO BET"; rec.why = msg; }
    }
  }
  if (cal && !anchored) {
    const msg = "Sin línea de mercado de referencia: la probabilidad no está ajustada (el modelo tiende a exagerar).";
    rec.alerts.push(msg);
    if (rec.tier === "VALOR POSIBLE" || rec.tier === "VIGILAR") { rec.tier = "NO BET"; rec.why = msg; }
  }
  return { p, pRaw, anchored, pPush: pu, pLo, ev, evLo, edge, breakeven: be, fair: fairDec(p, pu), kelly: kelly(p, oddsDec, pu), oddsDec, pNoVig, margin, light: light(p), ...rec };
}
export function tierClass(t) { return { "VALOR POSIBLE": "valor", "VIGILAR": "vigilar", "NO BET": "nobet", "EVITAR": "evitar" }[t] || "nobet"; }
export const tierHTML = t => `<span class="tier ${tierClass(t)}">${esc(t)}</span>`;
export const lightHTML = (p) => { const l = light(p); return `<span class="tl ${l.c}" title="${l.t}"></span>`; };
export const confHTML = (s, nivel) => `<span class="conf" title="Confidence Score (confiabilidad de la estimación, no probabilidad)"><span class="bar"><i style="width:${Math.round(s)}%"></i></span>${Math.round(s)}${nivel ? " · " + esc(nivel) : ""}</span>`;

// ---------------------------------------------------------------- mercados de partido a partir de la pmf
export const MV = Array.from({ length: 121 }, (_, i) => i - 60);
export function mlProbs(pm) { let w = 0, l = 0, t = 0; MV.forEach((m, i) => { if (m > 0) w += pm[i]; else if (m < 0) l += pm[i]; else t += pm[i]; }); return [w, l, t]; }
export function spreadProbs(pm, homeLine) { let w = 0, l = 0, p = 0; MV.forEach((m, i) => { const v = m + homeLine; if (v > 1e-9) w += pm[i]; else if (v < -1e-9) l += pm[i]; else p += pm[i]; }); return [w, l, p]; }
export function totalProbs(pt, line) { let o = 0, u = 0, p = 0; pt.forEach((q, t) => { if (t > line + 1e-9) o += q; else if (t < line - 1e-9) u += q; else p += q; }); return [o, u, p]; }
// desplaza una pmf de margen/total (para el simulador): interpolación lineal de la media
export function shiftPmf(pm, delta, lo) {
  const out = new Array(pm.length).fill(0);
  const n = Math.floor(delta), fr = delta - n;
  pm.forEach((p, i) => { const a = i + n, b = a + 1; if (a >= 0 && a < out.length) out[a] += p * (1 - fr); if (b >= 0 && b < out.length) out[b] += p * fr; });
  const s = out.reduce((x, y) => x + y, 0) || 1; return out.map(x => x / s);
}
export const pmfMean = (pm, off = 0) => pm.reduce((s, p, i) => s + p * (i + off), 0);

// ---------------------------------------------------------------- líneas guardadas por el usuario
export function userLines() { return store.get("lines", {}); }
export function setUserLine(key, v) { const L = userLines(); if (v == null) delete L[key]; else L[key] = v; store.set("lines", L); }
export const lineKey = (gid, pid, stat) => `${gid}|${pid}|${stat}`;

export function toast(msg, ms = 2400) { const t = $("#toast"); t.textContent = msg; t.hidden = false; clearTimeout(toast._t); toast._t = setTimeout(() => t.hidden = true, ms); }
export function sheet(html) { $("#sheetContent").innerHTML = html; $("#sheet").hidden = false; $(".sheet-body").scrollTop = 0; }
export function closeSheet() { $("#sheet").hidden = true; }
