import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import { tick } from 'svelte'
import { get } from 'svelte/store'
import * as api from '$lib/api.js'
import SceneApply from '$lib/components/QuietAtlasSceneApply.svelte'
import SceneTools from '$lib/components/QuietAtlasSceneTools.svelte'
import Lighting from '$lib/components/QuietAtlasLightingExperience.svelte'
import Editor from '$lib/components/CustomSceneEditor.svelte'
import Off from '$lib/components/QuietAtlasAllOff.svelte'
import { reviewSceneDraft } from '$lib/quietAtlas/controlDraft.js'
import { receiveAmbientContext, resetAmbientContext } from '$lib/quietAtlas/ambient.js'
import { connected, deviceStatus } from '$lib/stores/connection.js'
import { lights } from '$lib/stores/lights.js'
import { errors } from '$lib/stores/errors.js'

const preset = { id: 'reading', display_name: 'Reading', source: 'preset', lights: { '1': { on: true, bri: 90 } } }
const scene = reviewSceneDraft(preset.id, [preset], { connected: true, loading: false, error: '' })
const inventory = { scenes: [preset], hue_valid_for_ms: 60000 }
const effects = { available: true, effects: [{ name: 'candle', display_name: 'Candle' }] }
const saved = { name: 'Dusk', id: 7, category: 'custom', light_states: preset.lights }
const unrelated = [{ id: -1, message: 'Other request' }]
const button = name => screen.getByRole('button', { name })
const press = async name => fireEvent.click(await screen.findByRole('button', { name }))
const writes = () => requests.mock.calls.filter(([, init]) => init?.method && init.method !== 'GET')
const denied = (status = 403) => new Response('private server detail', { status })

// Exercise the real request wrapper and its per-request toast. All traffic
// terminates in this synthetic response table.
const replies = new Map()
const requests = vi.fn(async (path, init) => {
  const reply = replies.get((init?.method ?? 'GET') + ' ' + path)
  if (reply === undefined) throw new Error('Unexpected request')
  if (typeof reply === 'function') return reply()
  return reply instanceof Response ? reply : Response.json(reply)
})

beforeEach(() => {
  requests.mockClear()
  replies.clear()
  replies.set('GET /api/scenes', inventory)
  replies.set('GET /api/scenes/effects', effects)
  replies.set('GET /api/scenes/custom', { scenes: [saved] })
  replies.set('GET /api/lights', [])
  vi.stubGlobal('fetch', requests)
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
  connected.set(true)
  deviceStatus.set({ hue: true, sonos: true, light_command_results: true })
  receiveAmbientContext({ house_state: 'home' })
  errors.set([...unrelated])
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  connected.set(false)
  deviceStatus.set({ hue: false, sonos: false })
  resetAmbientContext()
  lights.set({})
  errors.set([])
})

function safeFeedback() {
  expect(document.body).not.toHaveTextContent('private')
  expect(get(errors)).toEqual(unrelated)
}

it.each(['Apply scene', 'Try for 30 seconds'])('distinguishes a failed scene check from a write for %s', async action => {
  replies.set('GET /api/scenes', denied(503))
  if (action === 'Apply scene') render(SceneApply, { scene, connected: true })
  else render(SceneTools, { scene, connected: true })
  await press(action)
  await waitFor(() => expect(button(action)).toBeEnabled())
  expect(writes()).toHaveLength(0)
  expect(document.body).toHaveTextContent(/not sent.*503/i)
  safeFeedback()
})

it.each(['Apply scene', 'Try for 30 seconds'])('blocks %s for an expired Hue result without claiming the scene changed', async action => {
  const hue = { source: 'bridge', id: 'morning', name: 'Morning' }
  const draft = reviewSceneDraft(hue.id, [hue], { connected: true, loading: false, error: '' })
  replies.set('GET /api/scenes?refresh_hue=true', { scenes: [hue], hue_valid_for_ms: 0 })
  const onHueLost = vi.fn()
  if (action === 'Apply scene') render(SceneApply, { scene: draft, connected: true, onHueLost })
  else render(SceneTools, { scene: draft, connected: true, onHueLost })
  await press(action)
  expect(await screen.findByText(/Hue scene list expired or unavailable/)).toBeVisible()
  expect(onHueLost).toHaveBeenCalledTimes(1)
  expect(writes()).toHaveLength(0)
})

