import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, fireEvent } from '@testing-library/svelte'
import GuestBar from '../../src/routes/guest/bar/+page.svelte'

const menu = {
  active: true, session_id: 4, name: 'Game night', last_call: true,
  recipes: [{ id: 12, name: 'June cup', category: 'mocktail', glass_type: 'highball' }]
}
const receipt = { id: 7, recipe_name: 'June cup', status: 'pending' }
const reply = (body, status = 200) => new Response(JSON.stringify(body), { status })
let api

beforeEach(() => {
  sessionStorage.setItem('homehub.guest.bar.order', '0')
  api = vi.fn(async () => reply(menu))
  vi.stubGlobal('fetch', api)
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

async function choose() {
  render(GuestBar)
  await fireEvent.click(await screen.findByRole('button', { name: /June cup/ }))
  const send = screen.getByRole('button', { name: 'Place order' })
  expect(send).toBeDisabled()
  await fireEvent.input(screen.getByLabelText('Your name'), { target: { value: ' Lee ' } })
  await fireEvent.input(screen.getByLabelText(/Requests/), { target: { value: '  No ice ' } })
  return send
}

it('orders the selected drink once and restores only the receipt through the guest gateway', async () => {
  const send = await choose()
  expect(screen.getByText(/Last call/)).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Music & lights' })).toHaveAttribute('href', '/guest/vibe')
  api.mockResolvedValueOnce(reply(receipt))
  await fireEvent.click(send)
  expect(await screen.findByText('Order received')).toBeInTheDocument()
  expect(api.mock.calls.map(call => call[0])).toEqual(['/api/guest/bar/menu', '/api/guest/bar/orders'])
  expect(api.mock.calls[1][1].method).toBe('POST')
  expect(JSON.parse(api.mock.calls[1][1].body)).toEqual({
    session_id: 4, recipe_id: 12, guest_name: 'Lee', notes: 'No ice'
  })
  cleanup()
  api.mockResolvedValueOnce(reply({ ...receipt, status: 'ready' }))
  render(GuestBar)
  expect(await screen.findByText('Ready for pickup')).toBeInTheDocument()
  expect(api.mock.calls[2][0]).toBe('/api/guest/bar/orders/7')
  expect(api.mock.calls.filter(([,o]) => o.method === 'POST')).toHaveLength(1)
})

it('preserves the ticket when switching to music before confirmation arrives', async () => {
  const send = await choose()
  /** @type {((result: Response) => void)} */
  let complete = () => { throw new Error('Order has not started') }
  api.mockReturnValueOnce(new Promise(resolve => { complete = resolve }))
  await fireEvent.click(send)
  cleanup()
  complete(reply(receipt))
  await vi.waitFor(() => expect(sessionStorage.getItem('homehub.guest.bar.order')).toBe('7'))
  api.mockResolvedValueOnce(reply({ ...receipt, status: 'making' }))
  render(GuestBar)
  expect(await screen.findByText('Being made')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Back to menu/ })).toBeNull()
})

it('keeps a LAN preview informational and never renders a host-app link', async () => {
  api.mockResolvedValueOnce(reply({}, 403)).mockResolvedValueOnce(reply({
    bar_summary: { total_bottles: 6, makeable_count: 1 }, bar_app_url: 'http://host.invalid'
  }))
  render(GuestBar)
  expect(await screen.findByText('Behind the bar')).toBeInTheDocument()
  expect(document.querySelector('a[href^="http"]')).toBeNull()
  expect(screen.queryByRole('button')).toBeNull()
})

it('clears order details on invitation expiry', async () => {
  const send = await choose()
  api.mockResolvedValueOnce(reply({}, 401))
  await fireEvent.click(send)
  expect(await screen.findByText(/new invitation/)).toBeInTheDocument()
  expect(screen.queryByText('June cup')).toBeNull()
  expect(screen.queryByRole('textbox')).toBeNull()
})

