import { get } from 'svelte/store'
import { expect, it, vi } from 'vitest'
import { initStores } from '$lib/stores/init.js'
import { lights } from '$lib/stores/lights.js'
import { apiGet } from '$lib/api.js'

const socket = vi.hoisted(() => ({
  connection: (connected) => { throw new Error('Socket not initialized') },
  message: (event) => { throw new Error('Socket not initialized') },
}))
vi.mock('$lib/api.js', () => ({ apiGet: vi.fn() }))
vi.mock('$lib/ws.js', () => ({
  HubSocket: class {
    constructor(message, connection) { Object.assign(socket, { message, connection }) }
    connect() { socket.connection(false) }
    close() {}
  },
}))

it('merges only missing rows from the current connection and revokes late snapshots', async () => {
  const reads = []
  vi.mocked(apiGet).mockImplementation(path => path === '/api/lights'
    ? new Promise(resolve => reads.push(resolve))
    : Promise.resolve(null))
  const three = { light_id: '3', on: true, reachable: true }
  const four = { light_id: '4', on: true, reachable: true }
  const stop = initStores()
  socket.connection(true)
  socket.message({ type: 'light_update', data: { ...three, on: false } })
  reads[0]([three, four])
  await Promise.resolve()
  expect(get(lights)).toEqual({ 3: { ...three, on: false }, 4: four })
  socket.connection(false)
  socket.connection(true)
  expect(get(lights)).toEqual({})
  socket.connection(false)
  socket.connection(true)
  reads[1]([four])
  await Promise.resolve()
  expect(get(lights)).toEqual({})
  stop()
  reads[2]([three])
  await Promise.resolve()
  expect(get(lights)).toEqual({})
})
