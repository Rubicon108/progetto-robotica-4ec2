const CACHE_NAME = 'robot-quiz-v4';

self.addEventListener('install', (e) => {
  e.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll([
        './index.html',
        './app_progetto.html',
        './supabase-config.js',
        './manifest.json',
        './favicon.ico',
        './icon.svg',
        './sfondo.jpg'
      ]);
    })
  );
});

self.addEventListener('fetch', (e) => {
  e.respondWith(
    caches.match(e.request).then((response) => {
      return response || fetch(e.request);
    })
  );
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(
      keys.filter((key) => key.startsWith('robot-quiz-') && key !== CACHE_NAME)
        .map((key) => caches.delete(key))
    ))
  );
});
