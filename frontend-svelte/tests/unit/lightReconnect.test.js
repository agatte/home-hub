import { render, screen } from '@testing-library/svelte'
import { tick } from 'svelte'
import { get } from 'svelte/store'
import RoomControls from '$lib/components/QuietAtlasRoomControls.svelte'
import { expect, it, vi } from 'vitest'
import { initStores } from '$lib/stores/init.js'
import { lights } from '$lib/stores/lights.js'
import { apiGet } from '$lib/api.js'

const socket = vi.hoisted(() => ({
  send: vi.fn((_type, _data) => true),
  connection: (connected) => { throw new Error('Socket not initialized') },
  message: (event) => { throw new Error('Socket not initialized') },
}))
vi.mock('$lib/api.js', () => ({ apiGet: vi.fn() }))
vi.mock('$lib/ws.js', () => ({
  HubSocket: class {
    constructor(message, connection) { Object.assign(socket, { message, connection }) }
    send = socket.send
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

it('discards canceled drags and waits for a light report even after a matching receipt', async ({ onTestFinished }) => {
  vi.mocked(apiGet).mockResolvedValue(null)
  onTestFinished(initStores())
  socket.connection(true)
  socket.message({ type: 'connection_status', data: { hue: true, light_command_results: true } })
  const lamp = { light_id: '1', name: 'Lamp', reachable: true, on: false, bri: 90, hue: 8000, sat: 140 }
  socket.message({ type: 'light_update', data: { ...lamp } })
  const reports = vi.fn()
  onTestFinished(lights.subscribe(reports))
  render(RoomControls, { room: 'living', id: 'fixture' })
  const surface = screen.getByRole('button', { name: 'Lamp (off)' })
  surface.setPointerCapture = vi.fn()
  surface.releasePointerCapture = vi.fn()
  surface.getBoundingClientRect = () => new DOMRect(0, 0, 253, 40)
  const touch = (type, clientX) => surface.dispatchEvent(Object.assign(
    new Event(type, { bubbles: true, cancelable: true }),
    { pointerId: 8, pointerType: 'touch', clientX },
  ))
  const drag = async () => {
    touch('pointerdown', 175)
    touch('pointermove', 3)
    await tick()
    expect(screen.getByText('2%')).toBeInTheDocument()
    expect(socket.send).not.toHaveBeenCalled()
  }
  const receipt = async (command_id, status, light_id = '1') => {
    socket.message({ type: 'light_command_result', data: { command_id, light_id, status } })
    await tick()
  }

  await drag()
  touch('pointercancel', 3)
  touch('pointerup', 3)
  await tick()
  expect(screen.getByText('Off')).toBeInTheDocument()
  expect(socket.send).not.toHaveBeenCalled()

  await drag()
  touch('pointerup', 3)
  await tick()
  expect(socket.send).toHaveBeenCalledTimes(1)
  expect(socket.send).toHaveBeenCalledWith('light_command', {
    light_id: '1', intent: 'individual_fixture', command_id: expect.any(String), on: true, bri: 4,
  })
  const first = socket.send.mock.calls[0][1].command_id
  expect(screen.getByRole('status')).toHaveTextContent('Changing light')
  await receipt(first, 'acknowledged', '2')
  expect(surface).toBeDisabled()
  await receipt(first, 'denied')
  expect(screen.getByRole('status')).toHaveTextContent('Light change blocked')

  screen.getByRole('button', { name: 'Turn on' }).click()
  await tick()
  expect(socket.send).toHaveBeenCalledTimes(2)
  const second = socket.send.mock.calls[1][1].command_id
  await receipt(first, 'acknowledged')
  expect(surface).toBeDisabled()
  await receipt(second, 'acknowledged')
  expect(surface).toBeEnabled()
  expect(screen.queryByRole('status')).toBeNull()
  expect(screen.getByText('Off')).toBeInTheDocument()
  expect(reports).toHaveBeenCalledTimes(1)
  expect(get(lights)).toEqual({ 1: lamp })

  socket.message({ type: 'light_update', data: { ...lamp, on: true } })
  await tick()
  expect(screen.getByRole('button', { name: 'Turn off' })).toBeEnabled()
  expect(reports).toHaveBeenCalledTimes(2)
})
