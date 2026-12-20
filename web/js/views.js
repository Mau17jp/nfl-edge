// Vistas de la app (Inicio, Partido, Props, Picks, Parlay, Escenarios, Rendimiento, Guía).
import * as U from "./util.js";
import * as C from "./charts.js";
const { $, $$, esc, pct, f1, sgn, am, getJSON, store } = U;

// ======================================================================= helpers compartidos
const DISCLAIMER = `<div class="disclaimer"><b>Herramienta de análisis, no de apuestas automáticas.</b> No coloca apuestas por ti. Las probabilidades son estimaciones con error; ningún modelo garantiza ganancias. Juega solo con dinero que puedas perder.</div>`;
const ALL_STATS = ["pass_yds", "pass_att", "cmp", "pass_td", "int", "rush_yds", "rush_att", "rec", "rec_yds", "tgt", "any_td"];

export async function loadWeekGames(S) {
  if (S._games && S._gamesKey === S.weekKey) return S._games;
  const wk = await getJSON(`data/week_${S.weekKey}.json`);
  const games = await Promise.all(wk.games.map(g => getJSON(`data/games/${g.id}.json`).catch(() => null)));
  S._games = games.filter(Boolean); S._gamesKey = S.weekKey;
  return S._games;
}
function dayLabel(g) { return U.kickoff(g.kickoff_utc, { weekday: "long", day: "numeric", month: "short" }); }
function tierOrder(t) { return { "VALOR POSIBLE": 0, "VIGILAR": 1, "NO BET": 2, "EVITAR": 3 }[t] ?? 4; }
function qOf(dist, p) {   // cuantil de una dist (pmf o q)
  if (dist.q) return dist.q[Math.round(p * 100)];
  let c = 0; for (let k = 0; k < dist.pmf.length; k++) { c += dist.pmf[k]; if (c >= p) return k; } return dist.pmf.length - 1;
}
function wxText(w, roof) {
  if (roof === "dome" || roof === "closed") return "🏟 Techo cerrado";
  if (!w || w.temp == null) return "☁ Clima sin dato";
  const bits = [`${Math.round(w.temp)}°F`, `viento ${Math.round(w.wind ?? 0)} mph`];
  if ((w.precip ?? 0) >= 0.05) bits.push("lluvia/nieve");
  return "☁ " + bits.join(" · ") + (w.source === "pronóstico" ? "" : ` (${w.source})`);
}
const emptyState = (t, s = "") => `<div class="empty"><div style="font-size:34px">∅</div><b>${esc(t)}</b><div class="sm mt-s">${s}</div></div>`;
function section(title, right = "") { return `<div class="sec-title"><h2>${title}</h2><span class="sm mut">${right}</span></div>`; }
const fmtOdds = d => d == null ? "–" : am(U.dec2am(d));

// ======================================================================= INICIO
export async function home(S, el) {
  const wk = await getJSON(`data/week_${S.weekKey}.json`);
  const perf = await getJSON("data/performance.json").catch(() => null);
  const picks = (await getJSON("data/picks.json")).picks;
  const byDay = {};
  wk.games.forEach(g => (byDay[dayLabel(g)] ||= []).push(g));
  const top = picks.filter(p => p.tier === "VALOR POSIBLE" || p.tier === "VIGILAR").sort((a, b) => tierOrder(a.tier) - tierOrder(b.tier) || b.ev - a.ev).slice(0, 6);
  const alerts = [];
  wk.games.forEach(g => {
    (g.injuries_key || []).forEach(i => alerts.push(`<b>${esc(i.name)}</b> (${esc(i.team)}, ${esc(i.pos)}): ${esc(i.status || "sin designación")} · prob. de jugar ${Math.round(i.p_active * 100)}%`));
    if (g.weather && g.weather.wind >= 18 && g.roof !== "dome") alerts.push(`Viento fuerte en <b>${esc(g.away)} @ ${esc(g.home)}</b>: ${Math.round(g.weather.wind)} mph`);
  });
  el.innerHTML = `
  <div class="hero"><h1>${S.index.weeks.find(w => `${w.season}_${w.week}` === S.weekKey)?.label || "Semana"} · ${wk.season}</h1>
    <div class="mut sm">Toca un partido para ver proyecciones, gráficas, argumentos y props. Todo se actualiza solo.</div></div>
  ${wk.prelim ? `<div class="note warn mb"><b>Semana preliminar.</b> Solo hay proyección de partido: aún no existen reportes de lesiones ni alineaciones, así que no se calculan props.</div>` : ""}
  <div class="note ${top.length ? "" : "good"} mb">${top.length
      ? `<b>${top.length} picks</b> con posible valor o para vigilar. Léelos junto con su <b>margen de error</b> y su <b>Confidence Score</b>.`
      : `<b>Sin picks con valor robusto.</b> Cuando el modelo no supera al mercado por más que su propio error, la respuesta correcta es <b>NO BET</b>. Eso es normal: en el backtest, el mercado igualó o superó al modelo.`}
    ${perf ? `<div class="xs mut mt-s">Backtest 2022-2026: error del margen — mercado ${f1(perf.backtest_partidos.margin.mae_market, 2)} · modelo+mercado ${f1(perf.backtest_partidos.margin.mae_model_final, 2)} · modelo solo ${f1(perf.backtest_partidos.margin.mae_model_pure, 2)} pts.</div>` : ""}</div>
  ${top.length ? section("Picks destacados", `<a href="#/picks" class="volt">ver todos →</a>`) + `<div class="card stack">${top.map(pickRow).join("")}</div>` : ""}
  ${alerts.length ? section("Alertas de la semana") + `<div class="card sm stack">${[...new Set(alerts)].slice(0, 8).map(a => `<div>⚠ ${a}</div>`).join("")}</div>` : ""}
  ${Object.entries(byDay).map(([d, gs]) => section(d.charAt(0).toUpperCase() + d.slice(1)) + `<div class="grid g2">${gs.map(gameCard).join("")}</div>`).join("")}
  ${section("Titulares recientes", "ESPN")}
  <div class="card sm stack" id="newsBox">cargando…</div>
  <div class="mt">${DISCLAIMER}</div>`;
  getJSON("data/news.json").then(n => {
    const items = (n.items || []).slice(0, 8);
    $("#newsBox", el).innerHTML = items.length ? items.map(i => `<div><a href="${esc(i.url)}" target="_blank" rel="noopener">${esc(i.title)}</a> <span class="xs dim">${i.teams.join(" ")}</span></div>`).join("") : `<span class="mut">Sin titulares (${esc(n.error || "feed no disponible")}).</span>`;
  }).catch(() => { $("#newsBox", el).textContent = "Sin titulares."; });
}

function pickRow(p) {
  const label = p.market === "prop" ? `${esc(p.player)} · ${esc(p.side === "over" ? "Más de" : "Menos de")} ${p.line} ${esc(p.stat_label)}` : esc(p.selection);
  return `<a class="row" href="#/game/${p.game_id}" style="padding:8px 0"><span class="tl ${p.semaforo.color}"></span><div class="sp"><div style="font-weight:650">${label}</div><div class="xs mut">${esc(p.matchup)} · prob ${pct(p.p_model)} · EV ${sgn(p.ev * 100)}% · conf ${Math.round(p.confidence)}</div></div>${U.tierHTML(p.tier)}</a>`;
}

function gameCard(g) {
  const m = g.model, mk = g.market, fin = g.status === "finalizado";
  const diff = mk.spread_home != null ? (m.mu_margin - (-mk.spread_home)) : null;
  const sp = mk.spread_home != null ? `${g.home} ${sgn(mk.spread_home, 1).replace("+0.0", "PK")}` : "sin línea";
  return `<a class="gcard" href="#/game/${g.id}">
    <div class="teams">
      <div class="team">${U.teamBadge(g.away)}<div><div class="tname">${esc(g.away)}</div><div class="tsub">Visitante</div></div></div>
      <div class="mid">${fin ? `<span class="final num">${g.away_score}–${g.home_score}</span><span>Final</span>` : `<b>${esc(U.kickoff(g.kickoff_utc, { weekday: "short", hour: "numeric", minute: "2-digit" }))}</b><span>${sp}${mk.total ? ` · O/U ${mk.total}` : ""}</span>`}</div>
      <div class="team r">${U.teamBadge(g.home)}<div><div class="tname">${esc(g.home)}</div><div class="tsub">Local</div></div></div>
    </div>
    ${C.winBar(m.p_home, mk.p_home_novig, g.home, g.away)}
    <div class="gmeta">
      <span class="chip">Modelo: ${esc(g.home)} ${sgn(m.mu_margin)} · total ${f1(m.mu_total)}</span>
      ${diff != null ? `<span class="chip ${Math.abs(diff) >= 3 ? "orange" : ""}">vs mercado ${sgn(diff)}</span>` : ""}
      <span class="chip">${esc(wxText(g.weather, g.roof))}</span>
      ${U.confHTML(g.confidence)}
      ${fin ? "" : U.tierHTML(g.best_tier)}
      ${(g.injuries_key || []).length ? `<span class="chip orange">⚠ ${g.injuries_key.length} baja(s) clave</span>` : ""}
    </div></a>`;
}

// ======================================================================= PARTIDO
export async function game(S, el, gid) {
  const g = await getJSON(`data/games/${gid}.json`);
  const tab = S.gameTab || "resumen";
  el.innerHTML = `
  <div class="row mt-s"><a href="#/" class="btn sm ghost">← Semana</a><div class="sp"></div><span class="chip">${esc(U.kickoff(g.kickoff_utc, { weekday: "long", day: "numeric", month: "long", hour: "numeric", minute: "2-digit" }))}</span></div>
  <div class="card mt-s"><div class="teams" style="display:grid;grid-template-columns:1fr auto 1fr;gap:8px;align-items:center">
    <div class="team">${U.teamBadge(g.away, 46)}<div><div class="tname" style="font-size:20px">${esc(g.away)}</div><div class="tsub">${esc(g.context.away_qb || "")}</div></div></div>
    <div class="mid">${g.status === "finalizado" ? `<span class="final num">${g.away_score}–${g.home_score}</span><span>Final</span>` : "<b>@</b>"}</div>
    <div class="team r">${U.teamBadge(g.home, 46)}<div><div class="tname" style="font-size:20px">${esc(g.home)}</div><div class="tsub">${esc(g.context.home_qb || "")}</div></div></div></div>
    <div class="gmeta"><span class="chip">${esc(g.venue.stadium || "")}</span><span class="chip">${esc(wxText(g.weather, g.venue.roof === "dome" || g.venue.roof_prob_closed >= .99 ? "dome" : g.venue.roof))}</span>
      ${g.context.div ? `<span class="chip">Divisional</span>` : ""}${g.context.primetime ? `<span class="chip">Estelar</span>` : ""}<span class="chip">Descanso ${g.context.away_rest ?? "?"} / ${g.context.home_rest ?? "?"} d</span></div></div>
  <div class="mt"><div class="seg" id="gtabs">${[["resumen", "Resumen"], ["mercados", "Mercados"], ["jugadores", "Jugadores"], ["analisis", "Análisis"], ["escenarios", "Escenarios"]].map(([k, l]) => `<button data-t="${k}" class="${tab === k ? "on" : ""}">${l}</button>`).join("")}</div></div>
  <div id="gbody" class="mt"></div>`;
  $("#gtabs", el).onclick = e => { const b = e.target.closest("button"); if (!b) return; S.gameTab = b.dataset.t; $$("#gtabs button", el).forEach(x => x.classList.toggle("on", x === b)); renderTab(); };
  const renderTab = () => ({ resumen: tabResumen, mercados: tabMercados, jugadores: tabJugadores, analisis: tabAnalisis, escenarios: tabEscenarios }[S.gameTab || "resumen"])(S, $("#gbody", el), g);
  renderTab();
}