it('keeps an unrelated activation receipt unconfirmed', async () => {
  replies.set('POST /api/scenes/reading/activate', { status: 'ok', scene: 'other', source: 'preset' })
  const onApplied = vi.fn()
  render(SceneApply, { scene, connected: true, onApplied })
  await press('Apply scene')
  await waitFor(() => expect(button('Apply scene')).toBeEnabled())
  expect(onApplied).not.toHaveBeenCalled()
  expect(document.body).toHaveTextContent(/confirm.*scene/i)
  expect(writes()).toHaveLength(1)
})

it('does not attribute a discarded restore to a newer action', async () => {
  replies.set('POST /api/scenes/try/cancel', { status: 'discarded' })
  render(SceneTools, { scene, connected: true })
  await press('End preview')
  expect(await screen.findByText(/Preview ended/)).toHaveTextContent(/couldn’t confirm a full restore/i)
  expect(document.body).not.toHaveTextContent('Newer lighting changes were kept')
  expect(writes()).toHaveLength(1)
})

it('retains the editor and hides untyped exception text after an uncertain update', async () => {
  const onSave = vi.fn()
  vi.spyOn(api, 'apiPut').mockRejectedValueOnce(new Error('private exception'))
  render(Editor, { editingId: 7, libraryOnly: true, onSave })
  await screen.findByDisplayValue('Dusk')
  await press('Save')
  await waitFor(() => expect(button('Save')).toBeEnabled())
  expect(document.body).not.toHaveTextContent('private')
  expect(document.body).toHaveTextContent(/Save unconfirmed.*library/i)
  expect(onSave).not.toHaveBeenCalled()
  expect(api.apiPut).toHaveBeenCalledTimes(1)
})

it('shows one library error and its reason on the active surface, then clears on recovery', async () => {
  replies.set('GET /api/scenes', denied(503))
  render(Lighting, { functional: true })
  expect(await screen.findByRole('alert')).toHaveTextContent(/scene.*503/i)
  safeFeedback()
  replies.set('GET /api/scenes', denied(403))
  await press(/All presets/)
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(/owner session.*403/i))
  safeFeedback()
  await fireEvent.click(screen.getAllByRole('button', { name: 'Close preset library' })[0])
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(screen.getByRole('alert')).toHaveTextContent(/owner session.*403.*All presets/i)
  replies.set('GET /api/scenes', denied(503))
  await press(/All presets/)
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(/503/))
  safeFeedback()
  replies.set('GET /api/scenes', inventory)
  await press('Retry')
  expect(await screen.findByRole('heading', { name: 'Reading' })).toBeVisible()
  expect(screen.queryByRole('alert')).toBeNull()
  expect(writes()).toHaveLength(0)
})

it('uses the actual All Off denial and consumes only its toast', async () => {
  replies.set('POST /api/lights/all', denied())
  render(Off)
  await press('All Off')
  expect(writes()).toHaveLength(0)
  await press('Confirm All Off')
  await waitFor(() => expect(button('All Off')).toBeEnabled())
  expect(document.body).toHaveTextContent(/All Off.*owner session.*403/i)
  expect(writes()).toHaveLength(1)
  safeFeedback()
})

it('accepts a matching scene and source quietly, with one explicit request', async () => {
  replies.set('POST /api/scenes/reading/activate', { status: 'ok', scene: preset.id, source: preset.source })
  const onApplied = vi.fn()
  render(SceneApply, { scene, connected: true, onApplied })
  expect(writes()).toHaveLength(0)
  await press('Apply scene')
  await waitFor(() => expect(onApplied).toHaveBeenCalledTimes(1))
  expect(screen.queryByRole('status')).toBeNull()
  expect(writes()).toHaveLength(1)
})

