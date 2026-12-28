// Marcadores en vivo: se leen directo desde tu teléfono del marcador público de ESPN (no esperan a la actualización
// automática del servidor). Si ESPN no responde, la app sigue mostrando los últimos datos publicados.
const URL_SB = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard";
const FIX = { LAR: "LA", WSH: "WAS", JAC: "JAX", OAK: "LV", SD: "LAC", STL: "LA" };    // ESPN → nflverse
const norm = t => FIX[t] || t;
const ORD = ["", "1er", "2do", "3er", "4to"];

const L = { info: {}, week: null, timer: null, games: [], listeners: new Set(), lastOk: 0 };

const key = gid => gid.split("_").slice(2).join("_");          // "2026_16_TB_ATL" → "TB_ATL" (visitante_local)

function parse(ev) {
  const c = ev.competitions?.[0]; if (!c) return null;
  const home = c.competitors.find(x => x.homeAway === "home"), away = c.competitors.find(x => x.homeAway === "away");
  const st = ev.status?.type || {}, period = ev.status?.period || 0;
  const state = st.state === "post" ? "post" : st.state === "in" ? "in" : "pre";
  let detail = "";
  if (state === "in") {
    detail = st.name === "STATUS_HALFTIME" ? "Medio tiempo" : st.name === "STATUS_END_PERIOD" ? `Fin del ${ORD[period] || ""} cuarto`
      : period > 4 ? `Tiempo extra · ${ev.status.displayClock}` : `${ORD[period]} cuarto · ${ev.status.displayClock}`;
  } else if (state === "post") detail = period > 4 ? "Final (T.E.)" : "Final";
  return { k: `${norm(away.team.abbreviation)}_${norm(home.team.abbreviation)}`, state, detail,
           away: state === "pre" ? null : +away.score, home: state === "pre" ? null : +home.score,
           poss: c.situation?.possession || null, redzone: !!c.situation?.isRedZone, date: ev.date };
}

export async function refresh() {
  if (!L.week) return;
  try {
    const r = await fetch(`${URL_SB}?week=${L.week.week}&seasontype=2&dates=${L.week.season}`, { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    const d = await r.json(), out = {};
    for (const ev of d.events || []) { const p = parse(ev); if (p) out[p.k] = p; }
    if (Object.keys(out).length) { L.info = out; L.lastOk = Date.now(); }
    L.listeners.forEach(f => f());
  } catch (e) { /* sin conexión o ESPN caído: se queda lo último */ }
}

// Intervalo de consulta: rápido cuando hay partidos en juego o por empezar; lento si no hay nada cerca.
function nextDelay() {
  const now = Date.now();
  const live = Object.values(L.info).some(x => x.state === "in");
  const soon = L.games.some(g => { const t = Date.parse(g.kickoff_utc + (String(g.kickoff_utc).endsWith("Z") ? "" : "Z")); return now > t - 20 * 60e3 && now < t + 4.5 * 3600e3 && info(g)?.state !== "post"; });
  return live || soon ? 20000 : 180000;
}
function loop() {
  clearTimeout(L.timer);
  if (document.hidden) return;
  refresh().finally(() => { L.timer = setTimeout(loop, nextDelay()); });
}
document.addEventListener("visibilitychange", () => { if (!document.hidden && L.week) loop(); });

export function start(season, week, games) {
  const same = L.week && L.week.season === season && L.week.week === week;
  L.week = { season, week }; L.games = games;
  if (!same) { L.info = {}; }
  clearTimeout(L.timer);
  return refresh().finally(() => { L.timer = setTimeout(loop, nextDelay()); });
}
export function onUpdate(f) { L.listeners.add(f); return () => L.listeners.delete(f); }
export const info = g => L.info[key(g.id)] || null;

// Estado efectivo de un partido: lo de ESPN manda; si no hay, lo publicado por el servidor.
export function state(g) {
  const x = info(g);
  if (x) return { state: x.state, detail: x.detail, away: x.away, home: x.home, poss: x.poss, redzone: x.redzone };
  return g.status === "finalizado" ? { state: "post", detail: "Final", away: g.away_score, home: g.home_score } : { state: "pre", detail: "", away: null, home: null };
}
export const isFinal = g => state(g).state === "post";
export const isLive = g => state(g).state === "in";

// ¿Acertó el modelo al ganador? (null si no hay resultado o fue empate)
export function modelHit(g) {
  const s = state(g); if (s.state !== "post" || s.home == null || s.home === s.away) return null;
  return (g.model.p_home >= 0.5) === (s.home > s.away);
}

// HTML del centro de la tarjeta: hora, marcador en vivo o final. Se vuelve a pintar solo con cada actualización.
export function scoreHTML(g, kickoffText) {
  const s = state(g);
  if (s.state === "pre") return `<b>${kickoffText}</b>`;
  const lead = s.away === s.home ? "" : s.away > s.home ? "a" : "h";
  const score = `<span class="num score"><i class="${lead === "a" ? "w" : ""}">${s.away}</i>–<i class="${lead === "h" ? "w" : ""}">${s.home}</i></span>`;
  if (s.state === "in") return `${score}<span class="livetag"><span class="pulse"></span>EN VIVO · ${s.detail}</span>`;
  return `${score}<span class="finaltag">${s.detail}</span>`;
}

// Repinta todos los marcadores visibles (tarjetas y encabezados) sin tocar el resto de la pantalla.
export function patch(root = document) {
  root.querySelectorAll("[data-live]").forEach(el => {
    const g = L.games.find(x => x.id === el.dataset.live) || (el._g);
    if (!g) return;
    el.innerHTML = scoreHTML(g, el.dataset.ko || "");
    const card = el.closest("[data-livecard]");
    card?.classList.toggle("is-live", isLive(g));
    card?.querySelectorAll("[data-onlypre]").forEach(x => { x.hidden = state(g).state !== "pre"; });
    const hit = el.closest("[data-livecard]")?.querySelector("[data-hit]");
    if (hit) { const m = modelHit(g); hit.innerHTML = m == null ? "" : m ? `<span class="chip green">✓ El modelo acertó al ganador</span>` : `<span class="chip red">✗ El modelo falló al ganador</span>`; }
  });
}