it.each(['connection', 'missing', 'refused'])('hides the old suggestion after a failed %s refresh and recovers', async kind => {
  const snapshot = name => reply({
    status: 'ok',
    bar_summary: { total_bottles: 6, makeable_count: 1, suggested: { name } },
  })
  api.mockResolvedValueOnce(reply({}, 403)).mockResolvedValueOnce(snapshot('Old selection'))
  api.mockResolvedValueOnce(reply({}, 403))
  if (kind === 'connection') api.mockResolvedValueOnce(reply({}, 502))
  else if (kind === 'refused') api.mockResolvedValueOnce(reply({ status: 'error', bar_summary: { total_bottles: 88 } }))
  else api.mockResolvedValueOnce(reply({}))
  api.mockResolvedValueOnce(reply({}, 403)).mockResolvedValueOnce(snapshot('New selection'))
  render(GuestBar)
  expect(await screen.findByText('Try Old selection')).toBeVisible()
  document.dispatchEvent(new Event('visibilitychange'))
  expect(await screen.findByRole('alert')).toBeVisible()
  expect(screen.getByText('Last bar report')).toBeVisible()
  expect(screen.getByText('6')).toBeVisible()
  expect(screen.queryByText(/Old selection|drinks you can make/)).toBeNull()
  await fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await screen.findByText('Try New selection')).toBeVisible()
  expect(screen.queryByText('Last bar report')).toBeNull()
  expect(screen.queryByRole('alert')).toBeNull()
  expect(api).toHaveBeenCalledTimes(6)
  expect(api.mock.calls.filter(([, options]) => options.method === 'POST')).toHaveLength(0)
})

it('rejects a stale order and refreshes the menu without another POST', async () => {
  const send = await choose()
  api.mockResolvedValueOnce(reply({}, 409)).mockResolvedValueOnce(reply({ active: false, recipes: [] }))
  await fireEvent.click(send)
  expect(await screen.findByText('The bar is closed')).toBeInTheDocument()
  expect(api.mock.calls.filter(([,o]) => o.method === 'POST')).toHaveLength(1)
  expect(screen.queryByText('June cup')).toBeNull()
})

it('polls the submitted drink and party state until guest access ends', async () => {
  const send = await choose()
  vi.useFakeTimers()
  api.mockResolvedValueOnce(reply(receipt)).mockResolvedValueOnce(reply({ ...receipt, status: 'making' }))
    .mockResolvedValueOnce(reply(menu)).mockResolvedValueOnce(reply({}, 401))
  await fireEvent.click(send)
  await vi.advanceTimersByTimeAsync(5100)
  expect(screen.getByText('Being made')).toBeInTheDocument()
  await vi.advanceTimersByTimeAsync(10000)
  expect(screen.queryByText('June cup')).toBeNull()
  expect(api.mock.calls.map(call => call[0])).toEqual([
    '/api/guest/bar/menu', '/api/guest/bar/orders', '/api/guest/bar/orders/7', '/api/guest/bar/menu', '/api/guest/bar/orders/7'
  ])
})

it('combines mocktail and search filters and clears an empty result', async () => {
  api.mockResolvedValueOnce(reply({ ...menu, recipes: [...menu.recipes,
    { id: 13, name: 'Gold rush', category: 'classic' }] }))
  render(GuestBar)
  await fireEvent.click(await screen.findByRole('button', { name: 'Mocktails' }))
  expect(screen.queryByText('Gold rush')).toBeNull()
  await fireEvent.input(screen.getByLabelText('Find a drink'), { target: { value: 'Gold' } })
  await fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
  expect(screen.getByRole('button', { name: /Gold rush/ })).toBeInTheDocument()
})

it('shows the current stage and lets a served guest return to the menu', async () => {
  const send = await choose()
  api.mockResolvedValueOnce(reply({ ...receipt, status: 'delivered' }))
  await fireEvent.click(send)
  expect(await screen.findByText('Served')).toHaveAttribute('aria-current', 'step')
  await fireEvent.click(screen.getByRole('button', { name: /Back to menu/ }))
  expect(await screen.findByText('Choose a drink')).toBeInTheDocument()
  expect(sessionStorage.getItem('homehub.guest.bar.order')).toBe('0')
})

