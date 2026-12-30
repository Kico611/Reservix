import {defineConfig} from 'vitest/config';
import react from '@vitejs/plugin-react';
import { VitePWA } from 'vite-plugin-pwa';
import { pwaOptions } from './src/pwa/pwaOptions.js';

export default defineConfig({
  plugins: [react(), VitePWA(pwaOptions)],
  server: {
    host: 'localhost', port: 3000, strictPort: true,
    proxy: {'/api': {target: 'http://127.0.0.1:8000', changeOrigin: false}},
  },
  test: {environment: 'jsdom', globals: true},
});
