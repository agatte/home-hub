import { fileURLToPath } from 'node:url'
import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

const path = relative => fileURLToPath(new URL(relative, import.meta.url))
const port = 4176

// Standalone Vite entry. Never load the dashboard's proxies or SvelteKit bootstrap.
export default defineConfig({
  root: path('./'),
  publicDir: false,
  envFile: false,
  plugins: [svelte({ configFile: false })],
  resolve: {
    alias: [
      ...['sonos', 'init', 'connection', 'lights', 'lightCommandResults'].map(name => ({
        find: '$lib/stores/' + name + '.js', replacement: path('./simulation.js'),
      })),
      { find: './HueAppHold.svelte', replacement: path('./HoldUnavailable.svelte') },
      { find: '$lib', replacement: path('../../src/lib') },
    ],
  },
  server: {
    host: '127.0.0.1', port, strictPort: true, cors: false,
    fs: { allow: [path('./'), path('../../src/lib'), path('../../node_modules')] },
    headers: {
      'Content-Security-Policy': [
        "default-src 'none'", "script-src 'self'", "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:", "connect-src 'self' ws://127.0.0.1:" + port,
        "form-action 'none'", "base-uri 'none'", "frame-ancestors 'none'",
      ].join('; '),
    },
  },
})
