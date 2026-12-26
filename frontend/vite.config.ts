import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Dev: the API is proxied so the refresh cookie is same-origin.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/api': { target: process.env.VITE_API_TARGET || 'http://localhost:9000', changeOrigin: false } },
  },
});
