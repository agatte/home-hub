// @vitest-environment node
// @ts-ignore -- Frontend svelte-check has no Node built-in types.
import { readFileSync } from 'node:fs'
// @ts-ignore -- Run the shipped classic worker in a fresh test context.
import { runInNewContext } from 'node:vm'
import { expect, it, vi } from 'vitest'

const source = readFileSync('static/sw.js', 'utf8')
const origin = 'https://example.invalid'
const script = '/_app/immutable/entry/app.123aB-_o.js'
const style = '/_app/immutable/assets/home-surface.ABCD1234.css'

function makeCache() {
  const data = new Map()
  return {
    data,
    match: async request => data.get(request.url)?.clone(),
    put: vi.fn(async (request, response) => { data.set(request.url ?? request, response) }),
    keys: async () => [...data.keys()].map(url => new Request(url)),
    delete: async key => data.delete(key.url),
  }
}

function worker() {
  const listeners = new Map()
  const cache = makeCache()
  const shell = makeCache()
  const caches = {
    open: vi.fn(async name => name === 'home-hub-v4' ? shell : cache),
    keys: async () => ['home-hub-v1', 'home-hub-v3', 'home-hub-v4', 'home-hub-immutable-v1', 'unrelated'],
    delete: vi.fn(),
    match: async (request, options) => options.cacheName === 'home-hub-v4' && shell.match(request),
  }
  const fetch = vi.fn(async request => new Response(request.url, {
    headers: { 'Content-Type': request.url.endsWith('.css') ? 'text/css' : 'text/javascript; charset=utf-8' },
  }))
  const self = {
    location: new URL('/sw.js', origin),
    clients: { claim() {} },
    skipWaiting() {},
    addEventListener: (name, listener) => listeners.set(name, listener),
  }
  runInNewContext(source, { self, caches, fetch, URL })

  async function lifecycle(name) {
    let task
    listeners.get(name)({ waitUntil: promise => { task = promise } })
    await task
  }

  async function load(path, init = {}) {
    /** @type {Promise<unknown>[]} */
    const pending = []
    /** @type {Promise<Response> | undefined} */
    let response
    const request = new Request(new URL(path, origin), init)
    if (path === '/' || path.startsWith('/?') || path === '/settings' || path.endsWith('.html')) {
      Object.defineProperty(request, 'mode', { value: 'navigate' })
    }
    listeners.get('fetch')({
      request,
      respondWith: promise => { response = promise },
      waitUntil: promise => pending.push(promise),
    })
    const result = await response
    await Promise.all(pending)
    return /** @type {Response} */ (result)
  }
  return { load, fetch, cache, caches, data: cache.data, shell, lifecycle }
}

it('reuses scripts and styles on a repeat visit and a dropped connection, but fetches new hashes', async () => {
  const { load, fetch } = worker()
  const files = [script, style, '/_app/immutable/chunks/12_4-abC.js', '/_app/immutable/nodes/0.abcdefgh.js']
  await Promise.all(files.map(file => load(file)))
  expect(fetch).toHaveBeenCalledTimes(4)
  for (const file of files) expect(await (await load(file)).text()).toBe(origin + file)
  expect(fetch).toHaveBeenCalledTimes(4)
  await load('/_app/immutable/nodes/0.BBBBBBBB.js')
  expect(fetch).toHaveBeenCalledTimes(5)
  fetch.mockRejectedValue(new Error('offline'))
  for (const file of files) expect(await (await load(file)).text()).toBe(origin + file)
  await expect(load('/_app/immutable/nodes/0.CCCCCCCC.js')).rejects.toThrow('offline')
})

const html = (body, headers = {}) => new Response(body, { headers: { 'Content-Type': 'text/html', ...headers } })

it('refreshes the installed root through deploys, even when an older navigation finishes late', async () => {
  const { load, fetch, lifecycle } = worker()
  fetch.mockResolvedValueOnce(html('A'))
  await lifecycle('install')
  fetch.mockRejectedValueOnce(new Error('offline'))
  expect(await (await load('/')).text()).toBe('A')

  const slow = /** @type {PromiseWithResolvers<Response>} */ (Promise.withResolvers())
  fetch.mockReturnValueOnce(slow.promise).mockResolvedValueOnce(html('B'))
  const old = load('/')
  expect(await (await load('/')).text()).toBe('B')
  slow.resolve(html('A'))
  await old
  fetch.mockResolvedValueOnce(new Response('', { status: 503 })).mockRejectedValueOnce(new Error('offline'))
  expect((await load('/')).status).toBe(503)
  expect(await (await load('/')).text()).toBe('B')
  fetch.mockResolvedValueOnce(html('C'))
  expect(await (await load('/')).text()).toBe('C')
})

