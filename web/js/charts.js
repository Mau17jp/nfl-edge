// Gráficas SVG propias (sin librerías). Todas devuelven strings HTML.
import { esc, densityBins, f1 } from "./util.js";

const W = 340, H = 150, PL = 8, PR = 8, PT = 14, PB = 22;
const VOLT = "#C6F432", BLUE = "#5AA9FF", DIM = "#33414f";

/** Histograma de probabilidad con zonas coloreadas.
 *  bars: [{x0,x1,p,label}], zone: fn(xmid)->color, markers: [{x,label,color,dash}] */
export function histogram(bars, { zone, markers = [], xmin, xmax, h = H, tickEvery = 5, fmt = v => v } = {}) {
  if (!bars.length) return "";
  xmin = xmin ?? bars[0].x0; xmax = xmax ?? bars[bars.length - 1].x1;
  const pmax = Math.max(...bars.map(b => b.p / (b.x1 - b.x0)), 1e-9);
  const X = x => PL + (x - xmin) / (xmax - xmin) * (W - PL - PR), Y = d => h - PB - d / pmax * (h - PB - PT);
  let s = `<svg class="ch" viewBox="0 0 ${W} ${h}" role="img">`;
  for (const b of bars) {
    if (b.x1 < xmin || b.x0 > xmax) continue;
    const x0 = X(Math.max(b.x0, xmin)), x1 = X(Math.min(b.x1, xmax)), dens = b.p / (b.x1 - b.x0);
    s += `<rect x="${x0 + .4}" y="${Y(dens)}" width="${Math.max(x1 - x0 - .8, .6)}" height="${Math.max(h - PB - Y(dens), 0)}" rx="1.5" fill="${zone ? zone((b.x0 + b.x1) / 2) : BLUE}" opacity=".92"/>`;
  }
  s += `<line class="ax" x1="${PL}" x2="${W - PR}" y1="${h - PB}" y2="${h - PB}"/>`;
  const first = Math.ceil(xmin / tickEvery) * tickEvery;
  for (let t = first; t <= xmax; t += tickEvery) s += `<text x="${X(t)}" y="${h - 6}" text-anchor="middle">${esc(fmt(t))}</text>`;
  const ms = markers.filter(m => m.x >= xmin && m.x <= xmax).sort((a, b) => a.x - b.x);
  ms.forEach((m, i) => {
    const x = X(m.x), nextClose = ms[i + 1] && X(ms[i + 1].x) - x < 80, prevClose = i > 0 && x - X(ms[i - 1].x) < 80;
    const anchor = nextClose ? "end" : prevClose ? "start" : (x > W - 70 ? "end" : "middle");
    s += `<line x1="${x}" x2="${x}" y1="${PT - 6}" y2="${h - PB}" stroke="${m.color}" stroke-width="1.6" ${m.dash ? 'stroke-dasharray="4 3"' : ""}/>`;
    s += `<text x="${x + (anchor === "end" && nextClose ? -4 : anchor === "start" ? 4 : 0)}" y="${PT - 7}" text-anchor="${anchor}" style="fill:${m.color};font-weight:700">${esc(m.label)}</text>`;
  });
  return s + "</svg>";
}

