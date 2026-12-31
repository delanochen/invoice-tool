const FIELD_CACHE = 'prasinos-field-192';
const ASSETS = ['/field/', '/static/ui-i18n-supplement.js', '/static/field-i18n.js', '/static/field-watermark.js', '/static/field-self-service.js', '/static/field-work.js', '/static/field-work.css', '/static/erp-buttons.css', '/static/photo-ledger-scrollbar.js', '/static/photo-ledger-scrollbar.css', '/static/device-identifiers.js', '/static/field-ledger-download.js', '/static/field-logo-128.png', '/static/field-icon-180.png', '/static/field-icon-192.png', '/static/field-icon-512.png', '/static/ios-pwa.js', '/static/ios-pwa.css', '/static/grid-bootstrap.js', '/static/photo-time.js'];
ASSETS.push('/static/design-tokens.css', '/static/field-attachment-preview.css', '/static/field-attachment-preview.js', '/static/vendor/tabulator/tabulator.min.js', '/static/vendor/tabulator/tabulator.min.css', '/static/system-grid.js', '/static/system-grid.css');
self.addEventListener('install', event => {
  event.waitUntil(caches.open(FIELD_CACHE).then(cache => cache.addAll(ASSETS.map(path => new Request(path, {credentials:'omit', cache:'reload'})))).then(() => self.skipWaiting()));
});
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key.startsWith('prasinos-field-') && key !== FIELD_CACHE).map(key => caches.delete(key)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin) return;
  // Never cache accounts, API data, photo contents, login, or approval pages.
  if (url.pathname.startsWith('/api/') || url.pathname === '/login' || url.pathname === '/logout') return;
  if (url.pathname === '/field/' && event.request.mode === 'navigate') {
    event.respondWith(fetch(event.request).catch(() => caches.match('/field/')));
  } else if (ASSETS.includes(url.pathname) && url.pathname !== '/field/') {
    event.respondWith(fetch(event.request).then(response => {
      if (response.ok && !response.redirected) {
        const copy = response.clone();
        event.waitUntil(caches.open(FIELD_CACHE).then(cache => cache.put(url.pathname, copy)));
      }
      return response;
    }).catch(() => caches.match(url.pathname)));
  }
});
