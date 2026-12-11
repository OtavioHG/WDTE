import { defineConfig } from 'vite'

const backend = `http://127.0.0.1:${process.env.WDTE_PORT || '8899'}`

export default defineConfig({
  build: { outDir: '../wdte/static', emptyOutDir: true },
  server: {
    host: '127.0.0.1',
    proxy: { '/api': { target: backend, changeOrigin: true,
      configure(proxy) {
        proxy.on('proxyReq', (request) => {
          request.setHeader('Origin', backend)
        })
      },
    } },
  },
})
