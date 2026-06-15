import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The dev server proxies API + WebSocket calls to the FastAPI backend on :8000,
// so the React app uses same-origin relative URLs (no CORS dance needed).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/state': 'http://127.0.0.1:8000',
      '/control': 'http://127.0.0.1:8000',
      '/events': { target: 'http://127.0.0.1:8000', ws: true },
    },
  },
})
