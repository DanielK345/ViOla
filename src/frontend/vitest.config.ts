import { defineConfig } from 'vitest/config'
import path from 'node:path'

// No React plugin: `jsx: "react-jsx"` in tsconfig is enough for the transform,
// and Fast Refresh has no meaning in a test run. Pulling the plugin in here also
// clashes the app's Vite with Vitest's nested copy at typecheck time.
//
// Most tests cover pure policy/formatting modules and run in `node`. The few
// that render a component opt into `jsdom` with a `@vitest-environment` pragma,
// so the fast majority is not slowed down by a DOM they never touch.
export default defineConfig({
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, './src'),
    },
  },
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts', 'src/**/*.test.tsx', 'vite-plugins/**/*.test.ts'],
  },
})
