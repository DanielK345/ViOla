/**
 * Cover for the MapLibre stylesheet import.
 *
 * Worth a test for the same reason `vite-plugins/maplibre-worker.test.ts` is:
 * the failure mode is silent. Nothing throws, nothing logs, the map draws its
 * tiles and its route line — only the markers are wrong, because
 * `.maplibregl-marker` is where MapLibre declares `position: absolute`. Without
 * the stylesheet the pins fall back to `static`, the `transform` that carries
 * them to their coordinates has nothing to offset from, and «Đón» and «Đến»
 * both pile up in the corner of the map. It reads as the map having lost the
 * addresses rather than as a missing import.
 *
 * That is what shipped: `web-v1/src/main.tsx` has always had this line and
 * `web-v2` never did.
 *
 * Read off the source rather than the runtime — a side-effect CSS import leaves
 * nothing to assert on in jsdom, which computes no layout at all.
 */

import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

const source = (name: string) =>
  readFileSync(fileURLToPath(new URL(name, import.meta.url)), 'utf8')

describe('the app entry point', () => {
  it("imports MapLibre's stylesheet, without which the pins lose their place", () => {
    expect(source('./main.tsx')).toContain("import 'maplibre-gl/dist/maplibre-gl.css'")
  })
})
