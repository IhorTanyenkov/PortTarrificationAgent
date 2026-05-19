import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const API_TARGET = process.env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8787';

export default defineConfig({
  plugins: [react()],
  cacheDir: '../.vite-cache',
  server: {
    host: '0.0.0.0',
    proxy: {
      '/api': {
        target: API_TARGET,
        changeOrigin: true,
      },
    },
    allowedHosts: ['porttariff.ngrok.app', '.ngrok.app', '.ngrok-free.app'],
  },
});
