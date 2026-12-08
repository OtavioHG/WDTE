import { defineConfig } from 'vite'

export default defineConfig({
  build: { outDir: '../wdte/static', emptyOutDir: true },
  server: {
    host: '127.0.0.1',
    proxy: { '/api': { target: 'http://127.0.0.1:8765', changeOrigin: true,
      configure(proxy) {
        proxy.on('proxyReq', (request) => {
          request.setHeader('Origin', 'http://127.0.0.1:8765')
        })
      },
    } },
  },
})
