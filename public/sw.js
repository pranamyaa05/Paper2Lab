/* Paper2Lab service worker: app files open instantly and work offline; the API is never cached here. */
const V = "p2l-v2";
const DATA = "p2l-data"; // shared labs, circuit labs and 3D models: kept across app updates so they still open offline
const SHELL = ["/", "/manifest.webmanifest", "/favicon.svg", "/icon-192.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(V).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((ks) => Promise.all(ks.filter((k) => /^p2l-v\d+$/.test(k) && k !== V).map((k) => caches.delete(k)))).then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  // Labs other students made, the ready-made circuit labs and the verified 3D models: fresh when online, last copy when offline.
  if (/^\/api\/v1\/(shared-labs|circuits)(\/|$)|^\/api\/scientific-assets\/blobs\/|^\/models\//.test(url.pathname)) {
    e.respondWith(
      fetch(req)
        .then((r) => {
          if (r.ok) {
            const copy = r.clone();
            caches.open(DATA).then((c) => c.put(req, copy));
          }
          return r;
        })
        .catch(() => caches.match(req).then((hit) => hit || new Response(JSON.stringify({ error: "offline" }), { status: 503, headers: { "content-type": "application/json" } }))),
    );
    return;
  }
  if (url.pathname.startsWith("/api/")) return;
  const sameOrigin = url.origin === location.origin;
  const font = /fonts\.(googleapis|gstatic)\.com$/.test(url.hostname);
  if (!sameOrigin && !font) return;

  if (req.mode === "navigate") {
    // Network first so updates arrive; the cached page opens when offline or slow.
    e.respondWith(
      fetch(req)
        .then((r) => {
          const copy = r.clone();
          caches.open(V).then((c) => c.put("/", copy));
          return r;
        })
        .catch(() => caches.match("/")),
    );
    return;
  }
  // Hashed build files, fonts and images: answer from the cache at once, refresh quietly.
  e.respondWith(
    caches.match(req).then((hit) => {
      const net = fetch(req)
        .then((r) => {
          if (r.ok || r.type === "opaque") caches.open(V).then((c) => c.put(req, r.clone()));
          return r;
        })
        .catch(() => hit);
      return hit || net;
    }),
  );
});
