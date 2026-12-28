import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// The built site is served from a GitHub Pages project path.
export default defineConfig({
  base: '/FallbackVerdict/',
  plugins: [react()],
  build: {
    target: 'es2020',
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    css: true,
    restoreMocks: true,
  },
});