function tabResumen(S, el, g) {
  const m = g.model, mk = g.market, hl = mk.spread_home;
  const [pw, pl, pt] = U.mlProbs(m.margin_pmf);
  const covers = hl != null ? U.spreadProbs(m.margin_pmf, hl) : null;
  const tot = mk.total != null ? U.totalProbs(m.total_pmf, mk.total) : null;
  const conf = g.confidence;
  el.innerHTML = `
  <div class="card">${C.winBar(m.p_home, mk.p_home_novig, g.home, g.away)}
    <div class="kpis mt">
      <div class="kpi"><div class="v">${f1(m.pts_away, 0)}–${f1(m.pts_home, 0)}</div><div class="l">Marcador medio (${esc(g.away)}–${esc(g.home)})</div></div>
      <div class="kpi"><div class="v">${esc(g.home)} ${sgn(m.mu_margin)}</div><div class="l">Margen esperado${hl != null ? ` · mercado ${sgn(-hl)}` : ""}</div></div>
      <div class="kpi"><div class="v">${f1(m.mu_total)}</div><div class="l">Total esperado${mk.total != null ? ` · mercado ${mk.total}` : ""}</div></div>
      <div class="kpi"><div class="v">${pct(m.p_home)}</div><div class="l">Prob. gana ${esc(g.home)} (empate ${pct(m.p_tie, 1)})</div></div>
      ${covers ? `<div class="kpi"><div class="v">${pct(covers[0])}</div><div class="l">${esc(g.home)} cubre ${sgn(hl)} (push ${pct(covers[2])})</div></div>` : ""}
      ${tot ? `<div class="kpi"><div class="v">${pct(tot[0])}</div><div class="l">Over ${mk.total} (push ${pct(tot[2])})</div></div>` : ""}
    </div>
    <div class="xs dim mt-s">Fuente de las líneas: ${esc(mk.source)}. Simulación Monte Carlo (${S.meta.n_sims.toLocaleString("es")} corridas), con puntos coherentes con jugadores.</div></div>
  ${section("Distribución del margen", `positivo = gana ${esc(g.home)}`)}<div class="card">${C.marginChart(m.margin_pmf, hl, m.mu_margin, g.home, g.away)}</div>
  ${section("Distribución del total de puntos")}<div class="card">${C.totalChart(m.total_pmf, mk.total, m.mu_total)}</div>
  ${section("Marcadores más probables")}<div class="card"><div class="row wrap">${(m.top_scores || []).map(s => `<span class="chip num">${esc(g.away)} ${s.away} – ${s.home} ${esc(g.home)} · ${pct(s.p)}</span>`).join("")}</div>
    <div class="xs dim mt-s">Ningún marcador exacto supera ~2-3% de probabilidad: la dispersión del fútbol americano es grande.</div></div>
  ${section("Confidence Score", "independiente de la probabilidad")}
  <div class="card"><div class="row"><div class="kpi" style="min-width:110px"><div class="v">${Math.round(conf.score)}</div><div class="l">${esc(conf.nivel)}</div></div>
    <div class="sm mut sp">Mide qué tan <b>fiable</b> es la estimación (muestra, lesiones, volatilidad, desempeño en backtest, frescura), no qué tan probable es el resultado.</div></div>
    ${conf.tope ? `<div class="note warn mt-s">${esc(conf.tope)}</div>` : ""}
    <div class="mt">${C.hbars(conf.detalle.map(d => ({ label: d.clave.replace("_", " "), value: d.valor, help: d.ayuda, text: Math.round(d.valor) + " · peso " + Math.round(d.peso * 100) + "%" })))}</div></div>
  ${(g.injuries_key || []).length ? section("Bajas e incertidumbre clave") + `<div class="card sm stack">${g.injuries_key.map(i => `<div class="row"><span class="badge">${esc(i.team)}</span><div class="sp"><b>${esc(i.name)}</b> <span class="mut">${esc(i.pos)} · ${esc(i.status || "sin designación")}</span></div><span class="num">${Math.round(i.p_active * 100)}% juega</span></div>`).join("")}</div>` : ""}
  ${g.prelim ? `<div class="note warn mt">Partido de semana preliminar: sin props ni reporte de lesiones todavía.</div>` : ""}`;
}

// ---------------------------------------------------------------------- mercados
function marketRows(g) {
  const rows = [];
  const M = g.markets;
  const push = (grp, name, pk, key, extra = {}) => rows.push({ grp, name, pk, key, ...extra });
  if (M.moneyline) { push("Moneyline", `${g.home} gana`, M.moneyline.home, "ml-h", { side: "home", market: "moneyline" }); push("Moneyline", `${g.away} gana`, M.moneyline.away, "ml-a", { side: "away", market: "moneyline" }); }
  if (M.spread) { push("Spread", `${g.home} ${sgn(M.spread.home_line)}`, M.spread.home, "sp-h", { side: "home", market: "spread", line: M.spread.home_line }); push("Spread", `${g.away} ${sgn(-M.spread.home_line)}`, M.spread.away, "sp-a", { side: "away", market: "spread", line: -M.spread.home_line }); }
  if (M.total) { push("Total", `Más de ${M.total.line}`, M.total.over, "to-o", { side: "over", market: "total", line: M.total.line }); push("Total", `Menos de ${M.total.line}`, M.total.under, "to-u", { side: "under", market: "total", line: M.total.line }); }
  return rows;
}
function tabMercados(S, el, g) {
  const rows = marketRows(g);
  if (!rows.length) { el.innerHTML = emptyState("Sin líneas de mercado para este partido", "Aún no hay línea publicada."); return; }
  el.innerHTML = `<div class="note mb">Probabilidades del modelo con <b>push</b> incluido (números clave 3, 6, 7, 10, 14). “Prob. mercado” es la implícita <b>sin vig</b> (método de potencia). El EV usa las cuotas de la línea de consenso de nflverse; edítalas abajo si tu casa ofrece otras.</div>
  <div class="card"><div class="tscroll"><table class="tbl"><thead><tr><th>Pick</th><th>Cuota</th><th class="r">Prob. modelo</th><th class="r">Prob. mercado</th><th class="r">Edge</th><th class="r">EV</th><th class="r">Cuota justa</th><th>Confianza</th><th></th><th></th></tr></thead><tbody>
  ${rows.map((r, i) => { const p = r.pk; return `<tr class="click" data-i="${i}"><td><b>${esc(r.name)}</b><div class="xs mut">${r.grp}${p.p_push > 0.001 ? ` · push ${pct(p.p_push)}` : ""}</div></td><td class="num">${am(p.odds_american)}</td><td class="r num"><b>${pct(p.p_win)}</b></td><td class="r num mut">${pct(p.p_market_novig)}</td><td class="r num ${p.edge > 0 ? "green" : "red"}">${sgn(p.edge * 100)}%</td><td class="r num ${p.ev > 0 ? "green" : "red"}">${sgn(p.ev * 100)}%</td><td class="r num mut">${am(p.fair_american)}</td><td>${U.confHTML(g.confidence.score)}</td><td>${U.lightHTML(p.p_win)}</td><td>${U.tierHTML(p.tier)}</td></tr>`; }).join("")}
  </tbody></table></div><div class="xs dim mt-s">Toca una fila para ver el razonamiento y agregarla al analizador de parlays.</div></div>
  <div class="card mt"><h3>Compara con tu propia línea</h3><div class="xs mut mb">Escribe la línea y cuota que ves en tu casa de apuestas; se recalcula con la distribución completa del modelo.</div>
  <div class="grid g3"><div><label class="f">Handicap del local (ej. -3.5)</label><input id="uSp" type="number" step="0.5" value="${g.market.spread_home ?? ""}"></div><div><label class="f">Total (ej. 47.5)</label><input id="uTo" type="number" step="0.5" value="${g.market.total ?? ""}"></div><div><label class="f">Cuota (americana o decimal)</label><input id="uOd" type="text" value="-110"></div></div>
  <div id="uOut" class="res mt"></div></div>`;
  $$("tbody tr", el).forEach(tr => tr.onclick = () => marketSheet(S, g, rows[+tr.dataset.i]));
  const calc = () => {
    const d = U.parseOdds($("#uOd", el).value) || 1.909, sp = parseFloat($("#uSp", el).value), to = parseFloat($("#uTo", el).value), out = [];
    const cell = (t, p, pp) => { const ev = U.evOf(p, d, pp); return `<div class="c"><span class="xs mut">${esc(t)}</span><b>${pct(p)}</b><span class="xs ${ev > 0 ? "green" : "red"}">EV ${sgn(ev * 100)}%${pp > 0.001 ? " · push " + pct(pp) : ""}</span></div>`; };
    if (!isNaN(sp)) { const [a, b, p] = U.spreadProbs(g.model.margin_pmf, sp); out.push(cell(`${g.home} ${sgn(sp)}`, a, p), cell(`${g.away} ${sgn(-sp)}`, b, p)); }
    if (!isNaN(to)) { const [o, u, p] = U.totalProbs(g.model.total_pmf, to); out.push(cell(`Más de ${to}`, o, p), cell(`Menos de ${to}`, u, p)); }
    $("#uOut", el).innerHTML = out.join("");
  };
  ["uSp", "uTo", "uOd"].forEach(id => $("#" + id, el).oninput = calc); calc();
}
function marketSheet(S, g, r) {
  const p = r.pk;
  U.sheet(`<h2>${esc(r.name)}</h2><div class="sm mut">${esc(g.away)} @ ${esc(g.home)} · ${r.grp}</div>
  <div class="kpis mt"><div class="kpi"><div class="v">${pct(p.p_win)}</div><div class="l">Prob. modelo ${U.lightHTML(p.p_win)}</div></div><div class="kpi"><div class="v">${pct(p.p_market_novig)}</div><div class="l">Prob. mercado sin vig</div></div><div class="kpi"><div class="v">${sgn(p.ev * 100)}%</div><div class="l">EV por unidad</div></div><div class="kpi"><div class="v">${pct(p.p_breakeven)}</div><div class="l">Prob. de equilibrio</div></div></div>
  <div class="mt">${U.tierHTML(p.tier)} <span class="sm mut">${esc(p.motivo)}</span></div>
  ${(p.alertas || []).map(a => `<div class="note warn mt-s">${esc(a)}</div>`).join("")}
  <div class="sm mut mt">Si el modelo estuviera equivocado por ±3 puntos de probabilidad, el EV pasaría a ${sgn(p.ev_lo * 100)}% (escenario pesimista).</div>
  <div class="mt row"><button class="btn primary" id="addLeg">＋ Agregar al parlay</button></div>`);
  $("#addLeg").onclick = () => { addLeg({ gid: g.id, matchup: `${g.away} @ ${g.home}`, type: r.market, side: r.side, line: r.line ?? null, odds: p.odds_decimal, label: r.name }); U.closeSheet(); };
}
export function addLeg(leg) {
  const legs = store.get("parlay", []);
  if (legs.some(l => l.gid === leg.gid && l.type === leg.type && l.side === leg.side && l.pid === leg.pid && l.stat === leg.stat && l.line === leg.line)) { U.toast("Ya está en tu parlay"); return; }
  legs.push(leg); store.set("parlay", legs); U.toast(`Agregado al parlay (${legs.length} selección${legs.length > 1 ? "es" : ""})`);
}

