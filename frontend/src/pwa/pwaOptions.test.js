import {describe, expect, it} from 'vitest';
import {pwaOptions} from './pwaOptions';
const input = (path, mode = 'navigate', sameOrigin = true) => ({url:new URL(path, 'https://example.test'), request:{mode}, sameOrigin});
const [api, page] = pwaOptions.workbox.runtimeCaching;
describe('Reservix PWA cache policy', () => {
  it('precaches only build assets and a public offline screen, not authenticated HTML or API responses', () => {
    expect(pwaOptions.workbox.globPatterns).toEqual(['assets/**/*.{js,css,svg,png,jpg,jpeg,webp,woff,woff2,ttf,ico}', 'pwa/*.png', 'pwa/offline.css', 'offline.html']);
    expect(pwaOptions.workbox.navigateFallback).toBeNull();
    expect(pwaOptions.workbox.skipWaiting).toBe(false);
  });
  it('keeps API GETs network-only even for direct navigation, without fallback or background sync', () => {
    for (const path of ['/api','/api/admin/calendar','/api/auth/me?x=1']) {
      expect(api.urlPattern(input(path))).toBe(true);
      expect(page.urlPattern(input(path))).toBe(false);
    }
    expect(api.handler).toBe('NetworkOnly');
    expect(api.method).toBe('GET');
    expect(api.options).toEqual({fetchOptions:{cache:'no-store'}});
  });
  it('uses public offline fallback only for same-origin navigation', () => {
    expect(page.urlPattern(input('/calendar?view=week'))).toBe(true);
    expect(page.urlPattern(input('/assets/app.js','cors'))).toBe(false);
    expect(page.urlPattern(input('/calendar','navigate',false))).toBe(false);
    expect(page.handler).toBe('NetworkOnly');
    expect(page.options.precacheFallback.fallbackURL).toBe('/offline.html');
  });
});