it('does not persist redirects, non-HTML or explicitly controlled roots during install or refresh', async () => {
  const { load, fetch, lifecycle, shell } = worker()
  const redirect = html('redirected')
  Object.defineProperty(redirect, 'redirected', { value: true })
  for (const response of [redirect, html('private', { 'Cache-Control': 'no-store' }), new Response('not HTML')]) {
    fetch.mockResolvedValueOnce(response).mockResolvedValueOnce(response)
    await lifecycle('install')
    expect(await load('/')).toBe(response)
  }
  expect(shell.put).not.toHaveBeenCalled()
  shell.put.mockRejectedValueOnce(new Error('storage full'))
  fetch.mockResolvedValueOnce(html('online'))
  expect(await (await load('/')).text()).toBe('online')
})

it('leaves mutable and live data, other origins and explicit cache bypasses alone', async () => {
  const { load, fetch, caches } = worker()
  for (const path of ['/?auth=test', '/settings', '/index.html', '/api/lights', '/health', '/ws', '/static/tts/a.mp3', '/_app/version.json',
    '/_app/immutable/entry/app.js', script + '?v=1', 'https://other.invalid' + script]) {
    expect(await load(path)).toBeUndefined()
  }
  for (const init of [{ method: 'POST' }, { cache: 'no-store' }, { cache: 'reload' },
    { headers: { Range: 'bytes=0-10' } }, { headers: { 'Cache-Control': 'no-cache' } },
    { headers: { Authorization: 'synthetic' } }]) {
    expect(await load(script, init)).toBeUndefined()
    expect(await load('/', init)).toBeUndefined()
  }
  expect(fetch).not.toHaveBeenCalled()
  expect(caches.open).not.toHaveBeenCalled()
})

it('does not preserve failures, redirects, HTML fallbacks or explicit response policies', async () => {
  const { load, fetch, data } = worker()
  const js = { 'Content-Type': 'application/javascript' }
  const redirect = new Response('', { headers: js })
  Object.defineProperty(redirect, 'redirected', { value: true })
  for (const response of [redirect, new Response('', { status: 404, headers: js }),
    new Response('', { headers: { 'Content-Type': 'text/html' } }),
    new Response('', { headers: { ...js, 'Cache-Control': 'no-store' } })]) {
    fetch.mockResolvedValueOnce(response)
    expect(await load(script)).toBe(response)
  }
  expect(data.size).toBe(0)
})

it('delivers a successful fetch even when storage is unavailable or full', async () => {
  const { load, cache, caches } = worker()
  caches.open.mockRejectedValueOnce(new Error('no storage'))
  expect(await (await load(script)).text()).toBe(origin + script)
  cache.put.mockRejectedValueOnce(new Error('quota'))
  expect(await (await load(script)).text()).toBe(origin + script)
})

it('keeps shared hits without rewriting them while retiring older build files', async () => {
  const { load, data, cache, lifecycle, caches } = worker()
  await load(script)
  for (let build = 0; build < 7; build++) {
    await load(script)
    await Promise.all(Array.from({ length: 45 }, (_, i) =>
      load('/_app/immutable/chunks/' + String(build * 45 + i).padStart(8, '0') + '.js')))
  }
  expect(data.size).toBe(256)
  expect(data.has(origin + '/_app/immutable/chunks/00000000.js')).toBe(false)
  expect(data.has(origin + script)).toBe(true)
  expect(cache.put).toHaveBeenCalledTimes(316)
  await lifecycle('activate')
  expect(caches.delete.mock.calls).toEqual([['home-hub-v1'], ['home-hub-v3']])
})

it('pauses new asset writes if the worker cannot trim its own cache', async () => {
  const { load, cache } = worker()
  cache.keys = async () => { throw new Error('storage unavailable') }
  await load(script)
  expect(await (await load(style)).text()).toBe(origin + style)
  expect(cache.put).toHaveBeenCalledTimes(1)
})
