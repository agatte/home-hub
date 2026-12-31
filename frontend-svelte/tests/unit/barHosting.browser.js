import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, fireEvent } from '@testing-library/svelte'
import BarHosting from '$lib/components/BarHosting.svelte'
import { connected, deviceStatus } from '$lib/stores/connection.js'
import { automation, initialAutomationState } from '$lib/stores/automation.js'
import { apiGet, apiPost } from '$lib/api.js'
import { setManualMode, sonosCommand } from '$lib/stores/init.js'

vi.mock('$lib/stores/init.js', () => ({ setManualMode: vi.fn(), sonosCommand: vi.fn() }))
vi.mock('$lib/api.js', () => ({ apiPost: vi.fn(), apiGet: vi.fn(async () => ({
  favorites: [{title:'Evening',identity:'1234567890abcdef',source:'favorite'}],
  automatic:true
})) }))

beforeEach(() => {
  connected.set(true)
  automation.set({...initialAutomationState, house_state:'home', dnd:{...initialAutomationState.dnd, enabled:false}})
})
afterEach(() => { cleanup(); deviceStatus.set({hue:false,sonos:false}); vi.unstubAllGlobals(); vi.clearAllMocks() })

it('reports separate outcomes for Social and ordering and only starts music on explicit play', async () => {
  vi.mocked(setManualMode).mockImplementation(async (mode, report) => { report?.(false); return 'acknowledged' })
  render(BarHosting)
  await screen.findByText(/mapped music/)
  await fireEvent.click(screen.getByRole('button',{name:/Start Social/}))
  expect(setManualMode).toHaveBeenCalledWith('social', expect.any(Function))
  expect(await screen.findByText(/Opening was not confirmed/)).toBeVisible()
  expect(screen.queryByText('Unsupported')).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
  vi.mocked(apiPost).mockResolvedValueOnce({status:'started'})
  await fireEvent.change(screen.getByLabelText('Sonos favorite'),{target:{value:'1234567890abcdef'}})
  await fireEvent.click(screen.getByRole('button',{name:'Play now'}))
  expect(apiPost).toHaveBeenCalledWith('/api/music/hosting/favorite', {identity:'1234567890abcdef',title:'Evening'}, {timeout:50000})
  expect(await screen.findByText(/Playback verified/)).toBeVisible()
  expect(screen.getByRole('link')).toHaveAttribute('href','#household-guests')
})

it.each(['away','sleeping','winding_down','dnd','offline'])('blocks starts during %s', async reason => {
  connected.set(reason !== 'offline')
  automation.set({...initialAutomationState, house_state:reason === 'dnd' ? 'home' : reason, dnd:{...initialAutomationState.dnd, enabled:reason === 'dnd'}})
  render(BarHosting)
  await screen.findByText(/mapped music/)
  expect(screen.getByRole('button',{name:/Start Social/})).toBeDisabled()
  expect(setManualMode).not.toHaveBeenCalled()
})


it('explains how to unlock when hosting reads require sign-in', async () => {
  const locked = Object.assign(new Error('Owner required'), {status:401})
  vi.mocked(apiGet).mockRejectedValueOnce(locked).mockRejectedValueOnce(locked)
  render(BarHosting)
  expect(await screen.findByText(/Open More → Unlock owner controls/)).toBeVisible()
  expect(screen.getByRole('button',{name:/Start Social/})).toBeDisabled()
  expect(screen.queryByText(/Open a saved menu/)).toBeNull()
})

it.each(['resume','favorite'])('leaves paused music alone until an explicit %s', async choice => {
  deviceStatus.set({hue:true,sonos:true})
  vi.stubGlobal('fetch',vi.fn(async () => ({ok:true,json:async () => ({
    state:'PAUSED_PLAYBACK', track:'Rain', artist:'Artist', album:'Album', volume:20
  })})))
  vi.mocked(apiGet).mockResolvedValueOnce({automatic:true,suggested:'1234567890abcdef',
    favorites:[{identity:'1234567890abcdef',title:'Evening',source:'playlist'}]})
  render(BarHosting)
  const resume = await screen.findByRole('button',{name:'Resume current music'})
  const start = await screen.findByRole('button',{name:'Start party playlist'})
  expect(sonosCommand).not.toHaveBeenCalled()
  expect(apiPost).not.toHaveBeenCalled()
  if (choice === 'resume') {
    await fireEvent.click(resume)
    expect(sonosCommand).toHaveBeenCalledWith('play',{})
    expect(apiPost).not.toHaveBeenCalled()
  } else {
    vi.mocked(apiPost).mockResolvedValueOnce({status:'started'})
    await fireEvent.click(start)
    expect(apiPost).toHaveBeenCalledWith('/api/music/hosting/favorite',
      {identity:'1234567890abcdef',title:'Evening'},{timeout:50000})
    expect(sonosCommand).not.toHaveBeenCalled()
  }
})


it.each([
  ['indeterminate', 'manual_queue_error_800', /error 800/],
  ['suppressed', 'manual_queue_capacity', /queue limit/],
  ['suppressed', 'manual_source_unavailable', /speaker source/],
  ['suppressed', 'manual_queue_changed', /queue or source changed/],
  ['suppressed', 'unknown', /No specific reason/],
])('explains %s playback for %s without retrying', async (status, reason, message) => {
  vi.mocked(apiPost).mockResolvedValueOnce({status, reason})
  render(BarHosting)
  await screen.findByText(/empty queue in Normal mode/)
  await fireEvent.change(screen.getByLabelText('Sonos favorite'), {target:{value:'1234567890abcdef'}})
  await fireEvent.click(screen.getByRole('button', {name:'Play now'}))
  expect(await screen.findByText(message)).toBeVisible()
  expect(apiPost).toHaveBeenCalledTimes(1)
})
