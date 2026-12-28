// Pantallas simples: Partidos, detalle de partido, Props recomendados y menú "Más".
import * as U from "./util.js";
import * as V from "./views.js";
import * as C from "./charts.js";
import * as Live from "./live.js";
const { $, $$, esc, pct, f1, sgn, getJSON } = U;

const LABEL = { pass_yds: "yardas por pase", rush_yds: "yardas por tierra", rush_att: "acarreos", rec: "recepciones", rec_yds: "yardas por recepción" };
const ASK = { pass_yds: "Yardas por pase", rush_yds: "Yardas por tierra", rush_att: "Acarreos", rec: "Recepciones", rec_yds: "Yardas por recepción" };
const GROUP = { QB: "yardas por pase", RB: "yardas por tierra", WR: "yardas por recepción a los WR", TE: "yardas por recepción a los TE", RB_rec: "yardas por recepción a los corredores" };
const koText = g => U.kickoff(g.kickoff_utc, { weekday: "short", hour: "numeric", minute: "2-digit" });
const favText = g => { const p = g.model.p_home, fav = p >= 0.5 ? g.home : g.away; return `${fav} favorito · ${pct(Math.max(p, 1 - p), 0)}`; };
const isPre = g => Live.state(g).state === "pre";
const honestyShort = M => {
  const t = M.trends_backtest;
  if (!t) return "";
  return `En 2026 (semanas ${t.weeks[0]}–${t.weeks[1]}) esta idea dio <b>${t.picks.n}</b> recomendaciones y acertó <b>${pct(t.picks.hit, 0)}</b>. Con cuota −110 se necesita 52.4 % para no perder: <b>es una ventaja mínima, no comprobada</b>.`;
};

// ======================================================================= PARTIDOS
function card(g) {
  const live = Live.state(g).state;
  return `<a class="gcard ${live === "in" ? "is-live" : ""}" href="#/game/${g.id}" data-livecard="${g.id}">
    <div class="teams">
      <div class="team">${U.teamBadge(g.away)}<div><div class="tname">${esc(g.away)}</div><div class="tsub">Visitante</div></div></div>
      <div class="mid" data-live="${g.id}" data-ko="${esc(koText(g))}">${Live.scoreHTML(g, esc(koText(g)))}</div>
      <div class="team r">${U.teamBadge(g.home)}<div><div class="tname">${esc(g.home)}</div><div class="tsub">Local</div></div></div>
    </div>
    <div class="gmeta">
      <span class="chip" data-onlypre ${live === "pre" ? "" : "hidden"}>${esc(favText(g))}</span>
      ${g.n_recs ? `<span class="chip volt" data-onlypre ${live === "pre" ? "" : "hidden"}>⭐ ${g.n_recs} prop${g.n_recs > 1 ? "s" : ""} recomendado${g.n_recs > 1 ? "s" : ""}</span>` : ""}
      <span data-hit></span>
    </div></a>`;
}

