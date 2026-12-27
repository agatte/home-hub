import { expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/svelte'
import Slider from '$lib/components/Slider.svelte'

it('discards a cancelled preview and accepts new keyboard and prop changes', async () => {
  const onChange = vi.fn(), onCommit = vi.fn()
  const view = render(Slider, { value: 18, liveUpdate: false, onChange, onCommit })
  const slider = screen.getByRole('slider')
  await fireEvent.pointerDown(slider, { pointerId: 1 })
  await fireEvent.input(slider, { target: { value: '42' } })
  await fireEvent.pointerCancel(slider, { pointerId: 1 })
  expect(slider).toHaveValue('18')
  await fireEvent.change(slider)
  expect(onChange).not.toHaveBeenCalled()
  expect(onCommit).not.toHaveBeenCalled()
  await fireEvent.input(slider, { target: { value: '19' } })
  await fireEvent.change(slider)
  expect(onChange).toHaveBeenCalledExactlyOnceWith(19)
  expect(onCommit).toHaveBeenCalledExactlyOnceWith(19)
  await view.rerender({ value: 28 })
  expect(slider).toHaveValue('28')
})

it.each([true, false])('commits once with change on either side of release, live=%s', async liveUpdate => {
  const onChange = vi.fn(), onCommit = vi.fn()
  render(Slider, { value: 18, liveUpdate, onChange, onCommit })
  const slider = screen.getByRole('slider')
  await fireEvent.pointerDown(slider, { pointerId: 1 })
  await fireEvent.input(slider, { target: { value: '42' } })
  await fireEvent.change(slider)
  expect(onCommit).not.toHaveBeenCalled()
  await fireEvent.pointerUp(slider, { pointerId: 1 })
  await fireEvent.change(slider)
  expect(onChange).toHaveBeenCalledExactlyOnceWith(42)
  expect(onCommit).toHaveBeenCalledExactlyOnceWith(42)
})
