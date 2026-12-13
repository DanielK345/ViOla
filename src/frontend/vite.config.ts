import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'

import { maplibreWorkerAssets } from './vite-plugins/maplibre-worker.ts'

// Same three plugins as v1, for the same reason: `maplibreWorkerAssets` copies
// MapLibre's worker into the build — see that file for why no bundler emits it
// on its own.
//
// `--mode fake` pins `VITE_API_MODE` here rather than through an env file,
// because Vite loads `.env.local` in every mode.
//
// Port 5175, not 5173/5174: v0 and v1 keep theirs so all three run at once.
export default defineConfig(({ mode }) => ({
  plugins: [react(), tailwindcss(), maplibreWorkerAssets()],
  optimizeDeps: {
    exclude: ['maplibre-gl'],
  },
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, './src'),
    },
  },
  define:
    mode === 'fake' ? { 'import.meta.env.VITE_API_MODE': JSON.stringify('fake') } : {},
  server: {
    host: '127.0.0.1',
    port: 5175,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/health': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/ready': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://127.0.0.1:8000',
        ws: true,
      },
    },
  },
}))
