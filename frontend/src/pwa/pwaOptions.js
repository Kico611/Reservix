// Explicit allowlist. Never precache the app HTML, API data or credentials.
export const pwaOptions = {
  strategies: 'generateSW',
  filename: 'sw.js',
  scope: '/',
  manifest: false, // existing public/manifest.json is the single source of truth
  injectRegister: false,
  registerType: 'prompt',
  devOptions: {enabled: false},
  workbox: {
    cacheId: 'reservix-v2',
    cleanupOutdatedCaches: true,
    skipWaiting: false,
    clientsClaim: true,
    navigateFallback: null,
    globPatterns: [
      'assets/**/*.{js,css,svg,png,jpg,jpeg,webp,woff,woff2,ttf,ico}',
      'pwa/*.png',
      'pwa/offline.css',
      'offline.html',
    ],
    maximumFileSizeToCacheInBytes: 4 * 1024 * 1024,
    ignoreURLParametersMatching: [],
    runtimeCaching: [
      {
        // API GETs must not read/write Workbox or HTTP caches.
        // Mutations (POST etc.) are not intercepted or queued at all.
        urlPattern: ({url, sameOrigin}) => sameOrigin && /^\/api(?:\/|$)/.test(url.pathname),
        handler: 'NetworkOnly',
        method: 'GET',
        options: {fetchOptions: {cache: 'no-store'}},
      },
      {
        // Always ask the server for live HTML; if offline, show ONLY a public notice.
        urlPattern: ({request, url, sameOrigin}) => sameOrigin && request.mode === 'navigate' && !/^\/api(?:\/|$)/.test(url.pathname),
        handler: 'NetworkOnly',
        method: 'GET',
        options: {
          fetchOptions: {cache: 'no-store'},
          precacheFallback: {fallbackURL: '/offline.html'},
        },
      },
    ],
  },
};