it('keeps a guest ticket visible for last call and reports closure without reordering', async () => {
  sessionStorage.setItem('homehub.guest.bar.order','7')
  let closed = false
  api.mockImplementation(async path => path.endsWith('/menu') ?
    reply(closed ? {active:false,recipes:[]} : menu) :
    reply({...receipt,status:closed ? 'cancelled' : 'making'}))
  render(GuestBar)
  expect(await screen.findByText('Being made')).toBeVisible()
  expect(await screen.findByText('Last call')).toBeVisible()
  closed = true
  document.dispatchEvent(new Event('visibilitychange'))
  expect(await screen.findByText('The bar is closed')).toBeVisible()
  expect(await screen.findByText('Order cancelled')).toBeVisible()
  expect(screen.queryByText('Last call')).toBeNull()
  expect(api.mock.calls.some(([,o]) => o.method === 'POST')).toBe(false)
})

it.each([
  [true, true, 'ticket'], [true, false, 'ticket'],
  [true, true, 'menu'], [true, false, 'menu'], [false, false, 'menu'], [false, true, 'menu'],
  [true, true, 'stale'], [false, true, 'refused'], [true, true, 'limited']
])('withholds outdated directions after a failed refresh (ticket %s, active %s, %s)', async (ticket, active, failed) => {
  if (ticket) sessionStorage.setItem('homehub.guest.bar.order','7')
  let failing = false
  api.mockImplementation(async path => {
    if (path.endsWith('/menu')) {
      if (failing && failed === 'menu') return reply({},502)
      if (failing && failed === 'stale') return reply({ ...menu, stale:true })
      if (failing && failed === 'refused') return reply({ ...menu, status:'error' })
      return reply(active ? menu : {active:false,recipes:[]})
    }
    if (failing && (failed === 'ticket' || failed === 'limited')) return reply({}, failed === 'limited' ? 429 : 502)
    return reply({...receipt, status:'ready'})
  })
  render(GuestBar)
  const heading = active ? 'Last call' : 'The bar is closed'
  expect(await screen.findByText(heading)).toBeVisible()
  failing = true
  document.dispatchEvent(new Event('visibilitychange'))
  expect(await screen.findByRole('alert')).toBeVisible()
  expect(document.body).not.toHaveTextContent(/Last call|final order|ordering has ended|bar is closed|come pick it up|Choose a drink/i)
  if (ticket) {
    expect(sessionStorage.getItem('homehub.guest.bar.order')).toBe('7')
    expect(screen.getByText(/Last reported order/i)).toBeVisible()
    expect(screen.getByText('June cup')).toBeVisible()
  }
  failing = false
  await fireEvent.click(screen.getByRole('button',{ name:'Retry' }))
  expect(await screen.findByText(heading)).toBeVisible()
  expect(screen.queryByRole('alert')).toBeNull()
  expect(api.mock.calls.some(([,o]) => o.method === 'POST')).toBe(false)
})

it('retains a guest draft through a failed menu refresh without placing an order', async () => {
  await choose()
  api.mockResolvedValueOnce(reply({},429))
  document.dispatchEvent(new Event('visibilitychange'))
  expect(await screen.findByRole('alert')).toBeVisible()
  expect(screen.queryByRole('button',{ name:'Place order' })).toBeNull()
  await fireEvent.click(screen.getByRole('button',{ name:'Retry' }))
  expect(await screen.findByLabelText('Your name')).toHaveValue(' Lee ')
  expect(screen.getByLabelText(/Requests/)).toHaveValue('  No ice ')
  expect(api.mock.calls.some(([,o]) => o.method === 'POST')).toBe(false)
})

it('waits for a current menu when the previous ticket disappears', async () => {
  sessionStorage.setItem('homehub.guest.bar.order','7')
  /** @type {(response: Response) => void} */
  let finish = () => { throw new Error('Refresh did not start') }
  api.mockResolvedValueOnce(reply(receipt)).mockResolvedValueOnce(reply(menu))
    .mockResolvedValueOnce(reply({},404)).mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
  render(GuestBar)
  expect(await screen.findByText('Last call')).toBeVisible()
  document.dispatchEvent(new Event('visibilitychange'))
  expect(await screen.findByText(/order is no longer available/)).toBeVisible()
  expect(api).toHaveBeenCalledTimes(4)
  expect(document.body).not.toHaveTextContent(/Last call|Choose a drink|June cup|Your order|final order/i)
  expect(screen.queryByRole('button',{name:/June cup/})).toBeNull()
  finish(reply({ active:false, recipes:[] }))
  expect(await screen.findByText('The bar is closed')).toBeVisible()
  expect(api.mock.calls.some(([,o]) => o.method === 'POST')).toBe(false)
})