export async function home(S, el) {
  const wk = S.wk;
  const label = S.index.weeks.find(w => `${w.season}_${w.week}` === S.weekKey)?.label || "Semana";
  const byDay = {}, upcoming = wk.games.filter(g => !Live.isFinal(g)), done = wk.games.filter(Live.isFinal).sort((a, b) => b.kickoff_utc.localeCompare(a.kickoff_utc));
  upcoming.forEach(g => (byDay[V.dayLabel(g)] ||= []).push(g));
  const alerts = [];
  wk.games.filter(isPre).forEach(g => (g.injuries_key || []).forEach(i => alerts.push(`<b>${esc(i.name)}</b> (${esc(i.team)}, ${esc(i.pos)}): ${esc(i.status || "sin reporte")} · ${Math.round(i.p_active * 100)}% de jugar`)));
  const nLive = wk.games.filter(g => Live.isLive(g)).length;
  el.innerHTML = `
  <div class="hero"><h1>${esc(label)}</h1>
    <div class="mut sm">Toca un partido para ver sus <b>props recomendados</b>. Los marcadores se actualizan solos.</div></div>
  ${wk.prelim ? `<div class="note warn mb"><b>Semana preliminar.</b> Aún no hay reporte de lesiones ni líneas de jugadores; los props salen cuando se publican.</div>` : ""}
  <div id="liveNote">${nLive ? `<div class="note good mb"><b>${nLive} partido${nLive > 1 ? "s" : ""} en vivo ahora.</b></div>` : ""}</div>
  ${Object.entries(byDay).map(([d, gs]) => V.section(d.charAt(0).toUpperCase() + d.slice(1)) + `<div class="grid g2">${gs.map(card).join("")}</div>`).join("")}
  ${done.length ? V.section("Resultados", `${done.length} partido${done.length > 1 ? "s" : ""} terminado${done.length > 1 ? "s" : ""}`) + `<div class="grid g2">${done.map(card).join("")}</div>` : ""}
  ${alerts.length ? `<details class="acc mt"><summary>Bajas y dudas de la semana (${[...new Set(alerts)].length})</summary><div class="sm stack" style="padding-bottom:12px">${[...new Set(alerts)].slice(0, 10).map(a => `<div>⚠ ${a}</div>`).join("")}</div></details>` : ""}
  <details class="acc mt" id="newsAcc"><summary>Titulares recientes</summary><div class="card sm stack" id="newsBox" style="border:0;padding:0 0 12px">cargando…</div></details>
  <div class="mt xs dim">Herramienta de análisis: no coloca apuestas por ti y ninguna estimación garantiza ganancias. Juega solo con dinero que puedas perder.</div>`;
  getJSON("data/news.json").then(n => {
    const items = (n.items || []).slice(0, 8);
    $("#newsBox", el).innerHTML = items.length ? items.map(i => `<div><a href="${esc(i.url)}" target="_blank" rel="noopener">${esc(i.title)}</a> <span class="xs dim">${i.teams.join(" ")}</span></div>`).join("") : `<span class="mut">Sin titulares.</span>`;
  }).catch(() => { $("#newsBox", el).textContent = "Sin titulares."; });
  Live.patch(el);
  // si un partido empieza o termina, se reordena la lista (en juego / próximos arriba, resultados abajo)
  const sig = () => wk.games.map(g => Live.state(g).state).join();
  const was = sig();
  S._unsub = Live.onUpdate(() => { if (sig() !== was) { S._unsub?.(); home(S, el); } });
}

// ======================================================================= PROPS RECOMENDADOS (tarjetas)
const TYPES = [["all", "Todas las apuestas"], ["pass_yds", "Yardas por pase"], ["rush_yds", "Yardas por tierra"], ["rush_att", "Acarreos"], ["rec", "Recepciones"], ["rec_yds", "Yardas por recepción"]];
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const pcls = x => (x >= 0.7 ? "g" : x < 0.5 ? "w" : "");
const srow = (icon, text, right, cls = "") => `<div class="tr-stat"><span class="ic">${icon}</span><span class="sp">${text}</span><b class="${cls}">${right}</b></div>`;
const hitRow = (icon, text, h, n) => srow(icon, text, `${Math.round((h / n) * 100)}%`, pcls(h / n));

