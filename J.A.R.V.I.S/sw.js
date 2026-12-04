const CACHE_NAME = 'jarvis-mark-lvi-v1';
const ASSETS_TO_CACHE = [
  '/J.A.R.V.I.S/',
  '/J.A.R.V.I.S/index.html',
  '/J.A.R.V.I.S/setup.html',
  '/J.A.R.V.I.S/auth.html',
  '/J.A.R.V.I.S/privacity_politics.html',
  '/J.A.R.V.I.S/terms_and_services.html'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(ASSETS_TO_CACHE);
    })
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((cacheNames) => {
      return Promise.all(
        cacheNames.map((cache) => {
          if (cache !== CACHE_NAME) {
            return caches.delete(cache);
          }
        })
      );
    })
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;
  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});
