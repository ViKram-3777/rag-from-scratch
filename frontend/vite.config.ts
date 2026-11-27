import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const backend = 'http://localhost:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: { '/api': backend, '/docs': backend, '/openapi.json': backend },
  },
  test: { environment: 'jsdom', globals: true, setupFiles: './src/test/setup.ts', css: false },
})