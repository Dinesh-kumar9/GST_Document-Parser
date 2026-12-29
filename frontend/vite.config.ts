import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  build: { assetsInlineLimit: 0 }, // the backend allows only fonts and pictures that are separate files
  server: {
    host: 'localhost',
    port: 5173,
    // Keep the browser's own host name: the backend refuses requests that seem to come from another site.
    proxy: { '/api': { target: 'http://localhost:8010', changeOrigin: false } },
  },
  test: { environment: 'jsdom' },
})
