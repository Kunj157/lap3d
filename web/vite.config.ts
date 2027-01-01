import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  base: './', // works on GitHub Pages under /lap3d/
  plugins: [react()],
  build: { chunkSizeWarningLimit: 900 },
})
