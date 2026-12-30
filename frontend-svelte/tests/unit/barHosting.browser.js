import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, fireEvent } from '@testing-library/svelte'
import BarHosting from '$lib/components/BarHosting.svelte'
import { connected } from '$lib/stores/connection.js'
import { automation, initialAutomationState } from '$lib/stores/automation.js'
import { setManualMode, playFavorite } from '$lib/stores/init.js'

vi.mock('$lib/stores/init.js', () => ({ setManualMode: vi.fn(), playFavorite: vi.fn() }))
vi.mock('$lib/api.js', () => ({ apiGet: async () => ({
  favorites: [{title:'Evening',uri:'playable'}, {title:'Unsupported',uri:'display-only',playback_supported:false}],
  mappings: {social:[{auto_play:true}]}
}) }))

beforeEach(() => {
  connected.set(true)
  automation.set({...initialAutomationState, house_state:'home', dnd:{...initialAutomationState.dnd, enabled:false}})
})
afterEach(() => { cleanup(); vi.clearAllMocks() })

it('reports separate outcomes for Social and ordering and only replaces music on explicit play', async () => {
  vi.mocked(setManualMode).mockImplementation(async (mode, report) => { report?.(false); return 'acknowledged' })
  render(BarHosting)
  await screen.findByText(/mapped music/)
  await fireEvent.click(screen.getByRole('button',{name:/Start Social/}))
  expect(setManualMode).toHaveBeenCalledWith('social', expect.any(Function))
  expect(await screen.findByText(/Opening was not confirmed/)).toBeVisible()
  expect(screen.queryByText('Unsupported')).toBeNull()
  expect(playFavorite).not.toHaveBeenCalled()
  await fireEvent.change(screen.getByLabelText('Sonos favorite'),{target:{value:'Evening'}})
  await fireEvent.click(screen.getByRole('button',{name:'Play now'}))
  expect(playFavorite).toHaveBeenCalledWith('Evening')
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
