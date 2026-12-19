// Enrutador y arranque de la app.
import * as U from "./util.js";
import * as V from "./views.js";
const { $, $$, getJSON } = U;
const S = { meta: null, index: null, weekKey: null, gameTab: "resumen" };

async function boot() {
  const view = $("#view");
  view.innerHTML = `<div class="stack"><div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div></div>`;
  try {
    [S.meta, S.index] = await Promise.all([getJSON("data/meta.json"), getJSON("data/index.json")]);
  } catch (e) {
    view.innerHTML = `<div class="card"><div class="empty"><div style="font-size:34px">📡</div><b>Aún no hay datos</b><div class="sm mt-s">Ejecuta el pipeline (<code>python -m nfledge.pipeline</code>) o espera a la primera actualización automática. (${U.esc(e.message)})</div></div></div>`;
    return;
  }
  const saved = U.store.get("week", null);
  const d = S.index.default;
  S.weekKey = saved && S.index.weeks.some(w => `${w.season}_${w.week}` === saved) ? saved : `${d.season}_${d.week}`;
  const sel = $("#weekSel");
  sel.innerHTML = S.index.weeks.map(w => `<option value="${w.season}_${w.week}">Sem. ${w.week}${w.prelim ? " · prelim." : ""}</option>`).join("");
  sel.value = S.weekKey;
  sel.onchange = () => { S.weekKey = sel.value; U.store.set("week", S.weekKey); S._games = null; route(); };
  const age = (Date.now() - new Date(S.meta.generated_utc)) / 3600000;
  $("#freshTxt").textContent = U.ago(S.meta.generated_utc);
  $("#freshBtn").classList.toggle("old", age > 30);
  $("#freshBtn").onclick = () => U.sheet(`<h2>Frescura de los datos</h2>${V.sourcesHTML(S.meta)}${age > 30 ? `<div class="note warn mt">Los datos tienen más de 30 horas: la actualización automática pudo fallar.</div>` : ""}`);
  $(".sheet-x").onclick = U.closeSheet; $(".sheet-bg").onclick = U.closeSheet;
  document.addEventListener("keydown", e => { if (e.key === "Escape") U.closeSheet(); });
  window.addEventListener("hashchange", route);
  route();
}

async function route() {
  const view = $("#view"), h = location.hash.replace(/^#\/?/, ""), [r, arg] = h.split("/");
  const name = r || "home";
  $$("#nav a").forEach(a => a.classList.toggle("on", a.dataset.r === (name === "game" ? "home" : name)));
  U.closeSheet();
  view.innerHTML = `<div class="stack"><div class="skeleton"></div><div class="skeleton"></div></div>`;
  try {
    if (name === "home") await V.home(S, view);
    else if (name === "game") await V.game(S, view, arg);
    else if (name === "props") await V.props(S, view);
    else if (name === "picks") await V.picksPage(S, view);
    else if (name === "parlay") await V.parlayPage(S, view);
    else if (name === "sim") await V.simPage(S, view);
    else if (name === "perf") await V.perfPage(S, view);
    else if (name === "help") await V.helpPage(S, view);
    else await V.home(S, view);
  } catch (e) {
    console.error(e);
    view.innerHTML = `<div class="card"><div class="note bad"><b>No se pudo cargar esta pantalla.</b><div class="xs mt-s">${U.esc(e.message)}</div></div></div>`;
  }
  if (!route._first) route._first = true; else window.scrollTo({ top: 0 });
}

const local = ["localhost", "127.0.0.1"].includes(location.hostname);
if ("serviceWorker" in navigator && location.protocol.startsWith("http") && !local) navigator.serviceWorker.register("sw.js").catch(() => {});
boot();
