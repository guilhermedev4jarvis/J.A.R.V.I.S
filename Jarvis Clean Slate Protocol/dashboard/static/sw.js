const CACHE_JARVIS = 'jarvis-pwa-v1';
const ARQUIVOS_BASE = ['/jarvis-app', '/manifest.json', '/static/jarvis-icon.svg'];

self.addEventListener('install', evento => {
  evento.waitUntil(caches.open(CACHE_JARVIS).then(cache => cache.addAll(ARQUIVOS_BASE)));
  self.skipWaiting();
});

self.addEventListener('activate', evento => {
  evento.waitUntil(caches.keys().then(chaves => Promise.all(
    chaves.filter(chave => chave !== CACHE_JARVIS).map(chave => caches.delete(chave))
  )));
  self.clients.claim();
});

self.addEventListener('fetch', evento => {
  const requisicao = evento.request;
  const endereco = new URL(requisicao.url);
  if (requisicao.method !== 'GET' || endereco.origin !== self.location.origin || endereco.search) return;
  const pagina = ['/', '/app', '/jarvis-app'].includes(endereco.pathname);
  const recurso = endereco.pathname === '/manifest.json' || endereco.pathname === '/static/jarvis-icon.svg';
  if (!pagina && !recurso) return;
  evento.respondWith(caches.match(pagina ? '/jarvis-app' : requisicao).then(guardado => {
    if (guardado) return guardado;
    return fetch(requisicao).then(resposta => {
      if (resposta.ok) caches.open(CACHE_JARVIS).then(cache => cache.put(pagina ? '/jarvis-app' : requisicao, resposta.clone()));
      return resposta;
    });
  }));
});
