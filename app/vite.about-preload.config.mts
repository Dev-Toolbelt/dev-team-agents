import { fileURLToPath } from 'node:url';

import { defineConfig } from 'vite';

/** Dedicated sandbox preload for the About window, kept separate from the main app bridge. */
export default defineConfig({
  build: {
    outDir: fileURLToPath(new URL('./dist/preload', import.meta.url)),
    emptyOutDir: false,
    sourcemap: true,
    minify: false,
    lib: {
      entry: fileURLToPath(new URL('./src/preload/about.ts', import.meta.url)),
      formats: ['cjs'],
      fileName: () => 'about.js',
    },
    rollupOptions: { external: ['electron'] },
  },
});