it.each([
  ['Apply scene', 'reading/activate'],
  ['Try for 30 seconds', 'reading/try'],
  ['End preview', 'try/cancel'],
  ['Candle', 'effects/candle'],
])('explains a conflict after %s once without assuming the lights were untouched', async (action, route) => {
  replies.set('POST /api/scenes/' + route, denied(409))
  const changed = vi.fn()
  if (action === 'Apply scene') render(SceneApply, { scene, connected: true, onApplied: changed })
  else render(SceneTools, { scene, connected: true, onChanged: changed })
  await press(action)
  await waitFor(() => expect(button(action)).toBeEnabled())
  expect(document.body).toHaveTextContent(/confirm.*conflicts.*409/i)
  expect(document.body).not.toHaveTextContent(/not sent/i)
  expect(changed).not.toHaveBeenCalled()
  expect(writes()).toHaveLength(1)
  safeFeedback()
})

it('requires a preview identifier before starting the countdown', async () => {
  replies.set('POST /api/scenes/reading/try', { status: 'ok', snapshot_id: '', revert_after: 30 })
  const onChanged = vi.fn()
  render(SceneTools, { scene, connected: true, onChanged })
  await press('Try for 30 seconds')
  expect(await screen.findByText(/confirm the preview/)).toBeVisible()
  expect(button('Try for 30 seconds')).toBeEnabled()
  expect(onChanged).not.toHaveBeenCalled()
  expect(writes()).toHaveLength(1)
})

it('keeps partial effect stops distinct from unknown results and leaves the active state unclaimed', async () => {
  const onChanged = vi.fn()
  render(SceneTools, { scene, connected: true, onChanged })
  replies.set('POST /api/scenes/effects/stop', { status: 'partial_failure', effect: 'stopped' })
  await press('Stop effects')
  expect(await screen.findByText(/Effect stop incomplete.*still have an effect/)).toBeVisible()
  replies.set('POST /api/scenes/effects/candle', { status: 'ok', effect: 'other' })
  await press('Candle')
  expect(await screen.findByText(/Effect change unconfirmed/)).toBeVisible()
  expect(onChanged).not.toHaveBeenCalled()
  expect(writes()).toHaveLength(2)
})

it('keeps a failed effects read separate from the scene library and recovers only on requested retry', async () => {
  replies.set('GET /api/scenes/effects', denied(503))
  render(SceneTools, { scene, connected: true })
  expect(await screen.findByText(/Hue effects unavailable.*503/)).toBeVisible()
  expect(button('Try for 30 seconds')).toBeEnabled()
  expect(requests).toHaveBeenCalledTimes(1)
  safeFeedback()
  replies.set('GET /api/scenes/effects', effects)
  await press('Retry effects')
  expect(await screen.findByRole('button', { name: 'Candle' })).toBeEnabled()
  expect(screen.queryByText(/Hue effects unavailable/)).toBeNull()
  expect(requests).toHaveBeenCalledTimes(2)
  expect(writes()).toHaveLength(0)
})

it('keeps a saved effect when its choices are unavailable and an unrelated update receipt arrives', async () => {
  replies.set('GET /api/scenes/effects', denied(503))
  replies.set('GET /api/scenes/custom', { scenes: [{ ...saved, effect: 'candle' }] })
  replies.set('PUT /api/scenes/custom/7', { status: 'ok', id: 8 })
  const onSave = vi.fn()
  render(Editor, { editingId: 7, libraryOnly: true, onSave })
  await screen.findByDisplayValue('Dusk')
  expect(screen.getByText(/Effect choices unavailable.*503/)).toBeVisible()
  expect(screen.getByRole('combobox', { name: 'Effect' })).toHaveValue('candle')
  await press('Save')
  expect(await screen.findByRole('alert')).toHaveTextContent(/Save unconfirmed/)
  expect(writes()).toHaveLength(1)
  expect(JSON.parse(writes()[0][1].body)).toMatchObject({ effect: 'candle' })
  expect(onSave).not.toHaveBeenCalled()
  safeFeedback()
})