function feedRow(r, g) {
  const over = r.side === "over", soft = r.ratio > 1, pc = Math.round(Math.abs(r.ratio - 1) * 100);
  const away = r.team !== g.home;
  const rows = [hitRow("⚡", `Acertó en ${r.hits} de sus últimos ${plural(r.n, "partido")}`, r.hits, r.n)];
  if (r.vs_opp) rows.push(hitRow("🛡", `Acertó en ${r.vs_opp.hits} de sus últimos ${plural(r.vs_opp.n, "partido")} vs ${esc(r.opp)}`, r.vs_opp.hits, r.vs_opp.n));
  if (r.venue) rows.push(hitRow("📍", `Acertó en ${r.venue.hits} de sus últimos ${plural(r.venue.n, "partido")} ${r.venue.home ? "en casa" : "como visitante"}`, r.venue.hits, r.venue.n));
  rows.push(srow("🎯", `${esc(r.opp)} concede <b>${pc}% ${soft ? "más" : "menos"}</b> ${GROUP[r.group]} que el promedio`, `#${r.rank}/${r.n_teams}`, soft === over ? "g" : "w"));
  return `<div class="trow" data-gid="${g.id}" data-pid="${r.pid}" data-stat="${r.stat}">
    <div class="tr-top">${U.teamBadge(r.team, 38)}
      <div class="sp"><div><b>${esc(r.name)}</b> <span class="mut">${away ? "@" : "vs"} ${esc(r.opp)}</span></div>
        <div class="tr-line"><span class="${over ? "green" : "blue"}">${over ? "Más" : "Menos"} de ${r.line}</span> ${ASK[r.stat].toLowerCase()}</div></div>
      <div class="tr-right"><span class="pill ${over ? "o" : "u"}">${over ? "MÁS ▲" : "MENOS ▼"}</span><button class="addbtn" data-leg aria-label="Agregar al parlay">＋</button></div></div>
    ${r.p_active != null && r.p_active < 0.9 ? `<div class="xs orange" style="padding:0 0 4px 48px">⚠ Participación dudosa (${Math.round(r.p_active * 100)}% de jugar)</div>` : ""}
    ${rows.join("")}</div>`;
}

