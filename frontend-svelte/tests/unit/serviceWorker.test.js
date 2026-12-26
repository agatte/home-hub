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

function worker() {
  const listeners = new Map()
  const data = new Map()
  const cache = {
    match: async request => data.get(request.url)?.clone(),
    put: async (request, response) => { data.set(request.url, response) },
    keys: async () => [...data.keys()],
    delete: async key => data.delete(key),
  }
  const caches = {
    open: vi.fn(async () => cache),
    keys: async () => ['home-hub-v1', 'home-hub-v3', 'home-hub-immutable-v1', 'unrelated'],
    delete: vi.fn(),
    match: vi.fn(async () => new Response('installed shell')),
  }
  const fetch = vi.fn(async request => new Response(request.url, {
    headers: { 'Content-Type': request.url.endsWith('.css') ? 'text/css' : 'text/javascript; charset=utf-8' },
  }))
  const self = {
    location: new URL('/sw.js', origin),
    clients: { claim() {} },
    addEventListener: (name, listener) => listeners.set(name, listener),
  }
  runInNewContext(source, { self, caches, fetch, URL })

  async function load(path, init = {}) {
    /** @type {Promise<unknown>[]} */
    const pending = []
    /** @type {Promise<Response> | undefined} */
    let response
    listeners.get('fetch')({
      request: new Request(new URL(path, origin), init),
      respondWith: promise => { response = promise },
      waitUntil: promise => pending.push(promise),
    })
    const result = await response
    await Promise.all(pending)
    return /** @type {Response} */ (result)
  }
  return { load, fetch, cache, caches, data, listeners }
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

it('keeps HTML network-first and falls back to the installed shell only on failure', async () => {
  const { load, fetch, caches } = worker()
  expect(await (await load('/')).text()).toBe(origin + '/')
  fetch.mockRejectedValue(new Error('offline'))
  expect(await (await load('/')).text()).toBe('installed shell')
  expect(caches.match).toHaveBeenCalledTimes(1)
})

it('leaves mutable and live data, other origins and explicit cache bypasses alone', async () => {
  const { load, fetch, caches } = worker()
  for (const path of ['/api/lights', '/health', '/ws', '/static/tts/a.mp3', '/_app/version.json',
    '/_app/immutable/entry/app.js', script + '?v=1', 'https://other.invalid' + script]) {
    expect(await load(path)).toBeUndefined()
  }
  for (const init of [{ method: 'POST' }, { cache: 'no-store' }, { cache: 'reload' },
    { headers: { Range: 'bytes=0-10' } }, { headers: { 'Cache-Control': 'no-cache' } },
    { headers: { Authorization: 'synthetic' } }]) {
    expect(await load(script, init)).toBeUndefined()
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
  cache.put = async () => { throw new Error('quota') }
  expect(await (await load(script)).text()).toBe(origin + script)
})

it('bounds old deploys and leaves unrelated caches untouched on activation', async () => {
  const { load, data, listeners, caches } = worker()
  for (let i = 0; i < 256; i++) data.set('old-' + i, null)
  await Promise.all([load(script), load(style)])
  expect(data.size).toBe(256)
  expect(data.has('old-0')).toBe(false)
  expect(data.has(origin + style)).toBe(true)
  let activation
  listeners.get('activate')({ waitUntil: promise => { activation = promise } })
  await activation
  expect(caches.delete.mock.calls).toEqual([['home-hub-v1']])
})