it('does not mistake a malformed library for a deleted custom scene', async () => {
  replies.set('GET /api/scenes/custom', { detail: 'private' })
  render(Editor, { editingId: 7, libraryOnly: true })
  expect(await screen.findByRole('alert')).toHaveTextContent(/Saved scene unavailable.*Refresh/)
  expect(button('Save')).toBeDisabled()
  expect(button('Delete scene')).toBeDisabled()
  expect(writes()).toHaveLength(0)
  safeFeedback()
})

it('keeps a new draft open if the reply names a different scene', async () => {
  lights.set({ '1': { light_id: '1', name: 'Desk', on: true, bri: 60, hue: 0, sat: 0, ct: 300, colormode: 'ct', reachable: true } })
  replies.set('POST /api/scenes/custom', { status: 'ok', id: 8, name: 'private unrelated name' })
  const onSave = vi.fn()
  render(Editor, { libraryOnly: true, onSave })
  const name = screen.getByRole('textbox', { name: 'Scene name' })
  await waitFor(() => expect(name).toBeEnabled())
  await fireEvent.input(name, { target: { value: 'Evening' } })
  await press('Save')
  expect(await screen.findByRole('alert')).toHaveTextContent('Save unconfirmed')
  expect(name).toHaveValue('Evening')
  expect(writes()).toHaveLength(1)
  expect(onSave).not.toHaveBeenCalled()
  safeFeedback()
})

it('keeps a denied deletion in the editor without repeating it', async () => {
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  replies.set('DELETE /api/scenes/custom/7', denied(403))
  const onSave = vi.fn()
  render(Editor, { editingId: 7, libraryOnly: true, onSave })
  await screen.findByDisplayValue('Dusk')
  await press('Delete scene')
  expect(await screen.findByRole('alert')).toHaveTextContent(/Delete unconfirmed.*owner session.*403/)
  expect(writes()).toHaveLength(1)
  expect(onSave).not.toHaveBeenCalled()
  safeFeedback()
})

it('reports incomplete Classic previews without changing the requested individual writes', async () => {
  replies.set('GET /api/scenes/custom', { scenes: [{ ...saved, light_states: { '1': { on: true }, '2': { on: false } } }] })
  replies.set('PUT /api/lights/1', denied(409))
  replies.set('PUT /api/lights/2', { status: 'ok', light_id: '2' })
  render(Editor, { editingId: 7 })
  await screen.findByDisplayValue('Dusk')
  await press('Preview')
  expect(await screen.findByRole('alert')).toHaveTextContent(/Preview unconfirmed for 1 of 2.*409/)
  expect(writes().map(([path]) => path)).toEqual(['/api/lights/1', '/api/lights/2'])
  safeFeedback()
})

it('distinguishes missing All Off prerequisites without arming', async () => {
  deviceStatus.set({ hue: false, sonos: false, light_command_results: true })
  render(Off)
  expect(button('All Off')).toBeDisabled()
  expect(screen.getByRole('status')).toHaveTextContent(/Hue connection/)
  deviceStatus.set({ hue: true, sonos: false, light_command_results: false })
  expect(await screen.findByText(/report light command results/)).toBeVisible()
  resetAmbientContext()
  deviceStatus.set({ hue: true, sonos: false, light_command_results: true })
  expect(await screen.findByText(/waiting for the current house state/)).toBeVisible()
  connected.set(false)
  expect(await screen.findByText(/Reconnect to HomeHub/)).toBeVisible()
  expect(writes()).toHaveLength(0)
})

