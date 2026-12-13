/**
 * Cover for the MapLibre worker emit.
 *
 * This one is worth a test because its failure mode is silent: the missing
 * worker request is answered by the SPA fallback with `index.html` and a 200,
 * so nothing in the build log or the network panel reads as an error — the map
 * simply never draws a tile.
 */

import { describe, expect, it } from 'vitest'

import {
  FALLBACK_ASSET_DIR,
  MAPLIBRE_RUNTIME_FILES,
  maplibreWorkerAssets,
  workerOutputDir,
} from './maplibre-worker'

interface EmittedFile {
  type: 'asset'
  fileName: string
  source: string
}

/** Runs the plugin's `generateBundle` against a stand-in bundle. */
async function emitFor(bundleFileNames: string[]): Promise<EmittedFile[]> {
  const plugin = maplibreWorkerAssets()
  const emitted: EmittedFile[] = []
  const bundle = Object.fromEntries(bundleFileNames.map((name) => [name, {}]))
  const hook = plugin.generateBundle as unknown as (
    this: { emitFile: (file: EmittedFile) => void },
    options: unknown,
    bundle: unknown,
  ) => Promise<void>
  await hook.call({ emitFile: (file) => emitted.push(file) }, {}, bundle)
  return emitted
}

describe('workerOutputDir', () => {
  it('follows the MapLibre chunk wherever the build put it', () => {
    expect(workerOutputDir(['assets/index-abc.js', 'assets/maplibre-gl-DfG36iXH.js'])).toBe('assets')
    expect(workerOutputDir(['static/js/maplibre-gl-xyz.js'])).toBe('static/js')
  })

  it('does not mistake a stylesheet for the chunk', () => {
    expect(workerOutputDir(['css/maplibre-gl-abc.css'])).toBe(FALLBACK_ASSET_DIR)
  })

  it('falls back to the default asset directory when there is no chunk', () => {
    expect(workerOutputDir(['assets/index-abc.js'])).toBe(FALLBACK_ASSET_DIR)
  })
})

describe('maplibreWorkerAssets', () => {
  it('emits the worker and the chunk it imports', async () => {
    const emitted = await emitFor(['assets/index-abc.js', 'assets/maplibre-gl-DfG36iXH.js'])

    expect(emitted.map((file) => file.fileName)).toEqual(
      MAPLIBRE_RUNTIME_FILES.map((file) => `assets/${file}`),
    )
    for (const file of emitted) {
      // Real JavaScript from the package, not an empty placeholder.
      expect(file.source.length).toBeGreaterThan(1000)
      expect(file.source).toContain('MapLibre')
    }
  })

  it('emits the worker unhashed, because it is imported by name', async () => {
    // `maplibre-gl-worker.mjs` does `import ... from "./maplibre-gl-shared.mjs"`,
    // so a content hash in either filename breaks the pair.
    const emitted = await emitFor(['assets/maplibre-gl-DfG36iXH.js'])
    const worker = emitted.find((file) => file.fileName.endsWith('maplibre-gl-worker.mjs'))

    expect(worker).toBeDefined()
    expect(worker?.source).toContain('./maplibre-gl-shared.mjs')
    expect(emitted.some((file) => file.fileName.endsWith('assets/maplibre-gl-shared.mjs'))).toBe(
      true,
    )
  })

  it('puts the worker beside the chunk that will look for it', async () => {
    const emitted = await emitFor(['static/maplibre-gl-DfG36iXH.js'])
    expect(emitted.every((file) => file.fileName.startsWith('static/'))).toBe(true)
  })
})