export function marginChart(pm, homeLine, mu, homeName, awayName) {
  const bars = pm.map((p, i) => ({ x0: i - 60 - .5, x1: i - 60 + .5, p, label: i - 60 }));
  const zone = x => (x + homeLine > 0) ? VOLT : (x + homeLine < 0 ? BLUE : "#aaa");
  const mk = [{ x: mu, label: `modelo ${mu > 0 ? "+" : ""}${f1(mu)}`, color: "#fff", dash: true }];
  if (homeLine != null) mk.push({ x: -homeLine, label: `línea ${-homeLine > 0 ? "+" : ""}${-homeLine}`, color: "#F5C842" });
  return histogram(bars, { zone, markers: mk, xmin: -36, xmax: 36, tickEvery: 12 })
    + `<div class="legend"><span><i style="background:${VOLT}"></i>${esc(homeName)} cubre</span><span><i style="background:${BLUE}"></i>${esc(awayName)} cubre</span></div>`;
}
export function totalChart(pt, line, mu) {
  const bars = pt.map((p, t) => ({ x0: t - .5, x1: t + .5, p, label: t }));
  const zone = x => (x > line ? VOLT : x < line ? BLUE : "#aaa");
  const mk = [{ x: mu, label: `modelo ${f1(mu)}`, color: "#fff", dash: true }];
  if (line != null) mk.push({ x: line, label: `línea ${line}`, color: "#F5C842" });
  return histogram(bars, { zone, markers: mk, xmin: 14, xmax: 86, tickEvery: 10 })
    + `<div class="legend"><span><i style="background:${VOLT}"></i>Más (Over)</span><span><i style="background:${BLUE}"></i>Menos (Under)</span></div>`;
}

/** Distribución de una estadística de jugador con la línea marcada */
export function propChart(dist, line, side = "over") {
  const bars = densityBins(dist);
  const cut = line == null ? null : line;
  const zone = x => cut == null ? BLUE : ((x > cut) === (side === "over") ? VOLT : DIM);
  const hi = dist.pmf ? Math.min(bars.length - 1, Math.max(8, bars.findLastIndex(b => b.p > 0.002) + 2)) : null;
  const xmax = dist.pmf ? hi + .5 : undefined;
  const mk = [{ x: dist.mean, label: "media " + f1(dist.mean), color: "#fff", dash: true }];
  if (cut != null) mk.push({ x: cut, label: "línea " + cut, color: "#F5C842" });
  const every = dist.pmf ? (hi > 14 ? 5 : 1) : (dist.q[100] > 150 ? 50 : 25);
  return histogram(bars, { zone, markers: mk, xmin: dist.pmf ? -.5 : Math.max(0, bars[0].x0), xmax, tickEvery: every, h: 140 });
}

/** Últimos N partidos como barras con la línea de referencia */
export function lastGames(log, key, line) {
  const vals = log.map(g => g[key] ?? 0);
  if (!vals.length) return `<div class="empty sm">Sin partidos recientes.</div>`;
  const w = 340, h = 120, n = vals.length, bw = Math.min(26, (w - 20) / n - 6);
  const max = Math.max(...vals, line ?? 0, 1) * 1.15;
  const Y = v => h - 22 - v / max * (h - 40);
  let s = `<svg class="ch" viewBox="0 0 ${w} ${h}">`;
  vals.forEach((v, i) => {
    const x = 14 + i * ((w - 28) / n) + ((w - 28) / n - bw) / 2, hit = line != null && v > line;
    s += `<rect x="${x}" y="${Y(v)}" width="${bw}" height="${Math.max(h - 22 - Y(v), 1)}" rx="3" fill="${line == null ? BLUE : hit ? VOLT : DIM}"/>`;
    s += `<text x="${x + bw / 2}" y="${Y(v) - 4}" text-anchor="middle" style="fill:#EAF0F7;font-size:10px">${v % 1 ? f1(v) : v}</text>`;
    s += `<text x="${x + bw / 2}" y="${h - 8}" text-anchor="middle">${esc(log[i].opp || "")}</text>`;
  });
  if (line != null) s += `<line x1="8" x2="${w - 8}" y1="${Y(line)}" y2="${Y(line)}" stroke="#F5C842" stroke-width="1.4" stroke-dasharray="5 3"/><text x="${w - 8}" y="${Y(line) - 4}" text-anchor="end" style="fill:#F5C842">${line}</text>`;
  return s + "</svg>";
}

