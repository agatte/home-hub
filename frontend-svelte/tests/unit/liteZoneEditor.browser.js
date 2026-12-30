import { render, screen, fireEvent } from '@testing-library/svelte'
import { expect, it, vi } from 'vitest'
import Editor from '$lib/components/settings/LiteZoneEditor.svelte'

const slots = ['zone_1', 'zone_2', 'zone_3', 'zone_4', 'entry_1', 'entry_2']
const outlines = Object.fromEntries(slots.map(key => [key, []]))
const button = name => screen.getByRole('button', { name })
const select = (name, value) => fireEvent.change(screen.getByLabelText(name), { target: { value } })
const tap = name => fireEvent.click(button(name))
const chart = () => button('Place corner on radar')
const place = (x, y) => fireEvent.click(chart(), { detail: 1, clientX: 640 + x / 10, clientY: 640 - y / 10 })
const triangle = [[-2000, 1000], [2000, 1000], [0, 5000]]
async function draw(points = triangle) {
  for (const [x,y] of points) await place(x,y)
}

function setup(props = {}) {
  const onApply = vi.fn()
  const onClose = vi.fn()
  const view = render(Editor, { outlines, canApply: true, onApply, onClose, ...props })
  vi.spyOn(chart(), 'getBoundingClientRect').mockReturnValue(new DOMRect(0,0,1280,680))
  return { view, onApply, onClose }
}

it.each(slots)('previews %s and confirms only the chosen outline', async slot => {
  const { onApply } = setup()
  await select('Sensor slot', slot)
  await draw()
  expect(screen.getByLabelText('Sensor slot')).toBeDisabled()
  await tap('Review')
  expect(screen.getByText(/X, Y in metres/)).toHaveTextContent('(-2, 1) (2, 1) (0, 5)')
  expect(chart()).toBeDisabled()
  await tap('Back')
  expect(onApply).not.toHaveBeenCalled()
  await tap('Review')
  await tap('Confirm on sensor')
  expect(onApply).toHaveBeenCalledExactlyOnceWith(slot, triangle)
  expect(screen.queryByText('Confirm on sensor')).toBeNull()
})

it('updates live positions independently of the draft and never retains vanished dots', async () => {
  const { view } = setup()
  await draw()
  expect(screen.getByText('No live positions')).toBeInTheDocument()
  await view.rerender({ targets: [
    {slot:1, x_mm:-300, y_mm:1800}, {slot:2, x_mm:4000, y_mm:2400},
  ] })
  expect(screen.getByText('Inside')).toHaveTextContent('1 Inside')
  expect(screen.getByText('Outside')).toHaveTextContent('2 Outside')
  expect(chart().querySelector('[transform="translate(-300 -1800)"]')).toBeInTheDocument()
  await view.rerender({ targets: [] })
  expect(chart().querySelector('text')).toBeNull()
  expect(button('Review')).toBeEnabled()
})

it('edits a named corner by keyboard in coarse and fine steps without mutating the original', async () => {
  const { onApply } = setup({ outlines: { zone_1: triangle } })
  expect(button('Review')).toBeDisabled()
  await select('Next tap', '0')
  await fireEvent.keyDown(chart(), {key:'ArrowRight'})
  await fireEvent.keyDown(chart(), {key:'ArrowDown', shiftKey:true})
  await fireEvent.click(chart(), {detail:0})
  await tap('Review')
  await tap('Confirm on sensor')
  expect(onApply).toHaveBeenCalledExactlyOnceWith('zone_1', [[-1900,990], [2000,1000], [0,5000]])
  expect(triangle[0]).toEqual([-2000,1000])
})

it('undoes a crossed edge, moves a corner, resets locally and exits without applying', async () => {
  const { onApply, onClose } = setup()
  await draw([[-1300,1000], [1300,2000], [1300,1000], [-1300,2000]])
  expect(screen.getByRole('status')).toHaveTextContent('edges do not cross')
  expect(button('Review')).toBeDisabled()
  await tap('Undo')
  await select('Next tap', '2')
  expect(button('Remove corner')).toBeDisabled()
  await place(1400,1300)
  expect(button('Review')).toBeEnabled()
  await tap('Reset draft')
  expect(button('Undo')).toBeDisabled()
  expect(button('Review')).toBeDisabled()
  await tap('Close')
  expect(onClose).toHaveBeenCalledOnce()
  expect(onApply).not.toHaveBeenCalled()
})