it('reports acknowledged and blocked All Off requests without asserting a physical outcome', async () => {
  replies.set('POST /api/lights/all', {
    status: 'partial_failure', updated: ['1', '2', '3'], blocked: ['4'], unavailable: ['5'], uncertain: ['6'],
  })
  render(Off)
  await press('All Off')
  await press('Confirm All Off')
  expect(await screen.findByText(/3 acknowledged, 1 blocked, 1 unavailable, 1 uncertain/)).toBeVisible()
  expect(writes()).toHaveLength(1)
  expect(JSON.parse(writes()[0][1].body)).toEqual({ on: false })
})

const dawn = { ...saved, id: 8, name: 'Dawn', light_states: { '2': { on: true, bri: 40 } } }
const bothScenes = { scenes: [saved, dawn] }
const twoLights = { scenes: [{ ...saved, light_states: { '1': { on: true }, '2': { on: false } } }, dawn] }

function delayReply(key) {
  const pending = Promise.withResolvers()
  replies.set(key, () => pending.promise)
  return pending.resolve
}

it.each([false, true])('reloads the selected scene before saving when libraryOnly is %s', async libraryOnly => {
  replies.set('GET /api/scenes/custom', bothScenes)
  replies.set('PUT /api/scenes/custom/8', { status: 'ok', id: 8 })
  const onSave = vi.fn()
  const view = render(Editor, { editingId: 7, libraryOnly, onSave })
  await screen.findByDisplayValue('Dusk')
  await view.rerender({ editingId: 8 })
  await waitFor(() => expect(button('Save')).toBeEnabled())
  await press('Save')
  await waitFor(() => expect(onSave).toHaveBeenCalledOnce())
  expect(writes()).toHaveLength(1)
  expect(writes()[0][0]).toBe('/api/scenes/custom/8')
  expect(JSON.parse(writes()[0][1].body)).toMatchObject({ name: 'Dawn', light_states: dawn.light_states })
})

it('ignores an obsolete editor read and resets the loaded draft when creating a new scene', async () => {
  const release = delayReply('GET /api/scenes/custom')
  const read = vi.spyOn(api, 'apiGet')
  const view = render(Editor, { editingId: 7 })
  await waitFor(() => expect(read).toHaveBeenCalledWith('/api/scenes/custom'))
  const original = read.mock.results.at(-1)?.value
  const blocked = button('Preview').hasAttribute('disabled')
  replies.set('GET /api/scenes/custom', bothScenes)
  await view.rerender({ editingId: 8 })
  release(Response.json({ scenes: [saved] }))
  await original
  expect(blocked).toBe(true)
  expect(await screen.findByDisplayValue('Dawn')).toBeEnabled()
  expect(screen.queryByRole('alert')).toBeNull()
  await view.rerender({ editingId: null })
  expect(screen.getByRole('textbox')).toHaveValue('')
  expect(screen.queryByText('Light 2')).toBeNull()
  expect(writes()).toHaveLength(0)
})

it.each(['Save', 'Delete scene'])('keeps the replacement editor open after an old %s resolves', async action => {
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  replies.set('GET /api/scenes/custom', bothScenes)
  const release = delayReply((action === 'Save' ? 'PUT' : 'DELETE') + ' /api/scenes/custom/7')
  const onSave = vi.fn()
  const view = render(Editor, { editingId: 7, onSave })
  await screen.findByDisplayValue('Dusk')
  await press(action)
  await view.rerender({ editingId: 8 })
  release(Response.json({ status: 'ok', id: 7 }))
  await waitFor(() => expect(button('Save')).toBeEnabled())
  expect(screen.getByRole('textbox')).toHaveValue('Dawn')
  expect(screen.queryByRole('alert')).toBeNull()
  expect(onSave).not.toHaveBeenCalled()
  expect(writes().map(([path]) => path)).toEqual(['/api/scenes/custom/7'])
})

