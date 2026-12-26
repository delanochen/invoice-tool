// Prasinos Power main-site service worker.
// Exists so the browser treats the site as an installable PWA. It deliberately
// does NOT cache responses and does NOT call respondWith: authenticated pages,
// API GETs, Range requests, and POST/multipart uploads stay on the native
// network path. skipWaiting + clients.claim lets a new deploy take over
// without leaving standalone iOS users on a stale worker.
// Root scope serves all management routes; /field/ retains its separate offline worker.
self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", (event) => {
  // Intentionally empty. A no-op listener keeps installability without
  // rewriting cookies, credentials, or upload bodies on iOS Safari.
  void event;
});