it('revokes a confirmation after an external change and requires a reset', async () => {
  const { view, onApply } = setup()
  await draw()
  await tap('Review')
  await view.rerender({ outlines: { zone_1: [[-700,100], [900,0], [0,1500]] } })
  expect(screen.queryByText('Confirm on sensor')).toBeNull()
  expect(screen.getByRole('alert')).toHaveTextContent('saved outline changed')
  expect(chart()).toBeDisabled()
  await tap('Reset draft')
  expect(chart()).toBeEnabled()
  expect(button('Review')).toBeDisabled()
  expect(onApply).not.toHaveBeenCalled()
})

it('allows a local draft without write authority or known sensor geometry', async () => {
  const { view, onApply } = setup({ outlines: { zone_1:null } })
  await draw()
  expect(button('Review')).toBeDisabled()
  await tap('Reset draft')
  await view.rerender({ outlines, canApply:false })
  await draw()
  expect(button('Review')).toBeDisabled()
  await view.rerender({ canApply:true })
  await tap('Review')
  await view.rerender({ canApply:false })
  expect(screen.queryByText('Confirm on sensor')).toBeNull()
  expect(onApply).not.toHaveBeenCalled()
})

it('redraws a saved slot without permitting an empty write or changing adjacent slots', async () => {
  const square = [[100, 100], [200, 100], [200, 200], [100, 200]]
  const { onApply } = setup({ outlines: { zone_1:square, zone_2:triangle } })
  expect(chart().querySelectorAll('polygon')).toHaveLength(2)
  await tap('Redraw')
  expect(button('Review')).toBeDisabled()
  expect(button('Redraw')).toBeDisabled()
  await tap('Undo')
  expect(button('Review')).toBeDisabled()
  await tap('Redraw')
  await draw()
  expect(onApply).not.toHaveBeenCalled()
  await tap('Review')
  await tap('Confirm on sensor')
  expect(onApply).toHaveBeenCalledExactlyOnceWith('zone_1', triangle)
  expect(square).toHaveLength(4)
})

it('marks exact current coordinates only on tap and respects target loss and busy state', async () => {
  const name = 'Use target 1 as corner'
  const positions = (x,y) => [{ slot:1, x_mm:x, y_mm:y }]
  const { view, onApply } = setup({ targets:positions(199,299) })
  await select('Sensor slot','entry_1')
  expect(screen.getByText(/doesn’t enable Assumed Presence/)).toBeInTheDocument()
  await view.rerender({ targets:positions(-1866,1014) })
  expect(screen.getByText('X -1.866 m · Y 1.014 m')).toBeInTheDocument()
  await tap(name)
  const old = button(name)
  await view.rerender({ targets:[] })
  expect(screen.queryByRole('button',{ name })).toBeNull()
  await fireEvent.click(old)
  await view.rerender({ targets:positions(1644,1014), busy:true })
  expect(button(name)).toBeDisabled()
  await tap(name)
  await view.rerender({ busy:false })
  await tap(name)
  expect(button('Review')).toBeDisabled()
  await view.rerender({ targets:positions(50,3855) })
  await tap(name)
  expect(screen.getByText('On edge')).toBeInTheDocument()
  expect(screen.getByText(/Geometric preview only/)).toBeInTheDocument()
  await view.rerender({ targets:[] })
  await tap('Review')
  expect(onApply).not.toHaveBeenCalled()
  await tap('Confirm on sensor')
  expect(onApply).toHaveBeenCalledExactlyOnceWith('entry_1', [[-1866,1014],[1644,1014],[50,3855]])
})

it('moves a selected corner from the matching slot without sampling other targets', async () => {
  const { onApply } = setup({ outlines:{ zone_1:triangle }, targets:[
    { slot:1, x_mm:-800, y_mm:1800 }, { slot:3, x_mm:165, y_mm:4002 },
  ] })
  await select('Next tap', '2')
  await tap('Use target 3 as corner')
  await tap('Review')
  expect(screen.queryByText('Mark corner')).toBeNull()
  await tap('Confirm on sensor')
  expect(onApply).toHaveBeenCalledExactlyOnceWith('zone_1', [[-2000,1000],[2000,1000],[165,4002]])
})

it('blocks all controls while busy and reports the parent result', async () => {
  const { view } = setup()
  await draw()
  await view.rerender({ busy:true, message:'Checking sensor' })
  for (const control of [...screen.getAllByRole('button'), ...screen.getAllByRole('combobox')]) {
    expect(control).toBeDisabled()
  }
  expect(screen.getByRole('status')).toHaveTextContent('Checking sensor')
})
