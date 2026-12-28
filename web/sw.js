// Service worker del panel: arranque sin servidor (docs/TABLET.md).
// Guarda el shell (la página, app.js, styles.css, hls.js y las fuentes) para que, si ZimaOS reinicia y la tablet
// recarga, salga el bloqueo con la hora y «Conectando…» en vez del error de Fully Kiosk.
// Primero la red, así cada despliegue se ve al momento; solo si no contesta en 6 s, la copia guardada.
// Los datos (/api/…) nunca pasan por aquí: siempre del servidor.
"use strict";

const CACHE = "panel-shell-v2";
const SHELL = ["/", "/app.js", "/styles.css", "/vendor/hls.min.js"];
const FONTS = ["fonts.googleapis.com", "fonts.gstatic.com"];
const WAIT_MS = 6000;

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL.map((u) => new Request(u, { cache: "reload" })))).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (FONTS.includes(url.hostname)) { e.respondWith(cacheFirst(req)); return; }
  if (url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;
  e.respondWith(networkFirst(req));
});

async function networkFirst(req) {
  const cache = await caches.open(CACHE);
  const url = new URL(req.url);
  // app.js?v=… se guarda como app.js: una sola copia de cada fichero, la última
  const key = url.searchParams.has("v") ? url.origin + url.pathname : req;
  const net = fetch(req).then((res) => {
    if (res.ok) cache.put(key, res.clone());
    return res;
  });
  net.catch(() => {});  // si gana la copia y luego la red falla, que no quede un error suelto
  try {
    return await Promise.race([net, new Promise((_, no) => setTimeout(() => no(new Error("sin respuesta")), WAIT_MS))]);
  } catch (err) {
    const hit = (await cache.match(req, { ignoreSearch: true })) || (req.mode === "navigate" ? await cache.match("/") : null);
    if (hit) return hit;
    return net;  // sin copia: que espere a la red (o falle como sin service worker)
  }
}

// Las fuentes de Google no cambian: la copia primero y, si no está, de la red
async function cacheFirst(req) {
  const cache = await caches.open(CACHE);
  const hit = await cache.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  if (res.ok || res.type === "opaque") cache.put(req, res.clone());
  return res;
}
