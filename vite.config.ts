import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig({
  plugins: [react()],
  server: { watch: { ignored: ['**/.local/**','**/test-results/**','**/playwright-report/**','**/assets/blender/**','**/docs/**'] }, proxy: { '/api': { target: process.env.PAPER2LAB_API_TARGET || 'http://127.0.0.1:8000', changeOrigin: true } } },
  build: { chunkSizeWarningLimit: 1200 },
});
