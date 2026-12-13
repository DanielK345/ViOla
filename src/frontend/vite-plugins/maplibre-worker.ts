/**
 * Emits MapLibre's worker into the build output.
 *
 * MapLibre 6 does not reference its worker with a literal
 * `new URL('./worker.mjs', import.meta.url)`, which is the form a bundler can
 * trace. It builds the path at runtime from its own `import.meta.url`:
 *
 *     const self = import.meta.url
 *     const file = self.endsWith('-dev.mjs') ? 'maplibre-gl-worker-dev.mjs' : 'maplibre-gl-worker.mjs'
 *     return new URL(`./${file}`, self).href
 *
 * Rollup cannot see that, so it emits the main chunk and nothing else. The
 * request then hits the SPA fallback and comes back as `index.html` with
 * `Content-Type: text/html` — a 200, which is why the failure does not look like
 * a missing file. The worker never starts and the map never draws a tile.
 *
 * The two files are copied verbatim, unhashed, next to the MapLibre chunk:
 * unhashed because `maplibre-gl-worker.mjs` imports `./maplibre-gl-shared.mjs`
 * by that exact name, and beside the chunk because that is where MapLibre's
 * runtime derivation will look.
 *
 * Dev needs no help from this plugin, but does need `optimizeDeps.exclude`:
 * pre-bundling rewrites `import.meta.url` to a path under `.vite/deps/`, where
 * the worker does not exist either.
 */

import { readFile } from 'node:fs/promises'
import path from 'node:path'
import { createRequire } from 'node:module'

import type { Plugin } from 'vite'

/** Both are needed: the worker is useless without the chunk it imports. */
export const MAPLIBRE_RUNTIME_FILES = ['maplibre-gl-worker.mjs', 'maplibre-gl-shared.mjs'] as const

/** Where the chunk lands by default, if the bundle has no MapLibre chunk to follow. */
export const FALLBACK_ASSET_DIR = 'assets'

/**
 * Directory the worker must sit in: whichever one holds the MapLibre chunk.
 *
 * Following the chunk rather than assuming `assets/` keeps this working if the
 * output layout is ever configured differently.
 */
export function workerOutputDir(bundleFileNames: string[]): string {
  const chunk = bundleFileNames.find(
    (name) => name.includes('maplibre-gl') && name.endsWith('.js'),
  )
  return chunk ? path.posix.dirname(chunk) : FALLBACK_ASSET_DIR
}

export function maplibreWorkerAssets(): Plugin {
  const require = createRequire(import.meta.url)
  return {
    name: 'alosm:maplibre-worker-assets',
    // Dev serves the real files straight out of node_modules.
    apply: 'build',
    async generateBundle(_options, bundle) {
      const directory = workerOutputDir(Object.keys(bundle))
      for (const file of MAPLIBRE_RUNTIME_FILES) {
        const source = await readFile(require.resolve(`maplibre-gl/dist/${file}`), 'utf8')
        this.emitFile({
          type: 'asset',
          fileName: path.posix.join(directory, file),
          source,
        })
      }
    },
  }
}
