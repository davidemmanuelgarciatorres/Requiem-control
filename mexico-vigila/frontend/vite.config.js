import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

// Modo "static": compila para GitHub Pages / Cloudflare Pages sin servidor, leyendo JSON exportados
// por scripts/export_static.py. Las funciones que requieren servidor (reportes, panel) se desactivan con aviso.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  const apiOrigin = env.VITE_API_URL ? new URL(env.VITE_API_URL).origin : '';
  return {
    base: './',
    plugins: [
      react(),
      {
        name: 'csp-api-origin',
        // En desarrollo Vite inyecta scripts en línea; la CSP estricta se aplica solo al compilar.
        transformIndexHtml: (html, ctx) =>
          ctx.server
            ? html.replace(/<meta\s+http-equiv="Content-Security-Policy"[\s\S]*?\/>/, '')
            : html.replace('%MV_API_ORIGIN%', apiOrigin),
      },
    ],
    server: { port: 5173, proxy: { '/api': 'http://127.0.0.1:8000' } },
    preview: { proxy: { '/api': 'http://127.0.0.1:8000' } },
    build: { sourcemap: false, chunkSizeWarningLimit: 700 },
    test: {
      environment: 'jsdom',
      setupFiles: ['./src/__tests__/setup.js'],
      include: ['src/**/*.test.{js,jsx}'],
      css: false,
    },
  };
});
