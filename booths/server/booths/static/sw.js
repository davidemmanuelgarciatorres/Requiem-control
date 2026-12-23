// Solo la carcasa de la app. Los datos (/api) nunca se guardan en caché.
const CACHE = "booths-1";
const SHELL = ["/", "/app.css", "/icon.svg", "/manifest.webmanifest", "/js/main.js", "/js/lib.js", "/js/core.js",
  "/js/voice.js", "/js/device.js", "/js/chat.js", "/js/views.js"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(
  caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api")) return;
  // Primero la red, para no quedarse con una versión vieja; la caché es para cuando no hay conexión.
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
    return r;
  }).catch(() => caches.match(e.request).then((r) => r || caches.match("/"))));
});
self.addEventListener("notificationclick", (e) => { e.notification.close(); e.waitUntil(self.clients.openWindow("/")); });
