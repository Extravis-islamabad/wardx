import path from 'node:path';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv } from 'vite';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  return {
    plugins: [react(), tailwindcss()],
    resolve: { alias: { '@': path.resolve(__dirname, 'src') } },
    server: {
      port: 3741,
      proxy: {
        '/api/v1/sessions/desktop': { target: env.VITE_DESKTOP_PROXY || 'http://localhost:8742', ws: true },
        '/api': env.VITE_API_PROXY || 'http://localhost:8741',
      },
    },
  };
});
