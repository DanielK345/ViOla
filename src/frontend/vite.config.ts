import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'

import { maplibreWorkerAssets } from './vite-plugins/maplibre-worker.ts'

// Keep private settings outside the client. Only the public browser key is bundled.
const repoRoot = path.resolve(import.meta.dirname, '../..')

export default defineConfig(({ mode }) => {
  const root = loadEnv(mode, repoRoot, ['APP_PORT', 'VITE_GOONG_MAPTILES_KEY'])
  const port = Number(root.APP_PORT || 8000)
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Invalid APP_PORT')
  const target = `http://127.0.0.1:${port}`
  const key = 'VITE_GOONG_MAPTILES_KEY'
  const mapKey = loadEnv(mode, import.meta.dirname, key)[key] || root[key] || ''

  return {
    cacheDir: `node_modules/.vite/${mode}`,
    plugins: [react(), tailwindcss(), maplibreWorkerAssets()],
    optimizeDeps: { exclude: ['maplibre-gl'] },
    resolve: {
      alias: { '@': path.resolve(import.meta.dirname, './src') },
    },
    define: {
      'import.meta.env.VITE_GOONG_MAPTILES_KEY': JSON.stringify(mapKey),
      ...(mode === 'fake' ? { 'import.meta.env.VITE_API_MODE': JSON.stringify('fake') } : {}),
    },
    server: {
      host: '127.0.0.1',
      port: 5175,
      proxy: {
        '/api': { target, changeOrigin: true },
        '/health': { target, changeOrigin: true },
        '/ready': { target, changeOrigin: true },
        '/ws': { target: `ws://127.0.0.1:${port}`, ws: true },
      },
    },
  }
})
