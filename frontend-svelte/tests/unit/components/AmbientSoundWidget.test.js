import { expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/svelte'
import AmbientSoundWidget from '$lib/components/AmbientSoundWidget.svelte'
import { ambient } from '$lib/stores/ambient.js'
import { apiPost } from '$lib/api.js'

vi.mock('$lib/api.js', () => ({ apiPost: vi.fn() }))

it('links to Sonos settings without offering an ineffective local volume control', () => {
  ambient.update(state => ({ ...state, available_sounds: [{ filename: 'rain', label: 'Rain' }] }))
  render(AmbientSoundWidget)
  expect(screen.getByRole('link', { name: 'Sonos volume settings' })).toHaveAttribute('href', '/quiet-atlas/settings?section=audio')
  expect(screen.queryByRole('slider')).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
})