// Lista de recomendaciones con filtros. `games`: partidos con su campo recs. `st`: filtros guardados.
function feed(S, el, games, st, showGame) {
  const sel = (f, opts, val) => `<select data-f="${f}">${opts.map(([k, l]) => `<option value="${k}" ${k === val ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
  el.innerHTML = `<div class="filters">${sel("stat", TYPES, st.stat)}${showGame ? sel("game", [["all", "Todos los partidos"], ...games.map(g => [g.id, `${g.away} @ ${g.home}`])], st.game) : ""}${sel("side", [["all", "Más + Menos"], ["over", "Solo Más ▲"], ["under", "Solo Menos ▼"]], st.side)}</div>
  <div id="fCount" class="xs mut mt-s"></div><div id="fList" class="tfeed mt-s"></div>`;
  const gm = Object.fromEntries(games.map(g => [g.id, g]));
  const draw = () => {
    const rows = [];
    games.forEach(g => { if (!isPre(g) || (st.game && st.game !== "all" && g.id !== st.game)) return;
      (g.recs || []).forEach(r => { if ((st.stat === "all" || r.stat === st.stat) && (st.side === "all" || r.side === st.side)) rows.push({ r, g }); }); });
    rows.sort((a, b) => b.r.hit_rate - a.r.hit_rate || Math.abs(b.r.ratio - 1) - Math.abs(a.r.ratio - 1));
    $("#fCount", el).textContent = rows.length ? `${rows.length} recomendaci${rows.length === 1 ? "ón" : "ones"}` : "";
    $("#fList", el).innerHTML = rows.slice(0, 150).map(({ r, g }) => feedRow(r, g)).join("") || `<div class="card">${V.emptyState("Sin recomendaciones con estos filtros", "Prueba con otra apuesta o con «Todos los partidos». Los partidos que ya empezaron no se muestran.")}</div>`;
    $$(".trow", $("#fList", el)).forEach(row => {
      const g = gm[row.dataset.gid], r = (g.recs || []).find(x => x.pid === row.dataset.pid && x.stat === row.dataset.stat);
      $("[data-leg]", row).onclick = e => { e.stopPropagation(); V.addLeg({ gid: g.id, matchup: `${g.away} @ ${g.home}`, type: "prop", pid: r.pid, stat: r.stat, side: r.side, line: r.line, odds: 1.909,
        label: `${r.name} ${r.side === "over" ? "Más" : "Menos"} ${r.line} ${U.STAT_SHORT[r.stat]}` }); };
      row.onclick = async () => { const full = await getJSON(`data/games/${g.id}.json`), p = full.players.find(x => x.pid === r.pid); if (p && p.dists[r.stat]) V.propSheet(S, full, p, r.stat, r.side); };
    });
  };
  $$("select", el).forEach(x => x.onchange = () => { st[x.dataset.f] = x.value; draw(); });
  draw();
}
const noRecs = (g) => {
  const st = Live.state(g).state;
  if (st === "post") return `El partido ya terminó.`;
  if (st === "in") return `El partido ya empezó: las recomendaciones eran para antes del kickoff.`;
  return g.prelim ? "Todavía no hay líneas de jugadores para este partido." : "Hoy ningún jugador cumple las dos condiciones a la vez (hit rate y matchup). Es normal: mejor no apostar que forzar una opción.";
};

function recsTab(S, el, g, full) {
  if (!isPre(g)) { el.innerHTML = `<div class="card">${V.emptyState("Sin recomendaciones", noRecs(g))}</div>`; return; }
  if (!(full.recs || []).length) { el.innerHTML = `<div class="card">${V.emptyState("Sin recomendaciones claras", noRecs(g))}</div>`; return; }
  el.innerHTML = `<div class="note mb"><b>Cómo se eligen.</b> Solo aparece un jugador cuando <b>sus últimos partidos</b> y <b>el rival</b> apuntan al mismo lado. No se miran cuotas. <div class="xs mt-s">${honestyShort(S.meta)}</div></div><div id="fBox"></div>`;
  feed(S, $("#fBox", el), [full], S.rg || (S.rg = { stat: "all", side: "all" }), false);
}

function summaryTab(S, el, g) {
  const m = g.model, mk = g.market, p = m.p_home, fav = p >= 0.5 ? g.home : g.away;
  const spread = mk.spread_home != null ? `${g.home} ${sgn(mk.spread_home, 1).replace("+0.0", "PK")}` : null;
  el.innerHTML = `<div class="card">${C.winBar(m.p_home, mk.p_home_novig, g.home, g.away)}
    <div class="kpis mt">
      <div class="kpi"><div class="v">${esc(fav)}</div><div class="l">Favorito del modelo (${pct(Math.max(p, 1 - p), 0)} de ganar)</div></div>
      <div class="kpi"><div class="v">${f1(m.pts_away, 0)}–${f1(m.pts_home, 0)}</div><div class="l">Marcador esperado (${esc(g.away)}–${esc(g.home)})</div></div>
      <div class="kpi"><div class="v">${f1(m.mu_total)}</div><div class="l">Puntos totales esperados${mk.total != null ? ` · el mercado dice ${mk.total}` : ""}</div></div>
      ${spread ? `<div class="kpi"><div class="v">${esc(spread)}</div><div class="l">Handicap del mercado</div></div>` : ""}
    </div></div>
  ${(g.injuries_key || []).length ? V.section("Bajas y dudas") + `<div class="card sm stack">${g.injuries_key.map(i => `<div class="row"><span class="badge">${esc(i.team)}</span><div class="sp"><b>${esc(i.name)}</b> <span class="mut">${esc(i.pos)} · ${esc(i.status || "sin reporte")}</span></div><span class="num">${Math.round(i.p_active * 100)}% juega</span></div>`).join("")}</div>` : ""}
  ${V.section("Los argumentos clave")}<div class="card">${g.arguments.slice(0, 4).map(a => `<div class="arg"><span class="ic ${a.tipo}">${a.tipo === "pro" ? "+" : a.tipo === "contra" ? "!" : "i"}</span><div><b>${esc(a.titulo)}</b><div class="sm mut">${esc(a.texto)}</div></div></div>`).join("") || V.emptyState("Sin argumentos")}</div>
  <div class="note warn mt">En 2022-2026 el mercado (la línea) fue igual o mejor que este modelo prediciendo partidos. Úsalo como una referencia más, no como una apuesta.</div>`;
}

const DETAIL = [["avanzado", "Resumen avanzado", V.tabResumen], ["mercados", "Mercados y EV", V.tabMercados], ["jugadores", "Todos los jugadores", V.tabJugadores], ["analisis", "Análisis", V.tabAnalisis], ["escenarios", "Escenarios", V.tabEscenarios]];

export async function game(S, el, gid) {
  const g = await getJSON(`data/games/${gid}.json`);
  const wg = S.wk?.games.find(x => x.id === gid) || g;
  if (!["props", "partido", "detalle"].includes(S.gameTab)) S.gameTab = "props";
  let cur = S.gameTab;
  if (cur === "props" && !isPre(wg)) cur = "partido";        // partido en juego o terminado: no hay props que recomendar
  el.innerHTML = `
  <div class="row mt-s"><a href="#/" class="btn sm ghost">← Partidos</a><div class="sp"></div><span class="chip">${esc(U.kickoff(g.kickoff_utc, { weekday: "long", day: "numeric", month: "long", hour: "numeric", minute: "2-digit" }))}</span></div>
  <div class="card mt-s" data-livecard="${g.id}"><div class="teams" style="display:grid;grid-template-columns:1fr auto 1fr;gap:8px;align-items:center">
    <div class="team">${U.teamBadge(g.away, 46)}<div><div class="tname" style="font-size:20px">${esc(g.away)}</div><div class="tsub">${esc(g.context.away_qb || "")}</div></div></div>
    <div class="mid" data-live="${g.id}" data-ko="${esc(koText(g))}"><b>@</b></div>
    <div class="team r">${U.teamBadge(g.home, 46)}<div><div class="tname" style="font-size:20px">${esc(g.home)}</div><div class="tsub">${esc(g.context.home_qb || "")}</div></div></div></div>
    <div class="gmeta"><span data-hit></span><span class="chip">${esc(g.venue.stadium || "")}</span><span class="chip">${esc(V.wxText(g.weather, g.venue.roof === "dome" || g.venue.roof_prob_closed >= .99 ? "dome" : g.venue.roof))}</span></div></div>
  <div class="mt"><div class="seg" id="gtabs">${[["props", "⭐ Props recomendados"], ["partido", "Partido"], ["detalle", "Más detalle"]].map(([k, l]) => `<button data-t="${k}" class="${cur === k ? "on" : ""}">${l}</button>`).join("")}</div></div>
  <div id="gbody" class="mt"></div>`;
  const body = $("#gbody", el);
  const render = () => {
    if (cur === "props") recsTab(S, body, wg, g);
    else if (cur === "partido") summaryTab(S, body, g);
    else {
      const sub = S.detailTab = DETAIL.some(d => d[0] === S.detailTab) ? S.detailTab : "avanzado";
      body.innerHTML = `<div class="seg" id="dtabs">${DETAIL.map(([k, l]) => `<button data-t="${k}" class="${sub === k ? "on" : ""}">${l}</button>`).join("")}</div><div id="dbody" class="mt"></div>`;
      const draw = () => DETAIL.find(d => d[0] === S.detailTab)[2](S, $("#dbody", body), g);
      $("#dtabs", body).onclick = e => { const b = e.target.closest("button"); if (!b) return; S.detailTab = b.dataset.t; $$("#dtabs button", body).forEach(x => x.classList.toggle("on", x === b)); draw(); };
      draw();
    }
  };
  $("#gtabs", el).onclick = e => { const b = e.target.closest("button"); if (!b) return; S.gameTab = cur = b.dataset.t; $$("#gtabs button", el).forEach(x => x.classList.toggle("on", x === b)); render(); };
  render();
  Live.patch(el);
  // si el partido pasa de "por jugar" a "en juego/final", las recomendaciones dejan de mostrarse
  let was = isPre(wg);
  S._unsub = Live.onUpdate(() => { const now = isPre(wg); if (now !== was) { was = now; if (cur === "props") recsTab(S, body, wg, g); } });
}

// ======================================================================= PROPS RECOMENDADOS (semana)
export async function props(S, el) {
  const games = S.wk.games;
  const st = S.rf || (S.rf = { stat: "all", side: "all", game: "all" });
  el.innerHTML = `<div class="hero"><h1>Tendencias</h1><div class="mut sm">Props de jugadores cuyo <b>hit rate</b> y <b>matchup</b> apuntan al mismo lado. No dependen de cuotas.</div></div>
  <div class="note warn mb"><b>Sé realista.</b> ${honestyShort(S.meta) || "Aún no hay medición."}
    <details class="mt-s"><summary class="xs" style="cursor:pointer">Ver detalle de la medición</summary>${trendsDetail(S.meta.trends_backtest)}</details></div>
  <div id="fBox"></div>`;
  feed(S, $("#fBox", el), games, st, true);
  const sig = () => games.map(g => Live.state(g).state).join();
  let was = sig();
  S._unsub = Live.onUpdate(() => { if (sig() !== was) { was = sig(); feed(S, $("#fBox", el), games, st, true); } });
}
function trendsDetail(t) {
  if (!t) return "";
  return `<div class="xs mut mt-s">Se probó contra ${t.lines_evaluated.toLocaleString("es")} líneas reales de DraftKings (2026, semanas ${t.weeks[0]}–${t.weeks[1]}): qué habría recomendado con datos anteriores a cada partido, y qué pasó.
  <ul style="margin:6px 0 0 16px;padding:0">
  <li>Recomendaciones: <b>${t.picks.n}</b> → acierto <b>${pct(t.picks.hit, 1)}</b> (rango razonable ${pct(t.picks.ci95[0], 0)}–${pct(t.picks.ci95[1], 0)}).</li>
  <li>«Menos»: ${t.under.n} → ${pct(t.under.hit, 1)} (sin ninguna señal, «Menos» ya acierta ${pct(t.under.base, 1)}). «Más»: ${t.over.n} → ${pct(t.over.hit, 1)} (base ${pct(t.over.base, 1)}).</li>
  <li>Primera mitad de la temporada ${pct(t.halves.first, 0)}, segunda mitad ${pct(t.halves.second, 0)}: la ventaja no se sostuvo.</li>
  <li>Solo hit rate: cuando era alto, «Más» salió ${pct(t.hit_rate_only.over_when_high, 0)}; cuando era bajo, ${pct(t.hit_rate_only.over_when_low, 0)}.</li>
  <li>Solo matchup: contra defensas flojas «Más» salió ${pct(t.matchup_only.over_when_soft_defense, 0)}; contra duras, ${pct(t.matchup_only.over_when_tough_defense, 0)}. <b>El matchup, por sí solo, no predijo nada</b>: la línea de la casa ya lo incluye.</li></ul></div>`;
}

// ======================================================================= MÁS
export function more(S, el) {
  const items = [
    ["#/parlay", "🧾", "Tu parlay", "Junta selecciones y mira su probabilidad real conjunta."],
    ["#/proj", "📈", "Todas las proyecciones", "Cualquier jugador y estadística; escribe tu línea y momio para ver el EV."],
    ["#/picks", "🎯", "Picks con valor (avanzado)", "Tabla con probabilidad, EV y clasificación cuando escribes momios."],
    ["#/sim", "🎛", "Escenarios", "¿Y si falta un jugador? Ajusta el marcador esperado a tu gusto."],
    ["#/perf", "📊", "Qué tan bien ha funcionado el modelo", "Resultados reales y honestos."],
    ["#/help", "❓", "Guía y glosario", "Cómo usar la app, instalarla en tu iPhone y qué significa cada término."]];
  el.innerHTML = `<div class="hero"><h1>Más</h1><div class="mut sm">Herramientas avanzadas. Lo principal está en <b>Partidos</b> y <b>Props</b>.</div></div>
  <div class="stack">${items.map(([h, i, t, d]) => `<a class="card row more" href="${h}"><span style="font-size:24px">${i}</span><div class="sp"><b>${t}</b><div class="sm mut">${d}</div></div><span class="mut">›</span></a>`).join("")}</div>`;
}
