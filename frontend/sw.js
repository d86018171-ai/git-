/* DIVYAM Service Worker – Enables installable PWA & fast app-shell loading */
const CACHE_NAME = "divyam-shell-v1";
const APP_SHELL = [
  "/",
  "/manifest.json",
  "/static/styles.css",
  "/static/app.js",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/apple-touch-icon.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL)).catch(() => {})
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
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // Network-first for API endpoints so quizzes, scores, and history stay accurate
  const isApi =
    url.pathname.startsWith("/quiz") ||
    url.pathname.startsWith("/quizzes") ||
    url.pathname.startsWith("/health") ||
    url.pathname.startsWith("/sample") ||
    url.pathname.startsWith("/docs") ||
    url.pathname.startsWith("/openapi.json");

  if (isApi) {
    event.respondWith(fetch(request));
    return;
  }

  // Network-first with cache fallback for HTML navigation
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((resp) => {
          const clone = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put("/", clone)).catch(() => {});
          return resp;
        })
        .catch(() => caches.match("/"))
    );
    return;
  }

  // Cache-first with background refresh for static assets and icons
  event.respondWith(
    caches.match(request).then((cached) => {
      const networkFetch = fetch(request)
        .then((resp) => {
          if (resp && resp.status === 200) {
            const clone = resp.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, clone)).catch(() => {});
          }
          return resp;
        })
        .catch(() => cached);
      return cached || networkFetch;
    })
  );
});
