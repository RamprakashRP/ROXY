const CACHE_NAME = "roxy-ui-shell-v1";
const SHELL_ASSETS = [
  "/ui/",
  "/ui/index.html",
  "/ui/styles.css",
  "/ui/app.js",
  "/ui/icon.svg",
  "/ui/manifest.webmanifest",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_ASSETS))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key !== CACHE_NAME)
          .map((key) => caches.delete(key))
      )
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  // Never cache authenticated API or WebSocket traffic
  if (url.pathname.startsWith("/v1/") || url.pathname === "/health" || event.request.method !== "GET") {
    return;
  }
  if (url.pathname.startsWith("/ui")) {
    event.respondWith(
      fetch(event.request)
        .then((res) => {
          if (res.ok) {
            const copy = res.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy));
          }
          return res;
        })
        .catch(() => caches.match(event.request))
    );
  }
});