// ---------------------------------------------------------------------- jugadores
function tabJugadores(S, el, g) {
  if (!g.players.length) { el.innerHTML = emptyState("Sin proyecciones de jugadores", g.status === "finalizado" ? "El partido ya terminó." : "Se generan cuando salen el reporte de lesiones y la alineación."); return; }
  const st = S.pf || (S.pf = { team: "all", pos: "all", stat: "all" });
  const teams = [g.away, g.home];
  el.innerHTML = `<div class="row wrap"><div class="seg" id="pfTeam"><button data-v="all" class="${st.team === "all" ? "on" : ""}">Ambos</button>${teams.map(t => `<button data-v="${t}" class="${st.team === t ? "on" : ""}">${t}</button>`).join("")}</div>
    <div class="seg" id="pfPos">${["all", "QB", "RB", "WR", "TE"].map(p => `<button data-v="${p}" class="${st.pos === p ? "on" : ""}">${p === "all" ? "Todos" : p}</button>`).join("")}</div></div>
  <div class="xs dim mt-s">Proyección = media condicionada a que el jugador juegue (los sportsbooks anulan la apuesta si no juega). Las líneas de DraftKings ya vienen escritas: agrega el momio para ver el EV; se guarda en tu iPhone.</div>
  <div class="card mt" id="plist"></div>`;
  const draw = () => {
    const list = g.players.filter(p => Object.keys(p.dists).length && !p.backup && (st.team === "all" || p.team === st.team) && (st.pos === "all" || p.pos === st.pos))
      .sort((a, b) => (b.tgt_share + b.car_share + (b.pos === "QB" ? 1 : 0)) - (a.tgt_share + a.car_share + (a.pos === "QB" ? 1 : 0)));
    $("#plist", el).innerHTML = list.map(p => playerBlock(S, g, p)).join("") || emptyState("Sin jugadores con ese filtro");
    bindPlayerInputs(S, g, $("#plist", el));
  };
  $("#pfTeam", el).onclick = e => { const b = e.target.closest("button"); if (b) { st.team = b.dataset.v; $$("#pfTeam button", el).forEach(x => x.classList.toggle("on", x === b)); draw(); } };
  $("#pfPos", el).onclick = e => { const b = e.target.closest("button"); if (b) { st.pos = b.dataset.v; $$("#pfPos button", el).forEach(x => x.classList.toggle("on", x === b)); draw(); } };
  draw();
}
function availChip(p) {
  if (p.p_active >= 0.97 && !p.status) return "";
  const c = p.p_active < 0.5 ? "red" : "orange";
  return `<span class="chip ${c}" title="${esc(p.avail_src)}">${esc(p.status || "sin reporte")} · ${Math.round(p.p_active * 100)}% juega</span>`;
}
const MAIN_STAT = { QB: "pass_yds", RB: "rush_yds", WR: "rec_yds", TE: "rec_yds" };
function playerBlock(S, g, p) {
  const stats = Object.keys(p.dists), main = p.dists[MAIN_STAT[p.pos]] ? MAIN_STAT[p.pos] : stats[0];
  const opened = (S.openStats ||= {})[g.id + p.pid] || [main];
  return `<div class="pl" data-pid="${p.pid}"><div><span class="pos">${p.pos}</span><b>${esc(p.name)}</b> <span class="xs mut">${esc(p.team)}</span> ${availChip(p)}
    <div class="xs mut mt-s">${stats.map(s => `<button class="chip ${opened.includes(s) ? "volt" : ""}" style="margin:2px 4px 2px 0;cursor:pointer" data-chip="${s}">${U.STAT_SHORT[s]} ${s === "any_td" ? pct(p.dists[s].mean, 0) : f1(p.dists[s].mean, p.dists[s].mean < 10 ? 1 : 0)}</button>`).join("")}</div></div>
    <div class="right"><button class="btn sm" data-open="${p.pid}">Detalle</button></div>
    <div style="grid-column:1/-1">${stats.map(s => statLine(g, p, s, opened.includes(s))).join("")}</div></div>`;
}
// Línea publicada por la casa (DraftKings vía ESPN, o tu archivo). Los momios nunca vienen: los escribes tú.
const mktLine = (p, stat) => p.lines?.[stat]?.line ?? "";
function lineTag(p, stat) {
  const l = p.lines?.[stat];
  if (!l) return "";
  const moved = l.open != null && l.open !== l.line ? `<br>abrió ${l.open}` : "";
  return `<div class="xs volt">${l.book === "DraftKings" ? "DK" : esc(l.book)} ${l.line}${moved}</div>`;
}
// Guarda solo lo que escribiste tú: si la línea sigue siendo la de la casa y no hay momios, no se guarda nada.
function saveLine(key, v, p, stat) {
  const own = v.line && (v.over || v.under || String(v.line) !== String(mktLine(p, stat)));
  U.setUserLine(key, own ? v : null);
}
function statLine(g, p, stat, open = true) {
  const key = U.lineKey(g.id, p.pid, stat), v = U.userLines()[key] || {};
  const d = p.dists[stat];
  return `<div class="row wrap" ${open ? "" : "hidden"} style="margin-top:6px;gap:8px" data-key="${key}" data-stat="${stat}" data-pid="${p.pid}">
    <div style="width:104px" class="sm"><b>${U.STAT_SHORT[stat]}</b><div class="xs mut">${qOf(d, .1)}–${qOf(d, .9)} (80%)</div>${lineTag(p, stat)}</div>
    <div class="lineinput"><input type="number" step="0.5" inputmode="decimal" placeholder="línea" data-f="line" value="${v.line ?? mktLine(p, stat)}" aria-label="Línea ${U.STAT[stat]}"><input type="text" inputmode="decimal" placeholder="Momio Más" data-f="over" value="${v.over ?? ""}"><input type="text" inputmode="decimal" placeholder="Momio Menos" data-f="under" value="${v.under ?? ""}"></div>
    <div class="sp res" data-out></div></div>`;
}
function calcStat(S, g, p, stat, v) {
  const d = p.dists[stat], line = parseFloat(v.line);
  if (isNaN(line)) return null;
  const conf = p.conf[stat]?.score ?? 50, out = [];
  const od = { over: U.parseOdds(v.over || "-110"), under: U.parseOdds(v.under || "-110") };
  let pnv = null;
  if (v.over && v.under && od.over && od.under) pnv = U.twoWayNoVig(od.over, od.under)[0];
  for (const side of ["over", "under"]) if (od[side]) out.push({ side, ...U.evaluateProp(d, stat, line, side, od[side], conf, S.meta, side === "over" ? pnv : (pnv == null ? null : 1 - pnv), p.anchor?.[stat] ?? null) });
  return { out, line, conf };
}
function renderCalc(S, g, p, stat, v, target) {
  const r = calcStat(S, g, p, stat, v);
  if (!r) { target.innerHTML = ""; return; }
  target.innerHTML = r.out.map(o => `<div class="c" data-side="${o.side}"><span class="xs mut">${o.side === "over" ? "Más" : "Menos"} ${r.line}</span><b>${pct(o.p)} ${U.lightHTML(o.p)}</b>${v[o.side] ? `<span class="xs ${o.ev > 0 ? "green" : "red"}">EV ${sgn(o.ev * 100)}%</span><div>${U.tierHTML(o.tier)}</div>` : `<span class="xs dim">escribe el momio</span>`}</div>`).join("");
}
function bindPlayerInputs(S, g, root) {
  const pmap = Object.fromEntries(g.players.map(p => [p.pid, p]));
  $$("[data-key]", root).forEach(row => {
    const out = $("[data-out]", row), p = pmap[row.dataset.pid], stat = row.dataset.stat, key = row.dataset.key;
    const read = () => Object.fromEntries($$("input", row).map(i => [i.dataset.f, i.value]));
    renderCalc(S, g, p, stat, read(), out);
    $$("input", row).forEach(i => i.oninput = () => { const v = read(); saveLine(key, v, p, stat); renderCalc(S, g, p, stat, v, out); });
    out.onclick = e => { const c = e.target.closest("[data-side]"); if (c) propSheet(S, g, p, stat, c.dataset.side); };
  });
  $$("[data-chip]", root).forEach(b => b.onclick = () => {
    const blk = b.closest(".pl"), stat = b.dataset.chip, row = blk.querySelector(`[data-stat="${stat}"]`);
    row.hidden = !row.hidden; b.classList.toggle("volt", !row.hidden);
    S.openStats[g.id + blk.dataset.pid] = $$("[data-key]", blk).filter(r => !r.hidden).map(r => r.dataset.stat);
  });
  $$("[data-open]", root).forEach(b => b.onclick = () => propSheet(S, g, pmap[b.dataset.open], Object.keys(pmap[b.dataset.open].dists)[0]));
}
export function propSheet(S, g, p, stat, side = "over") {
  const key = U.lineKey(g.id, p.pid, stat), v = U.userLines()[key] || {}, line = parseFloat(v.line ?? mktLine(p, stat));
  const hasOdds = !!v[side];
  const d = p.dists[stat], cf = p.conf[stat], log = p.log.filter(l => l[stat] != null);
  const stats = Object.keys(p.dists);
  const hits = !isNaN(line) ? log.filter(l => l[stat] > line).length : null;
  const odds = U.parseOdds(side === "over" ? (v.over || "-110") : (v.under || "-110"));
  const ev = !isNaN(line) ? U.evaluateProp(d, stat, line, side, odds, cf?.score ?? 50, S.meta, null, p.anchor?.[stat] ?? null) : null;
  U.sheet(`<div class="row"><div class="sp"><span class="pos">${p.pos}</span><b style="font-size:18px">${esc(p.name)}</b><div class="sm mut">${esc(p.team)} · ${esc(g.away)} @ ${esc(g.home)}</div></div>${availChip(p)}</div>
  <div class="seg mt" id="pStat">${stats.map(s => `<button data-s="${s}" class="${s === stat ? "on" : ""}">${U.STAT_SHORT[s]}</button>`).join("")}</div>
  <div class="kpis mt"><div class="kpi"><div class="v">${stat === "any_td" ? pct(d.mean, 0) : f1(d.mean)}</div><div class="l">Proyección (media si juega)</div></div><div class="kpi"><div class="v">${qOf(d, .1)}–${qOf(d, .9)}</div><div class="l">Rango 80%</div></div><div class="kpi"><div class="v">${cf ? Math.round(cf.score) : "–"}</div><div class="l">Confidence · ${esc(cf?.nivel || "")}</div></div></div>
  <div class="mt"><label class="f">Línea y momios</label><div class="lineinput"><input id="shLine" type="number" step="0.5" inputmode="decimal" placeholder="línea" value="${isNaN(line) ? "" : line}"><input id="shOver" type="text" inputmode="decimal" placeholder="Momio Más" value="${esc(v.over ?? "")}"><input id="shUnder" type="text" inputmode="decimal" placeholder="Momio Menos" value="${esc(v.under ?? "")}"></div>${lineTag(p, stat)}</div>
  <div class="seg mt-s" id="shSide">${[["over", "Más"], ["under", "Menos"]].map(([k, l]) => `<button data-s="${k}" class="${side === k ? "on" : ""}">${l}</button>`).join("")}</div>
  <div id="shChart" class="mt">${C.propChart(d, isNaN(line) ? null : line, side)}</div>
  ${ev ? `<div class="res mt"><div class="c"><span class="xs mut">${side === "over" ? "Más" : "Menos"} ${line}</span><b>${pct(ev.p)} ${U.lightHTML(ev.p)}</b></div><div class="c"><span class="xs mut">EV</span>${hasOdds ? `<b class="${ev.ev > 0 ? "green" : "red"}">${sgn(ev.ev * 100)}%</b>` : `<b class="dim">–</b><span class="xs dim">escribe el momio</span>`}</div><div class="c"><span class="xs mut">Pesimista (±${pct(ev.margin, 0)} media)</span><b>${pct(ev.pLo)}</b></div>${hasOdds ? `<div class="c">${U.tierHTML(ev.tier)}</div>` : ""}</div>${hasOdds ? ev.alerts.map(a => `<div class="note warn mt-s">${esc(a)}</div>`).join("") : ""}
  ${ev.anchored ? `<div class="xs mut mt-s">Probabilidad moderada con la línea de mercado (${p.anchor[stat]}). El modelo sin moderar decía ${pct(ev.pRaw)}; en partidos pasados eso exageraba.</div>` : ""}
  <div class="row mt-s"><button class="btn primary sm" id="shLeg">＋ Agregar al parlay</button></div>` : ""}
  ${section(`Últimos ${log.length} partidos`, !isNaN(line) && hits != null ? `${hits}/${log.length} superaron ${line}` : "")}
  <div>${C.lastGames(log, stat, isNaN(line) ? null : line)}</div>
  ${section("Por qué este Confidence Score")}
  ${cf ? C.hbars(Object.entries(cf.c).map(([k, val]) => ({ label: k.replace("_", " "), value: (val ?? .4) * 100, help: S.meta.component_help[k], text: val == null ? "n/d" : Math.round(val * 100) })) ) + (cf.faltantes?.length ? `<div class="xs mut">Sin dato: ${cf.faltantes.join(", ")} (cuenta como 40).</div>` : "") : ""}
  <div class="xs dim mt">Disponibilidad: ${esc(p.avail_src)}. Uso: ${pct(p.tgt_share, 0)} de los targets · ${pct(p.car_share, 0)} de los acarreos. Partidos efectivos de historial: ${f1(p.g_eff)}.</div>`);
  $$("#pStat button").forEach(b => b.onclick = () => propSheet(S, g, p, b.dataset.s, side));
  ["#shLine", "#shOver", "#shUnder"].forEach(sel => $(sel)?.addEventListener("change", () => {
    saveLine(key, { line: $("#shLine").value, over: $("#shOver").value, under: $("#shUnder").value }, p, stat); propSheet(S, g, p, stat, side); }));
  $$("#shSide button").forEach(b => b.onclick = () => propSheet(S, g, p, stat, b.dataset.s));
  $("#shLeg")?.addEventListener("click", () => { addLeg({ gid: g.id, matchup: `${g.away} @ ${g.home}`, type: "prop", pid: p.pid, stat, side, line, odds, label: `${p.name} ${side === "over" ? "Más" : "Menos"} ${line} ${U.STAT_SHORT[stat]}` }); U.closeSheet(); });
}

