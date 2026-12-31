import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import { apiGet, apiPost, apiPut } from '$lib/api.js'
import { activateScene } from '$lib/stores/init.js'
import SceneBrowser from '$lib/components/SceneBrowser.svelte'
import AtlasSceneBrowser from '$lib/components/QuietAtlasSceneBrowser.svelte'

vi.mock('$lib/api.js', () => ({
  apiGet: vi.fn(), apiPost: vi.fn(), apiPut: vi.fn(), apiDelete: vi.fn(),
}))
vi.mock('$lib/stores/init.js', () => ({ activateScene: vi.fn() }))

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(apiGet).mockImplementation((url) => Promise.resolve(
    url === '/api/scenes' ? { scenes: [] } : { effects: [] }
  ))
})

describe('SceneBrowser provenance and fetch states', () => {
  it('shows loading instead of empty results while each request is pending', async () => {
    vi.mocked(apiGet).mockReturnValue(new Promise(() => {}))
    render(SceneBrowser)
    expect(vi.mocked(apiGet).mock.calls).toEqual([['/api/scenes'], ['/api/scenes/effects']])
    expect(screen.getByText('Loading scenes…')).toBeInTheDocument()
    expect(screen.queryByText(/No scenes returned/)).not.toBeInTheDocument()
    await fireEvent.click(screen.getByRole('button', { name: 'Effects' }))
    expect(screen.getByText('Loading effects…')).toBeInTheDocument()
    expect(screen.queryByText('No effects returned')).not.toBeInTheDocument()
  })

  it('labels provenance, preserves bridge grouping and uses existing activation paths', async () => {
    vi.mocked(apiGet).mockResolvedValue({ scenes: [
      { id: 'relax', name: 'Relax', display_name: 'Relax', source: 'preset', category: 'cozy' },
      { id: 'custom_1', name: 'Mine', display_name: 'Mine', source: 'custom', category: 'custom' },
      { id: 'bridge-a', name: 'Dusk', source: 'bridge', status: 'active' },
      { id: 'bridge-b', name: 'Dusk', source: 'bridge', status: 'inactive' },
    ], effects: [] })
    render(SceneBrowser)
    await screen.findByText('HomeHub preset')
    expect(screen.getByText('HomeHub custom')).toBeInTheDocument()
    expect(apiPost).not.toHaveBeenCalled()
    expect(activateScene).not.toHaveBeenCalled()
    await fireEvent.click(screen.getByRole('button', { name: 'Relax HomeHub preset' }))
    expect(apiPost).toHaveBeenCalledWith('/api/scenes/relax/activate', {})
    await fireEvent.click(screen.getByRole('button', { name: 'Hue Scenes' }))
    expect(screen.getByText(/Freshness and bridge reachability are unknown/)).toBeInTheDocument()
    expect(screen.getAllByText('Dusk')).toHaveLength(1)
    await fireEvent.click(screen.getByRole('button', { name: 'Dusk Hue bridge' }))
    expect(vi.mocked(activateScene).mock.calls).toEqual([['bridge-a'], ['bridge-b']])
  })

  it('reports a scene request failure and recovers through a read-only retry', async () => {
    vi.mocked(apiGet).mockRejectedValueOnce(new Error('offline'))
    render(SceneBrowser)
    await screen.findByRole('alert')
    expect(screen.queryByText(/No scenes returned/)).not.toBeInTheDocument()
    await fireEvent.click(screen.getByRole('button', { name: 'Retry scenes' }))
    await screen.findByText('No scenes returned for this category')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(apiPost).not.toHaveBeenCalled()
  })

  it('treats malformed effects as a fetch failure without inferring bridge connectivity', async () => {
    vi.mocked(apiGet).mockImplementation((url) => Promise.resolve(
      url === '/api/scenes' ? { scenes: [] } : {}
    ))
    render(SceneBrowser)
    await fireEvent.click(screen.getByRole('button', { name: 'Effects' }))
    await screen.findByRole('alert')
    expect(screen.queryByText(/not connected/)).not.toBeInTheDocument()
    expect(screen.queryByText('No effects returned')).not.toBeInTheDocument()
    vi.mocked(apiGet).mockResolvedValue({ effects: [] })
    await fireEvent.click(screen.getByRole('button', { name: 'Retry effects' }))
    await screen.findByText('No effects returned')
  })
})

describe.each(['Classic', 'Quiet Atlas'])('%s custom scene editor', browser => {
  it.each(['confirmed', 'failed'])('keeps the draft selected while a %s save settles', async outcome => {
    const gate = Promise.withResolvers()
    const scenes = [
      { id: 7, name: 'Dusk', light_states: { '1': { on: true, bri: 60 } } },
      { id: 8, name: 'Dawn', light_states: { '2': { on: true, bri: 90 } } },
    ]
    const cards = () => scenes.map(({ id, name }) => ({
      id: 'custom_' + id, source: 'custom', category: 'custom', name, display_name: name,
    }))
    let reads = 0
    vi.mocked(apiGet).mockImplementation(async path => {
      if (path === '/api/scenes/custom') {
        reads++
        return { scenes: structuredClone(scenes) }
      }
      return path === '/api/scenes' ? { scenes: cards() } : { available: true, effects: [] }
    })
    vi.mocked(apiPut).mockImplementation(async (_, body) => {
      await gate.promise
      if (outcome === 'failed') throw new Error('untrusted detail')
      scenes[0].name = /** @type {{ name: string }} */ (body).name
      return { status: 'ok', id: 7 }
    })

    if (browser === 'Classic') render(SceneBrowser)
    else render(AtlasSceneBrowser, { functional: true, connected: true, sceneList: cards() })
    const [dusk, dawn] = await screen.findAllByRole('button', { name: 'Edit scene' })
    const create = screen.getByRole('button', { name: browser === 'Classic' ? 'New' : 'New custom scene' })
    await fireEvent.click(dusk)
    await fireEvent.input(await screen.findByDisplayValue('Dusk'), { target: { value: 'Revised Dusk' } })
    await fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    const locked = [create, dawn, dusk].map(button => button.hasAttribute('disabled'))
    await fireEvent.click(dawn)
    await fireEvent.click(dusk)
    gate.resolve(null)
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Saving...' })).toBeNull())

    // Previously the second visit could submit the pre-commit draft, undoing the rename.
    if (outcome === 'confirmed' && screen.queryByDisplayValue('Dusk')) {
      await fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    }
    expect.soft(scenes[0].name).toBe(outcome === 'confirmed' ? 'Revised Dusk' : 'Dusk')
    expect.soft(apiPut).toHaveBeenCalledExactlyOnceWith('/api/scenes/custom/7', expect.objectContaining({ name: 'Revised Dusk' }))
    expect.soft(reads).toBe(1)
    expect.soft(locked).toEqual([true, true, true])
    if (outcome === 'failed') {
      expect(screen.getByRole('alert')).toHaveTextContent(/save unconfirmed/i)
      expect(screen.getByRole('textbox', { name: 'Scene name' })).toHaveValue('Revised Dusk')
      await fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    }
    expect(screen.queryByRole('textbox', { name: 'Scene name' })).toBeNull()
    expect(create).toBeEnabled()
    await fireEvent.click(dawn)
    expect(await screen.findByDisplayValue('Dawn')).toBeEnabled()
  })
})
