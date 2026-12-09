/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  // MEETIQ_API_URL (shell or frontend/.env.local) overrides the backend address for the proxy.
  const env = loadEnv(mode, process.cwd(), '')
  return {
    plugins: [react(), tailwindcss()],
    server: {
      // The backend binds to loopback; the dev server proxies API calls so no CORS is needed.
      proxy: { '/api': env.MEETIQ_API_URL || 'http://127.0.0.1:8000' },
    },
    test: { environment: 'node', include: ['src/**/*.test.{ts,tsx}'] },
  }
})
