import path from "node:path";
import { defineConfig } from "vitest/config";

export default defineConfig({
  server: {
    // Contract tests read the JSON Schemas the backend generates into <repo>/contracts.
    fs: { allow: [path.resolve(import.meta.dirname, "../..")] },
  },
  resolve: {
    alias: {
      "@": path.resolve(import.meta.dirname, "./src"),
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    restoreMocks: true,
  },
});
