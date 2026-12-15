import { beforeEach, afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import { tick } from 'svelte'
import Journal from '../../src/routes/journal/+page.svelte'
import { JOURNAL_LIMIT, journalLocalDate, journalYesterday } from '$lib/quietAtlas/journalMoments.js'
import { apiGet, apiPost } from '$lib/api.js'

vi.mock('$lib/api.js',()=>({apiGet:vi.fn(),apiPost:vi.fn()}))
const now=new Date('2026-11-30T21:00:00Z')
const today=journalLocalDate(now)
const yesterday=journalYesterday(now)
const archive='2025-01-01'
const row={id:1,timestamp:today+'T18:00:00Z',mode:'working',previous_mode:'general',source:'manual'}
const entry=date=>({date,size_bytes:120,modified_utc:date+'T12:00:00Z'})
const page=(events,total=events.length)=>({events,total,limit:JOURNAL_LIMIT,offset:0})
function setup({fail=false,empty=false}={}){
  vi.mocked(apiGet).mockImplementation(async path=>{
    if(path==='/api/journal/entries')return {entries:[entry(yesterday),entry(archive)]}
    if(path.startsWith('/api/events/activity'))return page(empty?[]:[row])
    if(path.startsWith('/api/events/lights')){
      if(fail)throw Error('fixture unavailable')
      return page(empty?[]:[{id:1,timestamp:today+'T19:00:00Z',light_id:'1',light_name:'Desk light',bri_before:0,bri_after:42,hue_after:0,trigger:'ws'}])
    }
    if(path.startsWith('/api/events/sonos'))return page([])
    if(path.startsWith('/api/journal/'))return {date:path.split('/').at(-1),markdown:'# Saved summary\n\n## Modes\n- **Worked** — 1h (estimated).\n<script>bad()</script>'}
    throw Error('Unexpected request '+path)
  })
  vi.mocked(apiPost).mockResolvedValue({status:'ok'})
}
beforeEach(()=>{vi.clearAllMocks();vi.useFakeTimers({toFake:['Date']});vi.setSystemTime(now)})
afterEach(()=>{cleanup();vi.useRealTimers()})

/** @param {Date} clock */
function useCalendarClock(clock) {
  vi.useRealTimers()
  vi.useFakeTimers({toFake:['Date','setTimeout','clearTimeout']})
  vi.setSystemTime(clock)
}

it('shows recorded modes, light settings, source and trigger in the selected day',async()=>{
  setup()
  render(Journal)
  await screen.findByText('Recorded mode · Working')
  expect(screen.getByText('Previous recorded mode · General')).toBeInTheDocument()
  expect(screen.getByText('Source · Manual')).toBeInTheDocument()
  expect(screen.getByText('Recorded trigger · Dashboard request')).toBeInTheDocument()
  expect(screen.getByText('Before 0 · After 42')).toBeInTheDocument()
  expect(screen.getByText('Before not recorded · After 0')).toBeInTheDocument()
  expect(screen.getAllByText('Bounded result')).toHaveLength(3)
  expect(screen.getByLabelText('Choose a date')).toHaveValue(today)
  expect(screen.getByText(/No saved summary for this date yet/)).toBeInTheDocument()
  expect(apiPost).not.toHaveBeenCalled()
  expect(apiGet).toHaveBeenCalledWith('/api/events/activity?days=7&limit=200&offset=0')
  await fireEvent.click(screen.getByRole('button',{name:'Music'}))
  expect(screen.queryByText('Recorded mode · Working')).toBeNull()
  expect(screen.getByText(/No records for this date and filter in the bounded results/)).toBeInTheDocument()
})

it('presents working and sleeping logged during an Away hold only as recorded modes',async()=>{
  setup()
  // The activity feed can carry these legacy modes while the engine remains Away.
  // It does not carry the hold or the effective state.
  const original = vi.mocked(apiGet).getMockImplementation()
  vi.mocked(apiGet).mockImplementation(async path=>{
    if(path.startsWith('/api/events/activity')) return page([
      {...row, id:2, mode:'sleeping', previous_mode:'working', timestamp:today+'T20:00:00Z'},
      {...row, source:'pc_agent'},
    ])
    return original?.(path)
  })
  render(Journal)
  await screen.findByText('Recorded mode · Sleeping')
  expect(screen.getByText('Recorded mode · Working')).toBeInTheDocument()
  expect(screen.getByText('Previous recorded mode · Working')).toBeInTheDocument()
  expect(screen.getByText(/Recorded modes may differ from the effective house state or activity/)).toBeInTheDocument()
  expect(screen.queryByText(/House State ·|Activity ·/)).toBeNull()
})

it('displays both Indianapolis fall-back times and merges feeds at microsecond precision',async()=>{
  vi.setSystemTime(new Date('2026-11-01T12:00:00Z'))
  setup()
  const original = vi.mocked(apiGet).getMockImplementation()
  vi.mocked(apiGet).mockImplementation(async path=>{
    if(path.startsWith('/api/events/activity')) return page([
      {...row, id:5, timestamp:'2026-11-01T06:30:00.123001Z'},
      {...row, id:3, mode:'gaming', timestamp:'2026-11-01T05:30:00Z'},
    ])
    if(path.startsWith('/api/events/lights')) return page([
      {id:1, timestamp:'2026-11-01T06:30:00.123002', light_id:'1', light_name:'Desk light'},
    ])
    if(path.startsWith('/api/events/sonos')) return page([
      {id:2, timestamp:'2026-11-01T01:30:00.123002-05:00', event_type:'play'},
    ])
    return original?.(path)
  })
  const {container}=render(Journal)
  await screen.findByText('Recorded mode · Gaming')
  expect([...container.querySelectorAll('.timeline time')].map(time=>time.textContent)).toEqual([
    '1:30 AM EST', '1:30 AM EST', '1:30 AM EST', '1:30 AM EDT',
  ])
  expect([...container.querySelectorAll('.timeline strong')].map(title=>title.textContent)).toEqual([
    'Desk light', 'Play recorded', 'Recorded mode · Working', 'Recorded mode · Gaming',
  ])
})

it('keeps archived summaries and escapes generated markdown text',async()=>{
  setup()
  const {container}=render(Journal)
  await screen.findByText('Recorded mode · Working')
  await fireEvent.change(screen.getByLabelText('Choose a date'),{target:{value:archive}})
  await screen.findByRole('heading',{name:'Saved summary'})
  expect(screen.getByText(/archive for older days/)).toBeInTheDocument()
  expect(screen.getByText(/Mode durations may include estimates/)).toBeInTheDocument()
  expect(container.querySelector('.journal-content script')).toBeNull()
  expect(screen.getByText('<script>bad()</script>')).toBeInTheDocument()
  expect(apiPost).not.toHaveBeenCalled()
})
it('distinguishes failed history from empty history and uses explicit generation',async()=>{
  setup({fail:true,empty:true})
  render(Journal)
  await screen.findByText('Unavailable')
  expect(screen.getByText(/History is incomplete for this date and filter/)).toBeInTheDocument()
  await fireEvent.click(screen.getByRole('button',{name:'Lighting'}))
  expect(screen.getByText(/Moment history unavailable for this date and filter/)).toBeInTheDocument()
  await fireEvent.click(screen.getByRole('button',{name:'Generate yesterday'}))
  await waitFor(()=>expect(apiPost).toHaveBeenCalledWith('/api/journal/generate/'+yesterday))
  await screen.findByRole('heading',{name:'Saved summary'})
  expect(screen.getByLabelText('Choose a date')).toHaveValue(yesterday)
  await waitFor(()=>expect(screen.getByRole('button',{name:'Regenerate'})).toBeEnabled())
  await fireEvent.click(screen.getByRole('button',{name:'Regenerate'}))
  await waitFor(()=>expect(apiPost).toHaveBeenCalledTimes(2))
})

it('discards a pending day after rapid selection and preserves the newer selection’s successful sources', async()=>{
  setup()
  const original = vi.mocked(apiGet).getMockImplementation()
  let release = (/** @type {unknown} */ _value)=>{}
  const pending = new Promise(resolve=>{release=resolve})
  const older = '2026-11-28'
  let activityRequests = 0
  vi.mocked(apiGet).mockImplementation(async path=>{
    if(path.startsWith('/api/events/activity')) {
      activityRequests++
      if(activityRequests===1)return pending
      if(activityRequests===2)return page([{...row,mode:'sleeping',timestamp:older+'T20:00:00Z'}])
      return page([{...row,mode:'gaming'}])
    }
    if(path.startsWith('/api/events/lights')) throw Error('unavailable')
    return original?.(path)
  })
  render(Journal)
  const picker = screen.getByLabelText('Choose a date')
  await waitFor(()=>expect(picker).toBeEnabled())
  await fireEvent.change(picker,{target:{value:older}})
  await screen.findByText('Recorded mode · Sleeping')
  expect(screen.getByText('Unavailable')).toBeInTheDocument()
  await fireEvent.change(picker,{target:{value:today}})
  await screen.findByText('Recorded mode · Gaming')
  release(page([row]))
  await new Promise(resolve=>setTimeout(resolve,0))
  expect(screen.getByText('Recorded mode · Gaming')).toBeInTheDocument()
  expect(screen.queryByText('Recorded mode · Working')).toBeNull()
  expect(screen.queryByText('Recorded mode · Sleeping')).toBeNull()
})

it('rolls the recent window at Indianapolis midnight and keeps the selected day', async()=>{
  setup()
  useCalendarClock(new Date('2026-12-01T04:59:59Z'))
  render(Journal)
  await vi.advanceTimersByTimeAsync(0)

  const picker = /** @type {HTMLSelectElement} */ (screen.getByLabelText('Choose a date'))
  expect(picker).toHaveValue(today)
  expect(screen.getByText('TODAY')).toBeInTheDocument()
  expect(picker.options[0].value).toBe(today)

  await vi.advanceTimersByTimeAsync(1000)

  expect(screen.queryByText('TODAY')).toBeNull()
  expect(picker).toHaveValue(today)
  expect(picker.options[0].value).toBe('2026-12-01')
  expect(picker.querySelector('option[value="2026-11-24"]')).toBeNull()

  await fireEvent.change(picker,{target:{value:'2026-12-01'}})
  expect(screen.getByText('TODAY')).toBeInTheDocument()
  expect(apiPost).not.toHaveBeenCalled()
})

it.each([
  ['spring forward', '2026-03-08T05:00:00Z', 23, '2026-03-09'],
  ['fall back', '2026-11-01T04:00:00Z', 25, '2026-11-02'],
])('uses the local day length across %s', async(_transition, start, hours, nextDate)=>{
  setup({empty:true})
  useCalendarClock(new Date(start))
  render(Journal)
  await vi.advanceTimersByTimeAsync(hours * 3600000 - 1)
  expect(screen.getByText('TODAY')).toBeInTheDocument()
  const picker = /** @type {HTMLSelectElement} */ (screen.getByLabelText('Choose a date'))
  expect([...picker.options].map(option=>option.value)).not.toContain(nextDate)

  await vi.advanceTimersByTimeAsync(1)
  expect(screen.queryByText('TODAY')).toBeNull()
  expect([...picker.options].map(option=>option.value)).toContain(nextDate)
  expect(apiPost).not.toHaveBeenCalled()
})

it('reconciles Refresh before the timer and reloads the selected day only once', async()=>{
  setup()
  render(Journal)
  await screen.findByText('Recorded mode · Working')
  const picker = screen.getByLabelText('Choose a date')
  vi.mocked(apiGet).mockClear()
  vi.setSystemTime(new Date('2026-12-01T05:00:00Z'))

  await fireEvent.click(screen.getByRole('button',{name:'Refresh'}))
  await fireEvent(document,new Event('visibilitychange'))
  expect(picker).toHaveValue(today)
  expect(screen.queryByText('TODAY')).toBeNull()
  expect(screen.getByRole('option',{name:'Tuesday, December 1, 2026'})).toBeInTheDocument()
  expect(apiGet).toHaveBeenCalledTimes(3)
  expect(apiPost).not.toHaveBeenCalled()
})

it('keeps an unsaved day selected after several hidden days and discards its pending coverage', async()=>{
  setup()
  const visibility = vi.spyOn(document,'visibilityState','get').mockReturnValue('hidden')
  try {
    render(Journal)
    await screen.findByText('Recorded mode · Working')
    const original = vi.mocked(apiGet).getMockImplementation()
    let release = (/** @type {unknown} */ _value)=>{}
    const pending = new Promise(resolve=>{release=resolve})
    vi.mocked(apiGet).mockImplementation(async path=>path.startsWith('/api/events/activity') ? pending : original?.(path))
    await fireEvent.click(screen.getByRole('button',{name:'Refresh'}))
    expect(screen.getByText('Reading recorded moments…')).toBeInTheDocument()
    vi.mocked(apiGet).mockClear()
    vi.setSystemTime(new Date('2026-12-08T18:00:00Z'))
    await fireEvent(document,new Event('visibilitychange'))
    expect(screen.getByText('TODAY')).toBeInTheDocument()

    visibility.mockReturnValue('visible')
    await fireEvent(document,new Event('visibilitychange'))
    const picker = /** @type {HTMLSelectElement} */ (screen.getByLabelText('Choose a date'))
    expect(picker).toHaveValue(today)
    expect([...picker.options].slice(0,8).map(option=>option.value)).toEqual([
      '2026-12-08','2026-12-07','2026-12-06','2026-12-05','2026-12-04','2026-12-03','2026-12-02',today,
    ])
    expect(screen.queryByText('TODAY')).toBeNull()
    expect(screen.getByText(/archive for older days/)).toBeInTheDocument()
    expect(screen.queryByText('Bounded result')).toBeNull()

    release(page([row]))
    await pending
    await tick()
    expect(screen.queryByText('Recorded mode · Working')).toBeNull()
    expect(screen.queryByRole('button',{name:'Refresh'})).toBeNull()
    expect(apiGet).not.toHaveBeenCalled()
    expect(apiPost).not.toHaveBeenCalled()
  } finally {
    visibility.mockRestore()
  }
})

it('cleans up its midnight timer and visibility listener on unmount', async()=>{
  setup()
  useCalendarClock(now)
  const {unmount} = render(Journal)
  await vi.advanceTimersByTimeAsync(0)
  expect(vi.getTimerCount()).toBe(1)
  unmount()
  expect(vi.getTimerCount()).toBe(0)
  vi.mocked(apiGet).mockClear()

  await vi.advanceTimersByTimeAsync(86400000)
  await fireEvent(document,new Event('visibilitychange'))
  expect(vi.getTimerCount()).toBe(0)
  expect(apiGet).not.toHaveBeenCalled()
  expect(apiPost).not.toHaveBeenCalled()
})

it('keeps recorded volume and provenance visible in Music without further requests',async()=>{
  setup()
  const original = vi.mocked(apiGet).getMockImplementation()
  vi.mocked(apiGet).mockImplementation(async path=>{
    if(path.startsWith('/api/events/sonos')) return page([
      {id:3,timestamp:today+'T17:00:00Z',event_type:'volume',volume:0,triggered_by:'manual'},
      {id:2,timestamp:today+'T16:00:00Z',event_type:'play',volume:32,favorite_title:'Morning',triggered_by:'auto'},
      {id:1,timestamp:today+'T15:00:00Z',event_type:'volume',volume:null,triggered_by:'manual'},
    ])
    return original?.(path)
  })
  render(Journal)
  await screen.findByText('Recorded volume: 0%')
  const reads = vi.mocked(apiGet).mock.calls.length
  await fireEvent.click(screen.getByRole('button',{name:'Music'}))
  expect(screen.getByText('Recorded volume: 0%')).toBeInTheDocument()
  expect(screen.getByText('Morning · Recorded volume: 32%')).toBeInTheDocument()
  expect(screen.getByText('Volume not recorded')).toBeInTheDocument()
  expect(screen.getAllByText('Manual request')).toHaveLength(2)
  expect(screen.getByText('Automation')).toBeInTheDocument()
  expect(screen.queryByText('Desk light')).toBeNull()
  expect(apiGet).toHaveBeenCalledTimes(reads)
  expect(apiPost).not.toHaveBeenCalled()
})
