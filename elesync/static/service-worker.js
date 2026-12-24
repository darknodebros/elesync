// Bump this whenever the application shell changes so installed PWAs discard
// stale dashboard CSS/JS instead of continuing to render an older interface.
const CACHE = 'elesync-pwa-v82';
const SHELL = [
  '/',
  '/static/dashboard.css',
  '/static/dashboard-command-center.css',
  '/static/dashboard-api.js',
  '/static/dashboard-onboarding.js',
  '/static/dashboard-projects.js',
  '/static/dashboard-connect.js',
  '/static/dashboard-import.js',
  '/static/dashboard-pwa.js',
  '/static/dashboard.js',
  '/static/dashboard-theme.js',
  '/static/dashboard-theme-cosmic.css',
  '/static/dashboard-graph-layout.js',
  '/static/dashboard-graph.js',
  '/static/dashboard-graph-atlas.js',
  '/static/dashboard-graph.css',
  '/static/manifest.json',
  '/static/elesync-main-logo.webp',
  '/static/elesync-favicon.png',
  '/static/elesync-main-logo-cosmic.webp',
  '/static/elesync-favicon-cosmic.png',
  '/static/elesync-ui-elephant-v2.webp',
  '/static/elesync-ui-elephant-v2-cosmic.webp',
  '/static/elesync-icon-192.png',
  '/static/elesync-icon-512.png',
  '/static/elesync-icon-192-maskable.png',
  '/static/elesync-icon-512-maskable.png',
  '/static/elesync-main-logo-cosmic.png',
  '/static/login.css',
  '/static/login.js',
  '/static/Geist-Variable.woff2',
  '/static/GeistMono-Variable.woff2',
];

function isCacheable(response) {
  return response.ok && !response.redirected && response.type !== 'opaque'
    && !/(^|,)\s*no-store(?:\s*,|\s*$)/i.test(response.headers.get('Cache-Control') || '');
}

self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(async cache => {
    await cache.addAll(SHELL.filter(path => path !== '/'));
    // A signed-out request redirects to the login page. Never store it as '/'.
    try {
      const response = await fetch('/', { cache: 'reload', redirect: 'error' });
      if (isCacheable(response)) await cache.put('/', response);
    } catch (_) {
      // The public assets remain available while the dashboard is offline.
    }
  }));
  self.skipWaiting();
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys => Promise.all(
      keys.filter(key => key.startsWith('elesync-pwa-') && key !== CACHE)
        .map(key => caches.delete(key))
    ))
  );
  self.clients.claim();
});

self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  // Only the named app shell and static assets may enter the offline cache.
  // Leave /api/, auth and cross-origin requests on the network.
  if (request.method !== 'GET' || url.origin !== self.location.origin
      || url.search || !SHELL.includes(url.pathname)) return;

  event.respondWith(
    fetch(request).then(response => {
      if (isCacheable(response)) {
        const copy = response.clone();
        event.waitUntil(caches.open(CACHE).then(cache => cache.put(request, copy)));
      }
      return response;
    }).catch(async () => {
      const cache = await caches.open(CACHE);
      return (await cache.match(request)) || new Response('EleSync is offline.', { status: 503 });
    })
  );
});
