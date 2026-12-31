import { afterEach, expect, it, vi } from 'vitest'
import { render, fireEvent, screen } from '@testing-library/svelte'
import { get } from 'svelte/store'
import RoutineCard from '$lib/components/RoutineCard.svelte'
import { errors } from '$lib/stores/errors.js'

const morning = { name: 'morning_routine', enabled: false, time: '07:00', volume: 12, weekdays: [1] }
const reply = (data, status = 200) => new Response(JSON.stringify(data), { status })
afterEach(() => { vi.unstubAllGlobals(); errors.set([]) })

it('separates an inaccessible report from an empty one and keeps both failures local', async () => {
  const request = vi.fn().mockResolvedValueOnce(reply({ routines: [morning] }))
    .mockResolvedValueOnce(reply({ detail: 'private' }, 403)).mockResolvedValueOnce(reply({}, 503))
  vi.stubGlobal('fetch', request)
  render(RoutineCard)
  await fireEvent.click(await screen.findByRole('button', { name: 'OFF' }))
  expect(await screen.findByText(/Change unconfirmed.*403/)).toBeVisible()
  expect(screen.getByText(/Routine report unavailable.*503/)).toBeVisible()
  expect(screen.queryByRole('button')).toBeNull()
  expect(request).toHaveBeenCalledTimes(3)
  expect(get(errors)).toEqual([])
  expect(document.body.textContent).not.toContain('private')
})

it('does not present a rejected routine report as a usable time or test button', async () => {
  vi.stubGlobal('fetch', async () => reply({ status: 'error', routines: [morning] }))
  render(RoutineCard)
  expect(await screen.findByText(/Routine report unavailable/)).toBeVisible()
  expect(screen.queryByRole('button')).toBeNull()
})

it.each([403, 503])('shows a safe test failure (%s) once with no replay', async status => {
  const request = vi.fn().mockResolvedValueOnce(reply({ routines: [morning] }))
    .mockResolvedValueOnce(reply({ detail: 'private' }, status))
  vi.stubGlobal('fetch', request)
  render(RoutineCard)
  await fireEvent.click(await screen.findByRole('button', { name: 'Test' }))
  expect(await screen.findByText(/Could not confirm the test/)).toHaveTextContent(String(status))
  expect(request).toHaveBeenCalledTimes(2)
  expect(get(errors)).toEqual([])
  expect(document.body.textContent).not.toContain('private')
})

it('keeps the write warning if the routine closes during its check', async () => {
  const check = Promise.withResolvers()
  const request = vi.fn().mockResolvedValueOnce(reply({ routines: [morning] }))
    .mockResolvedValueOnce(reply({ detail: 'private' }, 503)).mockReturnValueOnce(check.promise)
  vi.stubGlobal('fetch', request)
  const { unmount } = render(RoutineCard)
  await fireEvent.click(await screen.findByRole('button', { name: 'OFF' }))
  expect(request).toHaveBeenCalledTimes(3)
  unmount()
  check.resolve(reply({ detail: 'private' }, 403))
  await new Promise(resolve => setTimeout(resolve, 0))
  expect(get(errors)).toHaveLength(1)
  expect(get(errors)[0].message).toContain('503')
  expect(get(errors)[0].message).not.toMatch(/private|403/)
})
