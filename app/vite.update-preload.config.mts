import { fileURLToPath } from 'node:url';

import { defineConfig } from 'vite';

/** Minimal sandbox preload for the dedicated update window. */
export default defineConfig({
  build: {
    outDir: fileURLToPath(new URL('./dist/preload', import.meta.url)),
    emptyOutDir: false,
    sourcemap: true,
    minify: false,
    lib: {
      entry: fileURLToPath(new URL('./src/preload/update.ts', import.meta.url)),
      formats: ['cjs'],
      fileName: () => 'update.js',
    },
    rollupOptions: { external: ['electron'] },
  },
});
