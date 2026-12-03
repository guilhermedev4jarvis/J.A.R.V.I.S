const CACHE_JARVIS = 'jarvis-pwa-v4';
const ARQUIVOS_BASE = ['/jarvis-app', '/manifest.json', '/static/jarvis-icon.svg'];

self.addEventListener('install', evento => {
  evento.waitUntil((async () => {
    const cache = await caches.open(CACHE_JARVIS);
    await Promise.allSettled(ARQUIVOS_BASE.map(async url => {
      try {
        const resposta = await fetch(url, { cache: 'no-store' });
        if (resposta.ok) await cache.put(url, resposta);
      } catch (_) {}
    }));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', evento => {
  evento.waitUntil((async () => {
    const chaves = await caches.keys();
    await Promise.all(chaves.filter(chave => chave !== CACHE_JARVIS).map(chave => caches.delete(chave)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', evento => {
  const requisicao = evento.request;
  const endereco = new URL(requisicao.url);
  if (requisicao.method !== 'GET' || endereco.origin !== self.location.origin || endereco.search) return;

  const pagina = requisicao.mode === 'navigate'
    || ['/', '/app', '/jarvis-app', '/login'].includes(endereco.pathname);
  const recurso = endereco.pathname === '/manifest.json'
    || endereco.pathname === '/static/jarvis-icon.svg';
  if (!pagina && !recurso) return;

  const chave = pagina ? '/jarvis-app' : requisicao;
  evento.respondWith((async () => {
    try {
      // Network-first para HTML: as alterações aparecem ao recarregar.
      const resposta = await fetch(requisicao, { cache: 'no-store' });
      if (resposta.ok) {
        const cache = await caches.open(CACHE_JARVIS);
        await cache.put(chave, resposta.clone());
      }
      return resposta;
    } catch (_) {
      const guardado = await caches.match(chave);
      if (guardado) return guardado;
      return new Response('Sem conexão e sem versão armazenada.', {
        status: 503, headers: { 'Content-Type': 'text/plain; charset=utf-8' }
      });
    }
  })());
});