it('blocks overlapping Classic preview and edit actions, preserving a subsequent failed save', async () => {
  replies.set('GET /api/scenes/custom', twoLights)
  const release = delayReply('PUT /api/lights/1')
  replies.set('PUT /api/lights/2', { status: 'ok', light_id: '2' })
  replies.set('PUT /api/scenes/custom/7', denied(503))
  render(Editor, { editingId: 7 })
  await screen.findByDisplayValue('Dusk')
  await press('Preview')
  const enabled = ['Preview', 'Save', 'Delete scene', 'Capture current', 'Cancel'].filter(name => !button(name).hasAttribute('disabled'))
  await press('Save')
  const early = writes().map(([path]) => path)
  release(Response.json({ status: 'ok', light_id: '1' }))
  await waitFor(() => expect(writes().some(([path]) => path === '/api/lights/2')).toBe(true))
  await waitFor(() => expect(button('Preview')).toBeEnabled())
  expect.soft(enabled).toEqual([])
  expect(early).toEqual(['/api/lights/1'])
  await press('Save')
  expect(await screen.findByRole('alert')).toHaveTextContent(/Save unconfirmed.*503/)
  expect(writes()).toHaveLength(3)
  safeFeedback()
})

it('does not continue a previous Classic preview after selecting a different scene', async () => {
  replies.set('GET /api/scenes/custom', twoLights)
  const release = delayReply('PUT /api/lights/1')
  const view = render(Editor, { editingId: 7 })
  await screen.findByDisplayValue('Dusk')
  await press('Preview')
  await view.rerender({ editingId: 8 })
  release(Response.json({ status: 'ok', light_id: '1' }))
  await waitFor(() => expect(button('Preview')).toBeEnabled())
  expect(screen.getByRole('textbox')).toHaveValue('Dawn')
  expect(writes().map(([path]) => path)).toEqual(['/api/lights/1'])
  expect(screen.getByRole('alert')).toHaveTextContent(/previous.*preview.*check.*lights/i)
})

const six = ['1', '2', '3', '4', '5', '6']
it.each([
  [[null], []], [['1', '1'], []], [['1'], []], [[...six, 7], []], [[...six, '08'], []],
  [[...six, '7', '8'], []], [six, ['1']], [['1'], ['2']],
])('leaves incomplete or contradictory All Off results unconfirmed for %j and %j', async (updated, blocked) => {
  replies.set('POST /api/lights/all', {
    status: blocked.length ? 'partial_failure' : 'ok', updated, blocked, unavailable: [], uncertain: [],
  })
  render(Off)
  await press('All Off')
  await press('Confirm All Off')
  await waitFor(() => expect(button('All Off')).toBeEnabled())
  expect(document.body).toHaveTextContent(/couldn’t confirm All Off/i)
  expect(document.body).not.toHaveTextContent(/acknowledged/)
  expect(writes()).toHaveLength(1)
})

it.each([[], ['23']].map(extra => [extra]))('accepts complete All Off coverage with optional Gradient %j', async extra => {
  replies.set('POST /api/lights/all', { status: 'ok', updated: [...six, ...extra], blocked: [], unavailable: [], uncertain: [] })
  render(Off)
  await press('All Off')
  await press('Confirm All Off')
  await waitFor(() => expect(button('All Off')).toBeEnabled())
  expect(screen.queryByRole('status')).toBeNull()
  expect(writes()).toHaveLength(1)
})

it.each(['library', 'effects'])('dismisses just the superseded %s read failure after reconnection', async kind => {
  const library = kind === 'library'
  const key = library ? 'GET /api/scenes' : 'GET /api/scenes/effects'
  const release = delayReply(key)
  const read = vi.spyOn(api, 'apiGet')
  const view = library ? render(Lighting, { functional: true }) : render(SceneTools, { scene, connected: true })
  await waitFor(() => expect(read).toHaveBeenCalledTimes(1))
  const oldRead = read.mock.results[0].value
  replies.set(key, library ? inventory : effects)
  if (library) {
    connected.set(false)
    await tick()
    connected.set(true)
    await tick()
  } else {
    await view.rerender({ connected: false })
    await view.rerender({ connected: true })
  }
  await waitFor(() => expect(read).toHaveBeenCalledTimes(2))
  await read.mock.results[1].value
  release(denied())
  await expect(oldRead).rejects.toMatchObject({ status: 403 })
  await tick()
  expect(screen.queryByRole('alert')).toBeNull()
  safeFeedback()
  expect(writes()).toHaveLength(0)
})