// ---------------------------------------------------------------------- análisis
function tabAnalisis(S, el, g) {
  const ex = g.explain;
  const tr = t => { const T = g.trends[t]; return `<div class="card"><div class="row"><b>${U.teamBadge(t, 28)} ${esc(t)}</b><span class="sp"></span><span class="chip">ATS ${T.ats[0]}-${T.ats[1]}</span><span class="chip">O/U ${T.ou[0]}-${T.ou[1]}</span></div>
    <div class="tscroll"><table class="tbl"><thead><tr><th>Sem</th><th>Rival</th><th>Resultado</th><th>Línea</th><th>ATS</th><th>O/U</th></tr></thead><tbody>${T.games.map(x => `<tr><td>${x.week}</td><td>${x.home ? "vs" : "@"} ${esc(x.opp)}</td><td class="num">${x.pts}–${x.opp_pts}</td><td class="num">${x.line != null ? sgn(x.line) : "–"} / ${x.total ?? "–"}</td><td><span class="ats ${x.ats}">${x.ats ?? "–"}</span></td><td><span class="ats ${x.ou}">${x.ou ?? "–"}</span></td></tr>`).join("")}</tbody></table></div></div>`; };
  const mt = g.matchup;
  const vp = t => { const v = g.vs_position[t] || {}; const rows = [["QB", "Yardas por pase"], ["RB", "Yardas por tierra"], ["RB_rec", "Yds recepción a RB"], ["WR", "Yds recepción a WR"], ["TE", "Yds recepción a TE"]]; return rows.filter(([k]) => v[k]).map(([k, l]) => `<tr><td>${l}</td><td class="num r">${f1(v[k].allowed, 0)}</td><td class="num r mut">${f1(v[k].league, 0)}</td><td class="r"><span class="chip ${v[k].rank <= 8 ? "green" : v[k].rank >= 25 ? "red" : ""}">#${v[k].rank}</span></td></tr>`).join(""); };
  el.innerHTML = `
  ${section("Argumentos estadísticos")}
  <div class="card">${g.arguments.map(a => `<div class="arg"><span class="ic ${a.tipo}">${a.tipo === "pro" ? "+" : a.tipo === "contra" ? "!" : "i"}</span><div><b>${esc(a.titulo)}</b><div class="sm mut">${esc(a.texto)}</div></div></div>`).join("") || emptyState("Sin argumentos")}</div>
  ${section("Qué mueve el margen", `puntos a favor de ${esc(g.home)}`)}<div class="card">${C.hbars(ex.margin.map(e => ({ label: e.label, value: e.pts, text: sgn(e.pts) })), { signed: true, max: Math.max(2, ...ex.margin.map(e => Math.abs(e.pts))) })}<div class="xs dim">Contribución de cada variable al margen del modelo <u>independiente</u> (antes de combinarlo con el mercado). Suma + constante = ${sgn(g.model.pure_margin)}.</div></div>
  ${section("Qué mueve el total", "puntos")}<div class="card">${C.hbars(ex.total.slice().sort((a, b) => Math.abs(b.pts) - Math.abs(a.pts)).slice(0, 8).map(e => ({ label: e.label, value: e.pts, text: sgn(e.pts) })), { signed: true, max: Math.max(2, ...ex.total.map(e => Math.abs(e.pts))) })}</div>
  ${section("Matchup ataque vs. defensa", "ranking entre 32 · 1 = mejor")}
  <div class="card"><div class="tscroll"><table class="tbl"><thead><tr><th>Métrica</th><th class="r">${esc(g.home)} ataque</th><th class="r">${esc(g.away)} defensa</th><th class="r">${esc(g.away)} ataque</th><th class="r">${esc(g.home)} defensa</th></tr></thead><tbody>
  ${mt.map(m => `<tr><td>${esc(m.label)}</td><td class="r num">#${m.home_off_rank ?? "–"}</td><td class="r num">#${m.away_def_rank ?? "–"}</td><td class="r num">#${m.away_off_rank ?? "–"}</td><td class="r num">#${m.home_def_rank ?? "–"}</td></tr>`).join("")}</tbody></table></div>
  <div class="xs dim mt-s">Ratings ajustados por rival, con más peso a partidos recientes. No incluye métricas pagas (PFF: pass-block/run-block win rate, blitz, presión) — no existen en fuentes gratuitas.</div></div>
  ${section("Lo que concede cada defensa por posición", "últimos 8 partidos, yardas/partido")}
  <div class="grid g2"><div class="card"><h3>${esc(g.away)} (defensa) → ataque de ${esc(g.home)}</h3><table class="tbl"><thead><tr><th></th><th class="r">Concede</th><th class="r">Liga</th><th class="r">Rank</th></tr></thead><tbody>${vp(g.away)}</tbody></table></div>
  <div class="card"><h3>${esc(g.home)} (defensa) → ataque de ${esc(g.away)}</h3><table class="tbl"><thead><tr><th></th><th class="r">Concede</th><th class="r">Liga</th><th class="r">Rank</th></tr></thead><tbody>${vp(g.home)}</tbody></table></div></div>
  <div class="xs dim mt-s">Rank 1 = la defensa que MÁS concede (la más débil).</div>
  ${section("Tendencias recientes", "G/P = cubrió / no cubrió · O/U = más / menos")}<div class="grid g2">${tr(g.away)}${tr(g.home)}</div>
  ${section("Titulares")}<div class="card sm stack">${(g.news || []).map(n => `<div><a href="${esc(n.url)}" target="_blank" rel="noopener">${esc(n.title)}</a> <span class="xs dim">${n.teams.join(" ")}</span></div>`).join("") || `<span class="mut">Sin titulares recientes para estos equipos.</span>`}</div>
  <div class="xs dim mt">Árbitro: ${esc(g.context.referee || "n/d")} · Coaches: ${esc(g.context.away_coach || "?")} / ${esc(g.context.home_coach || "?")}. Datos al ${esc(S.meta.generated_utc.slice(0, 16).replace("T", " "))} UTC.</div>`;
}

// ---------------------------------------------------------------------- escenarios
function tabEscenarios(S, el, g) { scenarioPanel(S, el, g); }
function scenarioPanel(S, el, g) {
  const m = g.model, mk = g.market;
  const sc = g.scenarios || [];
  el.innerHTML = `
  <div class="note mb"><b>Cómo leer esto.</b> Los escenarios de jugador <u>solo redistribuyen volumen</u> (targets, acarreos) entre compañeros. No hay datos gratuitos para validar cuánto cambia el marcador esperado cuando falta un jugador; por eso el ajuste del marcador es <b>tuyo</b>: usa los controles de abajo.</div>
  <div class="card"><h3>Tu ajuste manual del partido</h3>
    <div class="grid g2 mt-s"><div><label class="f">Ajuste al margen (puntos para ${esc(g.home)}): <b id="dmL">0</b></label><input type="range" id="dm" min="-10" max="10" step="0.5" value="0" style="width:100%"></div>
    <div><label class="f">Ajuste al total (puntos): <b id="dtL">0</b></label><input type="range" id="dt" min="-10" max="10" step="0.5" value="0" style="width:100%"></div></div>
    <div class="grid g3 mt-s"><div><label class="f">Línea handicap del local</label><input id="sSp" type="number" step="0.5" value="${mk.spread_home ?? ""}"></div><div><label class="f">Línea total</label><input id="sTo" type="number" step="0.5" value="${mk.total ?? ""}"></div><div class="row" style="align-items:end"><button class="btn sm" id="sReset">Restablecer</button></div></div>
    <div class="res mt" id="sOut"></div><div id="sChart" class="mt"></div></div>
  ${section("Escenarios de jugador", "Δ de proyección de compañeros")}
  ${sc.length ? `<div class="stack" id="scList">${sc.map((s, i) => `<details class="acc"><summary><span><span class="pos">${s.pos}</span><b>${esc(s.name)}</b> <span class="xs mut">${esc(s.team)}</span> → <span class="${s.scenario === "fuera" ? "red" : "green"}">${s.scenario === "fuera" ? "NO juega" : "SÍ juega"}</span></span></summary><div>
    <table class="tbl"><thead><tr><th>Jugador</th><th>Estadística</th><th class="r">Base</th><th class="r">Escenario</th><th class="r">Cambio</th></tr></thead><tbody>${s.effects.map(e => { const ch = e.base > 0 ? (e.scenario - e.base) / e.base : null; return `<tr><td>${esc(e.name)} <span class="xs mut">${e.pos}</span></td><td>${U.STAT_SHORT[e.stat]}</td><td class="r num">${f1(e.base)}</td><td class="r num"><b>${f1(e.scenario)}</b></td><td class="r num ${ch > 0 ? "green" : "red"}">${ch == null ? "–" : sgn(ch * 100, 0) + "%"}</td></tr>`; }).join("")}</tbody></table></div></details>`).join("")}</div>` : emptyState("Sin escenarios", "Se generan para partidos pendientes de la semana actual.")}`;
  const calc = () => {
    const dm = +$("#dm", el).value, dt = +$("#dt", el).value; $("#dmL", el).textContent = sgn(dm); $("#dtL", el).textContent = sgn(dt);
    const pm = dm ? U.shiftPmf(m.margin_pmf, dm) : m.margin_pmf, pt = dt ? U.shiftPmf(m.total_pmf, dt) : m.total_pmf;
    const sp = parseFloat($("#sSp", el).value), to = parseFloat($("#sTo", el).value);
    const b0 = U.mlProbs(m.margin_pmf)[0], b1 = U.mlProbs(pm)[0];
    const cells = [`<div class="c"><span class="xs mut">Gana ${esc(g.home)}</span><b>${pct(b1)}</b><span class="xs mut">base ${pct(b0)}</span></div>`];
    if (!isNaN(sp)) { const a0 = U.spreadProbs(m.margin_pmf, sp), a1 = U.spreadProbs(pm, sp); cells.push(`<div class="c"><span class="xs mut">${esc(g.home)} cubre ${sgn(sp)}</span><b>${pct(a1[0])}</b><span class="xs mut">base ${pct(a0[0])} · push ${pct(a1[2])}</span></div>`); }
    if (!isNaN(to)) { const t0 = U.totalProbs(m.total_pmf, to), t1 = U.totalProbs(pt, to); cells.push(`<div class="c"><span class="xs mut">Over ${to}</span><b>${pct(t1[0])}</b><span class="xs mut">base ${pct(t0[0])} · push ${pct(t1[2])}</span></div>`); }
    $("#sOut", el).innerHTML = cells.join("");
    $("#sChart", el).innerHTML = C.marginChart(pm, isNaN(sp) ? null : sp, m.mu_margin + dm, g.home, g.away);
  };
  $$("input", el).forEach(i => i.oninput = calc); $("#sReset", el).onclick = () => { $("#dm", el).value = 0; $("#dt", el).value = 0; $("#sSp", el).value = mk.spread_home ?? ""; $("#sTo", el).value = mk.total ?? ""; calc(); };
  calc();
}
export async function simPage(S, el) {
  const games = (await loadWeekGames(S)).filter(g => g.status === "pendiente");
  if (!games.length) { el.innerHTML = emptyState("Sin partidos pendientes", "Aquí podrás ajustar escenarios cuando haya partidos por jugar."); return; }
  const id = S.simGame && games.some(g => g.id === S.simGame) ? S.simGame : games[0].id;
  el.innerHTML = `<div class="hero"><h1>Simulador de escenarios</h1><div class="mut sm">Elige un partido, ajusta tus supuestos y mira cómo cambian las probabilidades.</div></div>
  <select id="simSel">${games.map(g => `<option value="${g.id}" ${g.id === id ? "selected" : ""}>${g.away} @ ${g.home}</option>`).join("")}</select><div id="simBody" class="mt"></div>`;
  const draw = () => { S.simGame = $("#simSel", el).value; scenarioPanel(S, $("#simBody", el), games.find(g => g.id === S.simGame)); };
  $("#simSel", el).onchange = draw; draw();
}

// ======================================================================= PROPS (todos los partidos)
export async function props(S, el) {
  const games = (await loadWeekGames(S)).filter(g => g.players.length);
  if (!games.length) { el.innerHTML = `<div class="hero"><h1>Props de jugadores</h1></div>` + emptyState("Sin proyecciones de jugadores", "Se generan para los partidos pendientes de la semana actual."); return; }
  const st = S.pp || (S.pp = { stat: "rec_yds", game: "all", q: "" });
  const stats = ["rec_yds", "rec", "tgt", "rush_yds", "rush_att", "pass_yds", "pass_att", "cmp", "pass_td", "any_td"];
  el.innerHTML = `<div class="hero"><h1>Props de jugadores</h1><div class="mut sm">Las líneas de DraftKings vienen escritas; cámbialas si tu casa ofrece otra. Escribe el momio para ver el EV.</div></div>
  <div class="card"><div class="row wrap"><select id="ppStat" style="max-width:190px">${stats.map(s => `<option value="${s}" ${s === st.stat ? "selected" : ""}>${U.STAT[s]}</option>`).join("")}</select>
  <select id="ppGame" style="max-width:190px"><option value="all">Todos los partidos</option>${games.map(g => `<option value="${g.id}" ${g.id === st.game ? "selected" : ""}>${g.away} @ ${g.home}</option>`).join("")}</select>
  <input id="ppQ" type="search" placeholder="Buscar jugador…" value="${esc(st.q)}" style="max-width:200px"></div></div>
  <div class="card mt"><div class="tscroll"><table class="tbl" id="ppT"><thead><tr><th>Jugador</th><th>Línea</th><th>Momios</th><th>Más / Menos</th><th class="r">Proy.</th><th class="r">Rango 80%</th><th class="r">Juega</th><th>Conf.</th></tr></thead><tbody></tbody></table></div></div>`;
  const body = $("#ppT tbody", el);
  const draw = () => {
    const rows = [];
    games.filter(g => st.game === "all" || g.id === st.game).forEach(g => g.players.forEach(p => { if (p.dists[st.stat] && !p.backup && (!st.q || p.name.toLowerCase().includes(st.q.toLowerCase()))) rows.push({ g, p, d: p.dists[st.stat] }); }));
    rows.sort((a, b) => b.d.mean - a.d.mean);
    body.innerHTML = rows.slice(0, 120).map(({ g, p, d }, i) => {
      const key = U.lineKey(g.id, p.pid, st.stat), v = U.userLines()[key] || {};
      return `<tr data-i="${i}" data-key="${key}"><td class="click"><span class="pos">${p.pos}</span><b>${esc(p.name)}</b><div class="xs mut">${esc(p.team)} ${p.team === g.home ? "vs " + g.away : "@ " + g.home}</div></td>
      <td><input type="number" step="0.5" inputmode="decimal" data-f="line" value="${v.line ?? mktLine(p, st.stat)}" style="width:70px">${lineTag(p, st.stat)}</td>
      <td><input type="text" inputmode="decimal" data-f="over" placeholder="Más" value="${esc(v.over ?? "")}" style="width:66px;display:block"><input type="text" inputmode="decimal" data-f="under" placeholder="Menos" value="${esc(v.under ?? "")}" style="width:66px;display:block;margin-top:4px"></td>
      <td data-out><span class="xs dim">–</span></td>
      <td class="r num"><b>${st.stat === "any_td" ? pct(d.mean, 0) : f1(d.mean, d.mean < 10 ? 1 : 0)}</b></td><td class="r num mut">${qOf(d, .1)}–${qOf(d, .9)}</td>
      <td class="r num ${p.p_active < .9 ? "orange" : ""}">${Math.round(p.p_active * 100)}%</td><td>${U.confHTML(p.conf[st.stat]?.score ?? 0)}</td></tr>`;
    }).join("") || `<tr><td colspan="8">${emptyState("Sin resultados")}</td></tr>`;
    $$("tr[data-key]", body).forEach((tr, i) => {
      const { g, p } = rows[+tr.dataset.i], out = $("[data-out]", tr), inputs = $$("input", tr);
      const read = () => Object.fromEntries(inputs.map(i => [i.dataset.f, i.value]));
      const show = () => { const v = read(), r = calcStat(S, g, p, st.stat, v); out.innerHTML = r ? r.out.map(o => `<div class="ou"><b>${o.side === "over" ? "Más" : "Menos"} ${pct(o.p, 0)}</b>${v[o.side] ? `<span class="${o.ev > 0 ? "green" : "red"}">EV ${sgn(o.ev * 100, 0)}%</span>` : ""}</div>`).join("") : `<span class="xs dim">–</span>`; };
      inputs.forEach(i => i.oninput = () => { saveLine(tr.dataset.key, read(), p, st.stat); show(); }); show();
      $("td.click", tr).onclick = () => propSheet(S, g, p, st.stat);
    });
  };
  $("#ppStat", el).onchange = e => { st.stat = e.target.value; draw(); };
  $("#ppGame", el).onchange = e => { st.game = e.target.value; draw(); };
  $("#ppQ", el).oninput = e => { st.q = e.target.value; draw(); };
  draw();
}

// ======================================================================= PICKS
export async function picksPage(S, el) {
  const games = await loadWeekGames(S);
  const base = (await getJSON("data/picks.json")).picks.map(p => ({ ...p }));
  // picks creados con líneas escritas por el usuario (ambos lados)
  const user = [];
  const L = U.userLines();
  games.forEach(g => g.players.forEach(p => Object.keys(p.dists).forEach(stat => {
    const v = L[U.lineKey(g.id, p.pid, stat)]; if (!v || !v.line) return;
    const r = calcStat(S, g, p, stat, v); if (!r) return;
    r.out.filter(o => v[o.side]).forEach(o => user.push({ game_id: g.id, matchup: `${g.away} @ ${g.home}`, market: "prop", player: p.name, pid: p.pid, stat, stat_label: U.STAT[stat], side: o.side, line: r.line, book: "tu línea", odds_dec: o.oddsDec, odds_american: U.dec2am(o.oddsDec), p_model: o.p, p_push: o.pPush, p_market_novig: o.pNoVig, edge: o.edge, ev: o.ev, ev_lo: o.evLo, fair_american: U.dec2am(Math.max(1.0001, o.fair)), confidence: r.conf, conf_nivel: p.conf[stat].nivel, semaforo: { color: o.light.c }, tier: o.tier, motivo: o.why, alertas: o.alerts, user: true }));
  })));
  const all = [...user, ...base].filter(p => !games.find(g => g.id === p.game_id) || games.find(g => g.id === p.game_id).status === "pendiente");
  const F = S.pk || (S.pk = { mk: "all", tier: "all", sort: "ev", dir: -1, conf: 0, prob: 0, ev: -100 });
  el.innerHTML = `<div class="hero"><h1>Mejores picks</h1><div class="mut sm">Ordena y filtra. Los picks de props aparecen cuando escribes el momio (en <a href="#/props" class="volt">Props</a>).${S.meta.excel ? ` <a class="volt" href="${S.meta.excel}" download>⬇ Descargar Excel</a>` : ""}</div></div>
  <div class="note ${user.length || base.some(p => p.market === "prop") ? "" : "warn"} mb">${user.length || base.some(p => p.market === "prop") ? `Hay ${user.length + base.filter(p => p.market === "prop").length} picks de props con líneas reales.` : `<b>Aún no hay picks de props.</b> En la pestaña Props las líneas de DraftKings ya vienen escritas: agrega el momio y aparecerán aquí. Mientras tanto, abajo están los mercados de partido con las líneas de consenso.`}</div>
  <div class="card"><div class="row wrap">
    <div class="seg" id="fMk">${[["all", "Todos"], ["game", "Partido"], ["prop", "Props"]].map(([k, l]) => `<button data-v="${k}" class="${F.mk === k ? "on" : ""}">${l}</button>`).join("")}</div>
    <div class="seg" id="fTier">${[["all", "Todos"], ["VALOR POSIBLE", "Valor"], ["VIGILAR", "Vigilar"], ["NO BET", "No bet"]].map(([k, l]) => `<button data-v="${k}" class="${F.tier === k ? "on" : ""}">${l}</button>`).join("")}</div></div>
    <div class="grid g3 mt-s"><div><label class="f">Confianza mínima: <b id="fcL">${F.conf}</b></label><input id="fc" type="range" min="0" max="90" step="5" value="${F.conf}" style="width:100%"></div>
    <div><label class="f">Prob. mínima: <b id="fpL">${F.prob}%</b></label><input id="fp" type="range" min="0" max="90" step="5" value="${F.prob}" style="width:100%"></div>
    <div><label class="f">EV mínimo: <b id="feL">${F.ev}%</b></label><input id="fe" type="range" min="-20" max="20" step="1" value="${F.ev}" style="width:100%"></div></div></div>
  <div class="card mt"><div class="tscroll"><table class="tbl" id="pkT"><thead><tr>${[["pick", "Pick"], ["p_model", "Prob. modelo"], ["p_market_novig", "Prob. mercado"], ["edge", "Edge"], ["ev", "EV"], ["odds_dec", "Cuota"], ["fair", "Cuota justa"], ["confidence", "Confianza"], ["sem", ""], ["tier", "Clasificación"]].map(([k, l]) => `<th data-k="${k}" class="${["pick", "sem", "tier"].includes(k) ? "" : "r"}">${l}${F.sort === k ? (F.dir < 0 ? " ↓" : " ↑") : ""}</th>`).join("")}</tr></thead><tbody></tbody></table></div><div class="xs dim mt-s" id="pkCount"></div></div>`;
  const body = $("#pkT tbody", el);
  const draw = () => {
    let rows = all.filter(p => (F.mk === "all" || (F.mk === "prop") === (p.market === "prop")) && (F.tier === "all" || p.tier === F.tier) && p.confidence >= F.conf && p.p_model * 100 >= F.prob && p.ev * 100 >= F.ev);
    const val = p => F.sort === "pick" ? (p.player || p.selection) : F.sort === "fair" ? (p.fair_american ?? 0) : F.sort === "tier" ? -tierOrder(p.tier) : F.sort === "sem" ? p.p_model : (p[F.sort] ?? -9);
    rows.sort((a, b) => { const x = val(a), y = val(b); return (x > y ? 1 : x < y ? -1 : 0) * F.dir; });
    body.innerHTML = rows.slice(0, 200).map((p, i) => `<tr class="click" data-i="${i}"><td><b>${p.market === "prop" ? `${esc(p.player)} · ${p.side === "over" ? "Más" : "Menos"} ${p.line}` : esc(p.selection)}</b><div class="xs mut">${esc(p.matchup)} · ${p.market === "prop" ? esc(p.stat_label) : p.market} ${p.user ? "· tu línea" : p.book ? "· " + esc(p.book) : ""}</div></td>
      <td class="r num"><b>${pct(p.p_model)}</b></td><td class="r num mut">${pct(p.p_market_novig)}</td><td class="r num ${p.edge > 0 ? "green" : "red"}">${sgn(p.edge * 100)}%</td><td class="r num ${p.ev > 0 ? "green" : "red"}">${sgn(p.ev * 100)}%</td>
      <td class="r num">${am(p.odds_american)}</td><td class="r num mut">${am(p.fair_american)}</td><td class="r">${U.confHTML(p.confidence)}</td><td><span class="tl ${p.semaforo.color}"></span></td><td>${U.tierHTML(p.tier)}</td></tr>`).join("") || `<tr><td colspan="10">${emptyState("Ningún pick cumple esos filtros", "Relájalos o revisa si hay líneas cargadas.")}</td></tr>`;
    $("#pkCount", el).textContent = `${rows.length} picks (mostrando ${Math.min(rows.length, 200)}).`;
    $$("tr.click", body).forEach(tr => tr.onclick = () => pickSheet(S, games, rows[+tr.dataset.i]));
  };
  $("#fMk", el).onclick = e => { const b = e.target.closest("button"); if (b) { F.mk = b.dataset.v; $$("#fMk button", el).forEach(x => x.classList.toggle("on", x === b)); draw(); } };
  $("#fTier", el).onclick = e => { const b = e.target.closest("button"); if (b) { F.tier = b.dataset.v; $$("#fTier button", el).forEach(x => x.classList.toggle("on", x === b)); draw(); } };
  [["fc", "conf", "fcL", ""], ["fp", "prob", "fpL", "%"], ["fe", "ev", "feL", "%"]].forEach(([id, k, lb, sx]) => $("#" + id, el).oninput = e => { F[k] = +e.target.value; $("#" + lb, el).textContent = F[k] + sx; draw(); });
  $$("#pkT th", el).forEach(th => th.onclick = () => { const k = th.dataset.k; if (F.sort === k) F.dir *= -1; else { F.sort = k; F.dir = -1; } picksPage(S, el); });
  draw();
}
function pickSheet(S, games, p) {
  const g = games.find(x => x.id === p.game_id);
  U.sheet(`<h2>${p.market === "prop" ? `${esc(p.player)} · ${p.side === "over" ? "Más" : "Menos"} ${p.line} ${esc(p.stat_label)}` : esc(p.selection)}</h2><div class="sm mut">${esc(p.matchup)}</div>
  <div class="kpis mt"><div class="kpi"><div class="v">${pct(p.p_model)}</div><div class="l">Prob. modelo</div></div><div class="kpi"><div class="v">${pct(p.p_market_novig)}</div><div class="l">Prob. mercado (sin vig)</div></div><div class="kpi"><div class="v ${p.ev > 0 ? "green" : "red"}">${sgn(p.ev * 100)}%</div><div class="l">EV</div></div><div class="kpi"><div class="v">${Math.round(p.confidence)}</div><div class="l">Confidence · ${esc(p.conf_nivel)}</div></div></div>
  <div class="mt">${U.tierHTML(p.tier)} <span class="sm mut">${esc(p.motivo || "")}</span></div>
  ${(p.alertas || []).map(a => `<div class="note warn mt-s">${esc(a)}</div>`).join("")}
  <div class="sm mut mt">Cuota ${am(p.odds_american)} (${p.odds_dec?.toFixed(3)}) · equilibrio ${pct(1 / p.odds_dec * (1 - (p.p_push || 0)))} · cuota justa según el modelo ${am(p.fair_american)}${p.p_push ? ` · prob. de push ${pct(p.p_push)}` : ""}.</div>
  <div class="row mt">${g ? `<a class="btn" href="#/game/${g.id}" onclick="document.querySelector('.sheet-x').click()">Ver partido</a>` : ""}<button class="btn primary" id="pkLeg">＋ Parlay</button></div>`);
  $("#pkLeg").onclick = () => {
    const leg = p.market === "prop" ? { gid: p.game_id, matchup: p.matchup, type: "prop", pid: p.pid, stat: p.stat, side: p.side, line: p.line, odds: p.odds_dec, label: `${p.player} ${p.side === "over" ? "Más" : "Menos"} ${p.line} ${U.STAT_SHORT[p.stat]}` }
      : { gid: p.game_id, matchup: p.matchup, type: p.market, side: p.side, line: p.line, odds: p.odds_dec, label: p.selection };
    addLeg(leg); U.closeSheet();
  };
}

// ======================================================================= PARLAY
function legOutcome(leg, sims, n) {
  // devuelve Int8Array: 1 gana, 0 anulada/push, -1 pierde
  const out = new Int8Array(n), c = sims.cols;
  const hp = c.home_pts, ap = c.away_pts;
  if (leg.type === "moneyline") { for (let i = 0; i < n; i++) { const d = hp[i] - ap[i]; const v = leg.side === "home" ? d : -d; out[i] = v > 0 ? 1 : v < 0 ? -1 : 0; } return out; }
  if (leg.type === "spread") { const hl = leg.side === "home" ? leg.line : -leg.line; for (let i = 0; i < n; i++) { const v = (hp[i] - ap[i]) + hl; const w = leg.side === "home" ? v : -v; out[i] = w > 1e-9 ? 1 : w < -1e-9 ? -1 : 0; } return out; }
  if (leg.type === "total") { for (let i = 0; i < n; i++) { const v = hp[i] + ap[i] - leg.line; const w = leg.side === "over" ? v : -v; out[i] = w > 1e-9 ? 1 : w < -1e-9 ? -1 : 0; } return out; }
  const col = c[`${leg.pid}|${leg.stat}`], act = c[`${leg.pid}|act`];
  if (!col || !act) return null;
  for (let i = 0; i < n; i++) { if (!act[i]) { out[i] = 0; continue; } const v = col[i] - leg.line; const w = leg.side === "over" ? v : -v; out[i] = w > 1e-9 ? 1 : w < -1e-9 ? -1 : 0; }
  return out;
}
async function parlayEval(S, legs) {
  const byGame = {};
  legs.forEach((l, idx) => (byGame[l.gid] ||= []).push({ ...l, idx }));
  let E = 1, Pcash = 1, Pwin = 1, prodMarg = 1; const marg = new Array(legs.length).fill(null); const notes = [];
  for (const [gid, ls] of Object.entries(byGame)) {
    const game = await getJSON(`data/games/${gid}.json`), sims = await U.getSims(game);
    const joint = [], indep = [];
    ls.forEach(l => {
      const o = sims ? legOutcome(l, sims, sims.n) : null;
      if (o) { joint.push({ l, o }); const w = o.reduce((a, v) => a + (v === 1), 0) / sims.n, pu = o.reduce((a, v) => a + (v === 0), 0) / sims.n; marg[l.idx] = { w, pu }; }
      else indep.push(l);
    });
    if (joint.length) {
      const n = sims.n; let sumPay = 0, noLoss = 0, allWin = 0;
      for (let i = 0; i < n; i++) { let pay = 1, loss = false, win = true; for (const { l, o } of joint) { const v = o[i]; if (v < 0) { loss = true; break; } if (v > 0) pay *= l.odds; else win = false; } if (!loss) { sumPay += pay; noLoss++; if (win) allWin++; } }
      // piernas de jugador: misma moderación que en el resto de la app, conservando la correlación simulada
      let f = 1;
      for (const { l } of joint) {
        if (l.type !== "prop") continue;
        const pl = game.players.find(x => x.pid === l.pid), anchor = pl?.anchor?.[l.stat], m = marg[l.idx];
        if (anchor == null || !S.meta.market_cal || !m.w) continue;
        const [ov, pu] = U.anchoredOver(pl.dists[l.stat], l.line, anchor, S.meta.market_cal), w = l.side === "over" ? ov : 1 - ov - pu;
        f *= w / m.w; marg[l.idx] = { w, pu };
      }
      const pw = Math.min(allWin / n * f, ...joint.map(({ l }) => marg[l.idx].w));
      E *= sumPay / n * f; Pcash *= noLoss / n; Pwin *= pw;
    }
    for (const l of indep) {   // sin simulación conjunta: marginal independiente
      const p = game.players.find(x => x.pid === l.pid), d = p?.dists?.[l.stat];
      if (!d) { notes.push(`No se pudo evaluar: ${l.label}`); continue; }
      const [ov, pu] = U.overPush(d, l.line), w = l.side === "over" ? ov : 1 - ov - pu;
      marg[l.idx] = { w, pu }; E *= w * l.odds + pu; Pcash *= (1 - (1 - w - pu)); Pwin *= w;
      notes.push(`${l.label}: sin simulación conjunta guardada, se asume independencia con el resto de su partido.`);
    }
  }
  prodMarg = marg.reduce((a, m) => a * (m ? m.w : 1), 1);
  return { E, Pcash, Pwin, prodMarg, marg, notes };
}
export async function parlayPage(S, el) {
  const legs = store.get("parlay", []);
  el.innerHTML = `<div class="hero"><h1>Analizador de parlays</h1><div class="mut sm">Probabilidad conjunta con simulación (captura correlaciones dentro del mismo partido), pierna más débil y qué pasa si quitas cada selección.</div></div>
  ${legs.length ? `<div class="card"><div id="legList"></div><div class="row mt"><button class="btn sm ghost" id="clr">Vaciar</button></div></div><div id="pRes" class="mt"><div class="skeleton"></div></div>` : `<div class="card">${emptyState("Tu parlay está vacío", `Agrega selecciones desde <a href="#/picks" class="volt">Picks</a>, <a href="#/props" class="volt">Props</a> o el detalle de un partido (botón “＋ Parlay”).`)}</div>`}
  <div class="mt">${DISCLAIMER}</div>`;
  if (!legs.length) return;
  const list = $("#legList", el);
  list.innerHTML = legs.map((l, i) => `<div class="row" style="padding:8px 0;border-bottom:1px solid var(--line2)"><div class="sp"><b>${esc(l.label)}</b><div class="xs mut">${esc(l.matchup)}</div></div><div style="width:92px"><label class="f">Cuota</label><input type="text" inputmode="decimal" value="${am(U.dec2am(l.odds))}" data-i="${i}"></div><button class="btn sm ghost" data-rm="${i}" aria-label="Quitar">✕</button></div>`).join("");
  $("#clr", el).onclick = () => { store.set("parlay", []); parlayPage(S, el); };
  $$("[data-rm]", el).forEach(b => b.onclick = () => { legs.splice(+b.dataset.rm, 1); store.set("parlay", legs); parlayPage(S, el); });
  $$("input[data-i]", el).forEach(inp => inp.onchange = () => { const d = U.parseOdds(inp.value); if (d) { legs[+inp.dataset.i].odds = d; store.set("parlay", legs); parlayPage(S, el); } });
  const R = await parlayEval(S, legs);
  const prod = legs.reduce((a, l) => a * l.odds, 1);
  const offered = store.get("parlay_offered", "");
  const Dof = U.parseOdds(offered) || prod;
  const evBook = R.Pwin * Dof - 1;
  const loo = [];
  if (legs.length > 1) for (let i = 0; i < legs.length; i++) { const sub = legs.filter((_, j) => j !== i); const r = await parlayEval(S, sub); loo.push({ label: legs[i].label, p: r.Pwin, ev: r.E - 1 }); }
  const weakest = R.marg.map((m, i) => ({ i, p: m ? m.w : 1 })).sort((a, b) => a.p - b.p)[0];
  const corr = R.prodMarg > 0 ? R.Pwin / R.prodMarg : 1;
  $("#pRes", el).innerHTML = `<div class="card"><div class="kpis">
    <div class="kpi"><div class="v">${pct(R.Pwin)}</div><div class="l">Prob. conjunta (todas ganan)</div></div>
    <div class="kpi"><div class="v mut">${pct(R.prodMarg)}</div><div class="l">Si fueran independientes</div></div>
    <div class="kpi"><div class="v ${corr > 1.03 ? "green" : corr < .97 ? "red" : ""}">×${corr.toFixed(2)}</div><div class="l">Efecto de correlación</div></div>
    <div class="kpi"><div class="v">${am(U.dec2am(Math.max(1.0001, 1 / Math.max(R.Pwin, 1e-6))))}</div><div class="l">Cuota justa</div></div>
    <div class="kpi"><div class="v ${R.E - 1 > 0 ? "green" : "red"}">${sgn((R.E - 1) * 100)}%</div><div class="l">EV (cuotas individuales, push-aware)</div></div></div>
    <div class="mt"><label class="f">Cuota total que te ofrece la casa (opcional, p. ej. para un SGP)</label><div class="row"><input id="ofr" type="text" placeholder="${am(U.dec2am(prod))} (producto de piernas)" value="${esc(offered)}" style="max-width:180px"><span class="sm ${evBook > 0 ? "green" : "red"}">EV a esa cuota: <b>${sgn(evBook * 100)}%</b> (empates/anulaciones cuentan como no ganadas)</span></div></div></div>
  ${weakest ? `<div class="note warn mt"><b>Pierna más débil:</b> ${esc(legs[weakest.i].label)} (${pct(weakest.p)} de ganar). Es la que más limita todo el parlay.</div>` : ""}
  ${loo.length ? section("¿Y si quito una selección?") + `<div class="card"><table class="tbl"><thead><tr><th>Sin…</th><th class="r">Prob. conjunta</th><th class="r">EV</th></tr></thead><tbody>${loo.map(x => `<tr><td>${esc(x.label)}</td><td class="r num">${pct(x.p)}</td><td class="r num ${x.ev > 0 ? "green" : "red"}">${sgn(x.ev * 100)}%</td></tr>`).join("")}</tbody></table></div>` : ""}
  <div class="note mt">Piernas de partidos distintos se tratan como independientes. Dentro de un mismo partido se usan ${S.meta.n_sims_stored.toLocaleString("es")} simulaciones conjuntas (marcador, QB y receptores comparten el mismo guion). Si un jugador no juega en una simulación, su selección se anula (como en una casa de apuestas). Una probabilidad de “todas ganan” baja es normal: multiplicar piernas siempre reduce la probabilidad.</div>
  ${R.notes.length ? `<div class="xs dim mt-s">${R.notes.map(esc).join("<br>")}</div>` : ""}`;
  $("#ofr", el).onchange = e => { store.set("parlay_offered", e.target.value); parlayPage(S, el); };
}

// ======================================================================= RENDIMIENTO
export async function perfPage(S, el) {
  const P = await getJSON("data/performance.json");
  const b = P.backtest_partidos, bt = P.backtest_apuestas, pp = P.backtest_props, lg = P.ledger;
  const wp = b.win_prob;
  const calib = (b.calibration || []).map(c => ({ x: c.p_mean, y: c.freq, n: c.n }));
  const roiTbl = (rows, name) => `<table class="tbl"><thead><tr><th>${name}</th><th class="r">Apuestas</th><th class="r">Acierto</th><th class="r">ROI</th><th class="r">IC 95%</th></tr></thead><tbody>${rows.map(r => `<tr><td>EV ≥ ${(r.min_ev * 100).toFixed(0)}%</td><td class="r num">${r.n}</td><td class="r num">${pct(r.win_rate)}</td><td class="r num ${r.roi > 0 ? "green" : "red"}">${sgn(r.roi * 100)}%</td><td class="r num mut">${sgn(r.roi_ci95[0] * 100, 0)}% a ${sgn(r.roi_ci95[1] * 100, 0)}%</td></tr>`).join("")}</tbody></table>`;
  const ps = pp?.summary || {};
  el.innerHTML = `<div class="hero"><h1>Rendimiento y honestidad</h1><div class="mut sm">Lo que el modelo logró <b>de verdad</b> en datos que no vio al entrenar (walk-forward, sin fuga de información).</div></div>
  <div class="card">${(P.hallazgos || []).map(h => `<div class="arg"><span class="ic contexto">i</span><div class="sm">${esc(h)}</div></div>`).join("")}</div>
  ${section("Partidos: modelo vs. mercado", `${b.n_games} partidos · desde ${b.from_season}`)}
  <div class="card"><div class="tscroll"><table class="tbl"><thead><tr><th>Predictor</th><th class="r">Error margen (MAE)</th><th class="r">Error total (MAE)</th><th class="r">Brier (gana local)</th><th class="r">Acierto</th></tr></thead><tbody>
    <tr><td><b>Mercado (cierre)</b></td><td class="r num">${f1(b.margin.mae_market, 2)}</td><td class="r num">${f1(b.total.mae_market, 2)}</td><td class="r num">${f1(wp.market.brier, 4)}</td><td class="r num">${pct(wp.market.accuracy)}</td></tr>
    <tr><td>Modelo + mercado</td><td class="r num">${f1(b.margin.mae_model_final, 2)}</td><td class="r num">${f1(b.total.mae_model_final, 2)}</td><td class="r num">${f1(wp.model_final.brier, 4)}</td><td class="r num">${pct(wp.model_final.accuracy)}</td></tr>
    <tr><td>Modelo solo</td><td class="r num">${f1(b.margin.mae_model_pure, 2)}</td><td class="r num">${f1(b.total.mae_model_pure, 2)}</td><td class="r num">${f1(wp.model_pure.brier, 4)}</td><td class="r num">${pct(wp.model_pure.accuracy)}</td></tr>
    <tr><td class="mut">Referencia ingenua</td><td class="r num mut">${f1(b.margin.mae_naive_zero, 2)}</td><td class="r num mut">${f1(b.total.mae_naive_mean, 2)}</td><td class="r num mut">${f1(wp.base_rate.brier, 4)}</td><td class="r num mut">${pct(wp.base_rate.accuracy)}</td></tr></tbody></table></div>
    <div class="xs dim mt-s">Menor es mejor (MAE, Brier). El mercado es el listón: si el modelo no lo supera, no hay ventaja que apostar.</div></div>
  ${calib.length ? section("Calibración (modelo + mercado)") + `<div class="card" style="max-width:420px">${C.calibration(calib)}<div class="xs dim">Los puntos sobre la diagonal = probabilidades bien calibradas.</div></div>` : ""}
  ${section("¿Habría ganado dinero?", "apostando cada 'edge' del modelo, cuota de cierre")}
  <div class="grid g2"><div class="card">${roiTbl(bt.spread, "Spread")}</div><div class="card">${roiTbl(bt.total, "Total")}</div></div>
  <div class="note bad mt">ROI negativo y creciente en pérdidas conforme el “edge” sube: los edges grandes del modelo son <b>ruido</b>, no ventaja. Por eso las recomendaciones de partido quedan limitadas a NO BET/VIGILAR.</div>
  ${section("Proyecciones de jugadores (backtest)", pp?.weeks || "")}
  ${Object.keys(ps).length ? `<div class="card"><div class="tscroll"><table class="tbl"><thead><tr><th>Estadística</th><th class="r">n</th><th class="r">MAE modelo</th><th class="r">MAE promedio móvil</th><th class="r">Sesgo</th><th class="r">Cobertura 80%</th></tr></thead><tbody>${Object.entries(ps).map(([k, s]) => `<tr><td>${esc(U.STAT[k] || k)}</td><td class="r num">${s.n}</td><td class="r num">${f1(s.mae_model_same_rows ?? s.mae, 2)}</td><td class="r num mut">${s.mae_baseline_ewma ? f1(s.mae_baseline_ewma, 2) : "–"}</td><td class="r num ${Math.abs(s.bias / s.mean_actual) > .06 ? "orange" : ""}">${sgn(s.bias / s.mean_actual * 100, 1)}%</td><td class="r num ${Math.abs(s.cov80 - .8) > .06 ? "orange" : ""}">${pct(s.cov80, 0)}</td></tr>`).join("")}</tbody></table></div>
    <div class="xs dim mt-s">Cobertura 80%: debería rondar 80%. Sesgo = (proyección − real) / real. <b>No hay ROI de props</b>: no existen líneas históricas gratuitas, así que solo se mide la calidad de las proyecciones, no la rentabilidad.</div></div>` : emptyState("Backtest de props no generado", "Ejecuta python -m nfledge.calibrate")}
  ${section("Registro real (ledger)", "predicciones guardadas ANTES de cada partido")}
  ${lg.n_settled ? Object.entries(lg.por_mercado).map(([k, v]) => `<div class="card mt-s"><h3>${esc(k)}</h3><div class="kpis mt-s"><div class="kpi"><div class="v">${v.n}</div><div class="l">liquidadas</div></div><div class="kpi"><div class="v">${pct(v.hit_rate)}</div><div class="l">acierto</div></div><div class="kpi"><div class="v ${v.roi > 0 ? "green" : "red"}">${sgn(v.roi * 100)}%</div><div class="l">ROI hipotético ±${f1((v.roi_se ?? 0) * 200, 0)}%</div></div><div class="kpi"><div class="v">${f1(v.max_drawdown_units, 1)}</div><div class="l">drawdown (u)</div></div></div></div>`).join("") : `<div class="card"><div class="note">${esc(lg.nota || "Sin datos todavía.")} Predicciones registradas: <b>${lg.n_total}</b>. Cada semana se guardan con fecha y hora y luego se liquidan con el resultado real; así se medirá ROI, calibración y CLV <u>sin posibilidad de trampa</u>.</div></div>`}`;
}

// ======================================================================= GUÍA
export async function helpPage(S, el) {
  const M = S.meta;
  const wp = M.weights_prop, wg = M.weights_game;
  el.innerHTML = `<div class="hero"><h1>Guía y metodología</h1></div>
  <div class="stack">
  <details class="acc" open><summary>Cómo usar la app</summary><div class="sm">
    <p><b>Inicio:</b> todos los partidos de la semana con probabilidad de victoria, spread/total del mercado vs. modelo, clima y alertas.</p>
    <p><b>Partido:</b> resumen y distribuciones, mercados con EV, proyecciones de cada jugador (con línea propia), argumentos, matchups, tendencias y escenarios.</p>
    <p><b>Props:</b> explora cualquier estadística de cualquier jugador. Escribe la línea y la cuota que ves en tu casa → probabilidad, EV y clasificación al instante.</p>
    <p><b>Picks:</b> tabla ordenable/filtrable. <b>Parlay:</b> probabilidad conjunta con correlaciones. <b>Escenarios:</b> “¿y si falta X?” + ajustes manuales. <b>Rendimiento:</b> lo que de verdad ha funcionado.</p></div></details>
  <details class="acc"><summary>Instalar en tu iPhone (como app)</summary><div class="sm"><ol><li>Abre la dirección de la app en <b>Safari</b>.</li><li>Toca el botón <b>Compartir</b> (cuadrado con flecha hacia arriba).</li><li>Elige <b>“Añadir a pantalla de inicio”</b> → Añadir.</li><li>Ábrela desde el ícono: se ve a pantalla completa y funciona sin conexión con los últimos datos descargados.</li></ol></div></details>
  <details class="acc"><summary>Qué significan el semáforo y las clasificaciones</summary><div class="sm">
    <p><span class="tl verde"></span> ≥70% · <span class="tl amarillo"></span> 60–69.99% · <span class="tl naranja"></span> 50–59.99% · <span class="tl rojo"></span> &lt;50% — es la <b>probabilidad de acierto</b>, no el riesgo total ni la rentabilidad.</p>
    <p>${U.tierHTML("VALOR POSIBLE")} EV positivo incluso descontando el margen de error del modelo y confianza ≥ 50.<br>${U.tierHTML("VIGILAR")} EV positivo con la estimación central, pero no robusto.<br>${U.tierHTML("NO BET")} sin evidencia suficiente (incluye “edge menor que el error del modelo”).<br>${U.tierHTML("EVITAR")} EV claramente negativo.</p>
    <p>Un hit rate alto no implica rentabilidad: depende de la cuota. Una probabilidad de 75% a cuota −400 puede tener EV negativo.</p></div></details>
  <details class="acc"><summary>Confidence Score (0–100) y sus pesos</summary><div class="sm">
    <p>Mide la <b>fiabilidad de la estimación</b>, no la probabilidad del evento. Los pesos son una <u>heurística documentada</u> (no óptima ni aprendida); están en <code>nfledge/risk.py</code>.</p>
    <table class="tbl"><thead><tr><th>Componente</th><th class="r">Props</th><th class="r">Partidos</th><th>Qué mide</th></tr></thead><tbody>${Object.keys(wp).map(k => `<tr><td>${k.replace("_", " ")}</td><td class="r num">${Math.round(wp[k] * 100)}%</td><td class="r num">${Math.round(wg[k] * 100)}%</td><td class="xs mut">${esc(M.component_help[k])}</td></tr>`).join("")}</tbody></table>
    <p class="xs dim">Si el backtest no respalda un tipo de apuesta (como los mercados de partido), la confianza queda limitada a 60.</p></div></details>
  <details class="acc"><summary>Cómo se calculan EV, edge, no-vig y push</summary><div class="sm">
    <p><b>Prob. implícita</b> = 1 / cuota decimal. <b>No-vig</b>: se quita el margen de la casa repartiéndolo con el método de potencia. <b>Edge</b> = prob. modelo − prob. de equilibrio. <b>EV</b> = P(gana)·(cuota−1) − P(pierde). Con push (empate con la línea) la apuesta se devuelve: prob. de equilibrio = (1−P(push))/cuota.</p>
    <p><b>Margen de error del modelo</b> (por estadística): ${Object.entries(M.error_margin).map(([k, v]) => `${U.STAT_SHORT[k] || k} ±${Math.round(v * 100)}%`).join(" · ")}. Es el sesgo máximo observado en el backtest más holgura; se usa para la prueba de robustez.</p></div></details>
  <details class="acc"><summary>Limitaciones (léelas)</summary><div class="sm"><ul>
    <li><b>El mercado es muy eficiente.</b> En 2022-2026 el modelo no superó a la línea de cierre; por eso no se recomiendan apuestas de partido.</li>
    <li>Sin líneas históricas de props no se puede demostrar rentabilidad en props; solo calidad de proyección.</li>
    ${M.notas_datos.map(n => `<li>${esc(n)}</li>`).join("")}
    <li>Los escenarios de jugador redistribuyen volumen, pero no cambian el marcador esperado salvo que lo ajustes tú.</li>
    <li>Los pronósticos de clima y las bajas cambian: vuelve a revisar antes del kickoff.</li></ul></div></details>
  <details class="acc"><summary>Fuentes y última actualización</summary><div class="sm">${sourcesHTML(M)}</div></details>
  </div><div class="mt">${DISCLAIMER}</div>`;
}
export function sourcesHTML(M) {
  const nf = M.sources.nflverse.actualizado || {};
  const times = Object.entries(nf).filter(([k]) => !k.startsWith("_")).map(([k, v]) => `<tr><td>${esc(k)}</td><td class="num">${esc((v.at || "").slice(0, 16).replace("T", " "))} UTC</td><td>${v.ok ? "✅" : "⚠ " + esc(v.error || "")}</td></tr>`).join("");
  return `<p>Generado: <b>${esc(M.generated_utc.slice(0, 16).replace("T", " "))} UTC</b> (${U.ago(M.generated_utc)}) · versión del modelo <code>${esc(M.model_version)}</code> · ${M.n_sims.toLocaleString("es")} simulaciones por partido.</p>
  <table class="tbl"><thead><tr><th>Dato nflverse</th><th>Descargado</th><th></th></tr></thead><tbody>${times}</tbody></table>
  <p class="xs">Clima: Open-Meteo (pronóstico a la hora del kickoff). Titulares y líneas de props (DraftKings): ESPN (feed público no oficial). Líneas de casas: The Odds API ${M.sources.the_odds_api.activo ? "(activa)" : "(sin clave: se usan las líneas de consenso de nflverse)"}.${M.sources.the_odds_api.activo ? ` Créditos usados este mes: ${esc(JSON.stringify(M.sources.the_odds_api.uso_mensual))}.` : ""}</p>`;
}
