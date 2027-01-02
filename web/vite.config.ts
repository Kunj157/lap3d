import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  base: './', // works on GitHub Pages under /lap3d/
  plugins: [react()],
  build: { chunkSizeWarningLimit: 700 }, // three.js alone has about 600 KB
  test: { include: ['src/**/*.test.ts'] }, // e2e/ belongs to Playwright
})
