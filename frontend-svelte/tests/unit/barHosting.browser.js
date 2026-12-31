import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, fireEvent } from '@testing-library/svelte'
import BarHosting from '$lib/components/BarHosting.svelte'
import { connected } from '$lib/stores/connection.js'
import { automation, initialAutomationState } from '$lib/stores/automation.js'
import { apiPost } from '$lib/api.js'
import { setManualMode } from '$lib/stores/init.js'

vi.mock('$lib/stores/init.js', () => ({ setManualMode: vi.fn(), sonosCommand: vi.fn() }))
vi.mock('$lib/api.js', () => ({ apiPost: vi.fn(), apiGet: async () => ({
  favorites: [{title:'Evening',identity:'1234567890abcdef',source:'favorite'}],
  automatic:true
}) }))

beforeEach(() => {
  connected.set(true)
  automation.set({...initialAutomationState, house_state:'home', dnd:{...initialAutomationState.dnd, enabled:false}})
})
afterEach(() => { cleanup(); vi.clearAllMocks() })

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
