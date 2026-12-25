import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In dev, /api/* is proxied to Django so there are no CORS headaches and the
// frontend can call a relative base URL (/api).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        secure: false,
      },
      // Chat WebSocket (SYS-32)
      '/ws': {
        target: 'http://127.0.0.1:8000',
        ws: true,
      },
    },
  },
})
