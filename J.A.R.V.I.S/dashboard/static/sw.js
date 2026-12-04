// Service worker do /holo: cache apenas do shell estático (rede primeiro). Nunca guarda token nem chamadas /api, /ws.
const C = "holo-v1", SHELL = ["/holo", "/holo/manifest.json", "/holo/static/css/holo.css", "/holo/static/js/app.js", "/holo/static/js/gestures.js", "/holo/static/js/panels.js", "/holo/static/js/diagram.js", "/holo/static/js/live.js", "/holo/static/js/hands.js", "/holo/static/js/scene.js", "/holo/static/js/music.js", "/holo/static/js/share.js", "/holo/static/js/lib.js"];
self.addEventListener("install", e => e.waitUntil(caches.open(C).then(c => Promise.allSettled(SHELL.map(u => c.add(u)))).then(() => self.skipWaiting())));
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(k => Promise.all(k.filter(x => x !== C).map(x => caches.delete(x)))).then(() => self.clients.claim())));
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || !u.pathname.startsWith("/holo") || u.pathname.includes("/model/")) return;
  e.respondWith(fetch(e.request).then(r => { if (r.ok) { const cp = r.clone(); caches.open(C).then(c => c.put(e.request, cp)); } return r; }).catch(() => caches.match(e.request)));
});
