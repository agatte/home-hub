import { afterEach, expect, it, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/svelte'
import { get } from 'svelte/store'
import { errors } from '$lib/stores/errors.js'
import { connected, deviceStatus } from '$lib/stores/connection.js'
import { receiveAmbientContext, resetAmbientContext } from '$lib/quietAtlas/ambient.js'
import { brightnessSuggestion } from '$lib/stores/brightnessSuggestion.js'
import { modeSuggestion } from '$lib/stores/modeSuggestion.js'
import { musicSuggestion } from '$lib/stores/music.js'
import Rules from '$lib/components/LearnedRulesCard.svelte'
import Suggestions from '$lib/components/QuietAtlasHomeSuggestions.svelte'
import RoutineCard from '$lib/components/RoutineCard.svelte'

afterEach(() => {
  vi.unstubAllGlobals()
  resetAmbientContext()
  connected.set(false)
  deviceStatus.set({ hue: false, sonos: false })
  modeSuggestion.set(null)
  musicSuggestion.set(null)
  brightnessSuggestion.set(null)
  errors.set([])
})

it.each(['rules','routine','test','mode','brightness','music'])(
  'does not hide a late %s failure if the action panel has already closed', async kind => {
    const pending = Promise.withResolvers()
    const request = vi.fn(async (url, options) => {
      if (options.method && options.method !== 'GET') return pending.promise
      if (url === '/api/routines') return Response.json({
        routines:[{ name: 'morning_routine', enabled: false, time: '07:00', volume: 12, weekdays: [1] }],
      })
      if (url === '/api/rules/') return Response.json({
        rules:[{ id: 9, day_of_week: 2, hour: 12, predicted_mode: 'working', confidence: 81, enabled: true }],
      })
      throw new Error('Unexpected read')
    })
    vi.stubGlobal('fetch', request)
    connected.set(true)
    deviceStatus.set({ hue:true, sonos:true, light_command_results:true })
    receiveAmbientContext({ house_state:'home' })
    const rule = kind === 'rules'
    const routine = kind === 'routine' || kind === 'test'
    if (kind === 'mode') modeSuggestion.set({suggestion_id:17,rule_id:3,predicted_mode:'gaming',confidence:80,sample_count:12,message:''})
    if (kind === 'music') musicSuggestion.set({mode:'gaming',title:'Favorite'})
    if (kind === 'brightness') brightnessSuggestion.set({
      id:12,kind:'brightness',confidence:80,sample_count:8,
      payload:{mode:'working',period:'day',weather_class:'clear',light_id:'1',suggested_bri:100,sample_count:8},
    })
    const action = {rules:'On',routine:'OFF',test:'Test',mode:'Switch',brightness:'Save preference',music:'Play'}[kind]
    const { unmount } = rule ? render(Rules) : routine ? render(RoutineCard) : render(Suggestions)
    await fireEvent.click(await screen.findByText(action))
    const before = request.mock.calls.length
    expect(before).toBe(rule || routine ? 2 : 1)
    unmount()
    pending.resolve(Response.json({detail:'private details'},{status:503}))
    await waitFor(()=>expect(get(errors)).toHaveLength(1))
    expect(get(errors)[0].message).toContain('503')
    expect(get(errors)[0].message).not.toMatch(/private|Favorite/)
    expect(request).toHaveBeenCalledTimes(before)
  },
)

function showOffer(kind, id) {
  if (kind === 'mode') modeSuggestion.set({
    suggestion_id: id, rule_id: 3, predicted_mode: 'gaming', confidence: 80, sample_count: 12, message: '',
  })
  if (kind === 'music') musicSuggestion.set({ mode: 'gaming', title: 'Favorite ' + id })
  if (kind === 'brightness') brightnessSuggestion.set({
    id, kind: 'brightness', confidence: 80, sample_count: 8,
    payload: { mode: 'working', period: 'day', weather_class: 'clear', light_id: '1', suggested_bri: 100, sample_count: 8 },
  })
}

async function reopenHome(kind) {
  const pending = Promise.withResolvers()
  const request = vi.fn().mockReturnValue(pending.promise)
  vi.stubGlobal('fetch', request)
  connected.set(true)
  deviceStatus.set({ hue: true, sonos: true, light_command_results: true })
  receiveAmbientContext({ house_state: 'home' })
  showOffer(kind, 17)
  const name = kind === 'mode' ? 'Switch' : kind === 'music' ? 'Play' : 'Save preference'
  const view = render(Suggestions)
  await fireEvent.click(await screen.findByRole('button', { name }))
  view.unmount()
  return { pending, request, name }
}

for (const kind of ['brightness', 'music', 'mode']) {
  it.each([200, 503])('preserves a newer ' + kind + ' offer on return after a late %s', async status => {
    const { pending, request, name } = await reopenHome(kind)
    showOffer(kind, 18)
    render(Suggestions)
    pending.resolve(Response.json({ status: 'ok', applied_mode: 'gaming' }, { status }))
    await new Promise(resolve => setTimeout(resolve, 0))
    expect(screen.getByRole('button', { name })).toBeEnabled()
    if (kind === 'mode') expect(get(modeSuggestion)?.suggestion_id).toBe(18)
    if (kind === 'brightness') expect(get(brightnessSuggestion)?.id).toBe(18)
    if (kind === 'music') expect(get(musicSuggestion)?.title).toBe('Favorite 18')
    expect(request).toHaveBeenCalledTimes(1)
    expect(get(errors)).toHaveLength(status === 503 ? 1 : 0)
  })

  it('cannot repeat the pending ' + kind + ' action by revisiting Home', async () => {
    const { pending, request, name } = await reopenHome(kind)
    render(Suggestions)
    const button = screen.getByRole('button', { name })
    const disabled = button.hasAttribute('disabled')
    if (!disabled) await fireEvent.click(button)
    pending.resolve(Response.json({ status: 'ok', applied_mode: 'gaming' }))
    await new Promise(resolve => setTimeout(resolve, 0))
    expect(disabled).toBe(true)
    expect(request).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('button', { name })).toBeNull()
  })
}

it.each([401, 403])('preserves current brightness offer after a delayed %s', async status => {
  const { pending, request, name } = await reopenHome('brightness')
  pending.resolve(Response.json({ detail: 'private' }, { status }))
  await new Promise(resolve => setTimeout(resolve, 0))
  render(Suggestions)
  expect(get(brightnessSuggestion)?.id).toBe(17)
  expect(screen.getByRole('button', { name })).toBeEnabled()
  expect(get(errors)).toHaveLength(1)
  expect(request).toHaveBeenCalledTimes(1)
})

for (const kind of ['mode', 'brightness']) {
  it.each([200, 503])('clears a restored copy of the same ' + kind + ' record on %s', async status => {
    const { pending, request, name } = await reopenHome(kind)
    // A reconnect can return a new object for the pending database row.
    showOffer(kind, 17)
    render(Suggestions)
    expect(screen.getByRole('button', { name })).toBeDisabled()
    pending.resolve(Response.json({ status: 'ok', applied_mode: 'gaming' }, { status }))
    await new Promise(resolve => setTimeout(resolve, 0))
    expect(screen.queryByRole('button', { name })).toBeNull()
    expect(request).toHaveBeenCalledTimes(1)
    expect(get(errors)).toHaveLength(status === 503 ? 1 : 0)
  })
}
