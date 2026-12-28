// Service worker: la app abre sin conexión con los últimos datos descargados.
const VERSION = "ze-v12";
const SHELL = ["./", "index.html", "style.css", "manifest.webmanifest", "js/app.js", "js/util.js", "js/charts.js", "js/views.js", "js/simple.js", "js/live.js", "icons/icon-192.png"];
self.addEventListener("install", e => { e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== VERSION).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  const isData = u.pathname.includes("/data/");
  if (isData) {   // datos: red primero (siempre lo más reciente), caché si no hay red
    e.respondWith(fetch(e.request).then(r => { const c = r.clone(); caches.open(VERSION).then(ch => ch.put(e.request, c)); return r; }).catch(() => caches.match(e.request)));
  } else {        // app: caché primero, actualiza en segundo plano
    e.respondWith(caches.match(e.request).then(m => { const f = fetch(e.request).then(r => { caches.open(VERSION).then(ch => ch.put(e.request, r.clone())); return r; }).catch(() => m); return m || f; }));
  }
});