/** Barras horizontales etiquetadas (componentes del Confidence Score, contribuciones al margen) */
export function hbars(rows, { max = 100, color = BLUE, signed = false, fmt = v => f1(v, 0) } = {}) {
  return `<div class="bars">` + rows.map(r => {
    const v = r.value, c = r.color || color;
    const track = signed
      ? `<div class="track"><i style="left:50%;width:${Math.min(50, Math.abs(v) / max * 50)}%;${v < 0 ? "transform:translateX(-100%);" : ""}background:${v >= 0 ? VOLT : "#FF5C6C"}"></i><i style="left:50%;width:1px;background:var(--line)"></i></div>`
      : `<div class="track"><i style="left:0;width:${Math.max(0, Math.min(100, v / max * 100))}%;background:${c}"></i></div>`;
    return `<div class="b"><span title="${esc(r.help || "")}">${esc(r.label)}</span>${track}<span class="right num">${esc(r.text ?? fmt(v))}</span></div>`;
  }).join("") + `</div>`;
}

/** Diagrama de calibración (predicho vs. observado) */
export function calibration(points) {
  const w = 300, h = 220, P = 30;
  const X = v => P + v * (w - P - 10), Y = v => h - P - v * (h - P - 12);
  let s = `<svg class="ch" viewBox="0 0 ${w} ${h}"><line class="ax" x1="${P}" y1="${h - P}" x2="${w - 10}" y2="${h - P}"/><line class="ax" x1="${P}" y1="${h - P}" x2="${P}" y2="12"/>`;
  s += `<line x1="${X(0)}" y1="${Y(0)}" x2="${X(1)}" y2="${Y(1)}" stroke="#5E6B7C" stroke-dasharray="4 4"/>`;
  for (let t = 0; t <= 1; t += .25) s += `<text x="${X(t)}" y="${h - 12}" text-anchor="middle">${Math.round(t * 100)}%</text><text x="${P - 4}" y="${Y(t) + 3}" text-anchor="end">${Math.round(t * 100)}%</text>`;
  points.forEach(p => { s += `<circle cx="${X(p.x)}" cy="${Y(p.y)}" r="${Math.max(3, Math.min(9, Math.sqrt(p.n) / 3))}" fill="${VOLT}" fill-opacity=".85"/>`; });
  s += `<text x="${w / 2}" y="${h - 1}" text-anchor="middle">Probabilidad predicha</text></svg>`;
  return s;
}

/** Curva acumulada (unidades) */
export function line(values, { w = 320, h = 110 } = {}) {
  if (values.length < 2) return "";
  const mn = Math.min(0, ...values), mx = Math.max(0, ...values), X = i => 8 + i / (values.length - 1) * (w - 16), Y = v => h - 10 - (v - mn) / (mx - mn || 1) * (h - 20);
  return `<svg class="ch" viewBox="0 0 ${w} ${h}"><line class="grid" x1="8" x2="${w - 8}" y1="${Y(0)}" y2="${Y(0)}"/><polyline fill="none" stroke="${VOLT}" stroke-width="2" points="${values.map((v, i) => `${X(i)},${Y(v)}`).join(" ")}"/></svg>`;
}

/** Barra de probabilidad local/visitante (modelo y mercado) */
export function winBar(pHome, pMkt, home, away) {
  const a = (1 - pHome) * 100, h = pHome * 100;
  const mk = pMkt != null ? `<div style="position:relative;height:0"><i style="position:absolute;left:${(1 - pMkt) * 100}%;top:-13px;width:2px;height:17px;background:#F5C842;border-radius:2px"></i></div>` : "";
  return `<div class="pbar"><i class="a" style="width:${a}%"></i><i class="h" style="width:${h}%"></i></div>${mk}
  <div class="plabels"><span><b>${esc(away)}</b> <span class="num">${a.toFixed(1)}%</span></span>${pMkt != null ? `<span class="yellow xs">▏mercado sin vig: ${esc(home)} ${(pMkt * 100).toFixed(1)}%</span>` : ""}<span><span class="num">${h.toFixed(1)}%</span> <b>${esc(home)}</b></span></div>`;
}