it.each(['replacement first', 'failure first'])('preserves an unconfirmed write after switching scenes (%s)', async order => {
  replies.set('GET /api/scenes/custom', bothScenes)
  const release = delayReply('PUT /api/scenes/custom/7')
  const view = render(Editor, { editingId: 7, libraryOnly: true })
  await screen.findByDisplayValue('Dusk')
  await press('Save')
  const replacement = delayReply('GET /api/scenes/custom')
  await view.rerender({ editingId: 8 })
  if (order === 'replacement first') {
    replacement(Response.json(bothScenes))
    await screen.findByDisplayValue('Dawn')
  }
  release(denied(503))
  expect(await screen.findByRole('alert')).toHaveTextContent(/Previous scene save unconfirmed.*503/)
  if (order === 'failure first') {
    expect(screen.getByRole('textbox')).toBeDisabled()
    expect(button('Save')).toBeDisabled()
    replacement(Response.json(bothScenes))
  }
  await waitFor(() => expect(screen.getByRole('textbox')).toBeEnabled())
  expect(screen.getByRole('textbox')).toHaveValue('Dawn')
  expect(screen.getByRole('alert')).toHaveTextContent(/Previous scene save unconfirmed.*503/)
  expect(writes()).toHaveLength(1)
  safeFeedback()
})

it('keeps a failed save visible after an independent successful Classic preview', async () => {
  replies.set('PUT /api/scenes/custom/7', denied(503))
  replies.set('PUT /api/lights/1', { status: 'ok', light_id: '1' })
  render(Editor, { editingId: 7 })
  await screen.findByDisplayValue('Dusk')
  await press('Save')
  expect(await screen.findByRole('alert')).toHaveTextContent(/Save unconfirmed.*503/)
  await press('Preview')
  await waitFor(() => expect(button('Preview')).toBeEnabled())
  expect(screen.getByRole('alert')).toHaveTextContent(/Save unconfirmed.*503/)
  expect(writes()).toHaveLength(2)
  safeFeedback()
})

it('discards a delayed read when the editor returns to the same numeric identity', async () => {
  const release = delayReply('GET /api/scenes/custom')
  const read = vi.spyOn(api, 'apiGet')
  const view = render(Editor, { editingId: 7 })
  await waitFor(() => expect(read).toHaveBeenCalledWith('/api/scenes/custom'))
  const original = read.mock.results.at(-1)?.value
  await view.rerender({ editingId: null })
  replies.set('GET /api/scenes/custom', { scenes: [{ ...saved, name: 'Revised' }] })
  await view.rerender({ editingId: 7 })
  await screen.findByDisplayValue('Revised')
  release(Response.json({ scenes: [saved] }))
  await original
  await tick()
  expect(screen.getByRole('textbox')).toHaveValue('Revised')
  expect(writes()).toHaveLength(0)
})

it('keeps a failed All Off toast if the owner leaves before the reply', async () => {
  const release = delayReply('POST /api/lights/all')
  const post = vi.spyOn(api, 'apiPost')
  const view = render(Off)
  await press('All Off')
  await press('Confirm All Off')
  expect(post).toHaveBeenCalledOnce()
  const response = post.mock.results[0].value
  view.unmount()
  release(denied(503))
  await expect(response).rejects.toMatchObject({ status: 503 })
  await tick()
  expect(get(errors)).toEqual([...unrelated, expect.objectContaining({ message: expect.stringMatching(/503/) })])
  expect(get(errors)[1].message).not.toContain('private')
  expect(writes()).toHaveLength(1)
})
