import { beforeEach, afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/svelte'
import { tick } from 'svelte'
import Journal from '../../src/routes/journal/+page.svelte'
import { deskReading } from '$lib/quietAtlas/journalDesk.js'
import { JOURNAL_LIMIT, journalInstant, journalLocalDate, journalYesterday } from '$lib/quietAtlas/journalMoments.js'
import { requestFailure } from '$lib/requestErrors.js'
import { apiGet, apiPost } from '$lib/api.js'
import { ownerLockEvent } from '$lib/quietAtlas/ownerLockEvents.js'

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
  vi.mocked(apiPost).mockImplementation(async path=>({status:'ok', date:path.split('/').at(-1)}))
}
beforeEach(()=>{vi.clearAllMocks();vi.useFakeTimers({toFake:['Date']});vi.setSystemTime(now)})
afterEach(()=>{cleanup();vi.unstubAllGlobals();vi.useRealTimers()})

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

function historyFixture() {
  return {
    date: today,
    scenes: { truncated: false, items: [
      {timestamp: today+'T18:34:00Z', name: 'Private sunset', source: 'guest'},
    ] },
    checkpoints: { truncated: false, items: [
      {timestamp: today+'T18:35:00Z', state: {
        house:'home', activity:'relax', source:'automatic_relax', mode_override:false, light_override:true,
      }},
    ] },
  }
}

const historyReply = () => ({ok:true, status:200, json:async()=>historyFixture()})
async function openHistory() {
  const button = await screen.findByRole('button', {name:'Time Machine'})
  await fireEvent.click(button)
  expect(button).toHaveAttribute('aria-expanded', 'true')
  return within(screen.getByRole('region', {name:'Time Machine'}))
}

it('opens on demand, seeks, steps and keeps all existing filters and writes independent', async()=>{
  setup()
  const get = vi.fn().mockResolvedValue(historyReply())
  vi.stubGlobal('fetch', get)
  render(Journal)
  await screen.findByText('Desk light')
  await fireEvent.click(screen.getByRole('button',{name:'Music'}))
  const reads = vi.mocked(apiGet).mock.calls.length
  expect(get).not.toHaveBeenCalled()
  const panel = await openHistory()
  await panel.findByText('Private sunset')
  expect(get).toHaveBeenCalledWith('/api/journal/history/'+today, expect.objectContaining({
    method:'GET', mode:'same-origin', cache:'no-store', credentials:'same-origin', redirect:'error',
  }))
  expect(panel.getByText('Source · Guest request tag')).toBeInTheDocument()
  const slider = panel.getByRole('slider',{name:'Time on '+today+' in Indianapolis'})
  expect(slider).toHaveAttribute('aria-valuetext','2:00:00 PM EST')
  expect(panel.getByText('Desk light')).toBeInTheDocument()
  expect(panel.getByText(/Power unknown/)).toBeInTheDocument()
  expect(panel.getByText(/0 → 42/)).toBeInTheDocument()
  expect(panel.getByRole('button',{name:'Next recorded instant'})).toBeDisabled()
  await fireEvent.click(panel.getByRole('button',{name:'Previous recorded instant'}))
  expect(slider).toHaveAttribute('aria-valuetext','1:35:00 PM EST')
  expect(panel.getByText('Home')).toBeInTheDocument()
  expect(panel.getByText('Activity · Relaxing')).toBeInTheDocument()
  expect(panel.getByText('Mode override inactive · Light override active')).toBeInTheDocument()
  expect(panel.getByText('Checkpoint source · Automatic Relax')).toBeInTheDocument()
  expect(panel.queryByText('Desk light')).toBeNull()
  await fireEvent.click(panel.getByRole('button',{name:'Zoom to hour'}))
  expect(slider).toHaveAttribute('min','785')
  expect(slider).toHaveAttribute('max','845')
  await fireEvent.input(slider,{target:{value:'810'}})
  await fireEvent.click(panel.getByRole('button',{name:'Full day'}))
  expect(slider).toHaveAttribute('min','0')
  expect(slider).toHaveAttribute('aria-valuetext','1:30:00 PM EST')
  expect(panel.getByText('No record at this instant')).toBeInTheDocument()
  expect(panel.getByText('Earlier records')).toBeInTheDocument()
  expect(panel.queryByText('At this instant')).toBeNull()
  expect(panel.queryByText('Private sunset')).toBeNull()
  expect(panel.queryByText('Home')).toBeNull()
  await fireEvent.click(panel.getByRole('button',{name:'Next recorded instant'}))
  expect(slider).toHaveAttribute('aria-valuetext','1:34:00 PM EST')
  expect(panel.getByText('Private sunset')).toBeInTheDocument()
  expect(screen.getByRole('button',{name:'Music'})).toHaveAttribute('aria-pressed','true')
  expect(get).toHaveBeenCalledTimes(1)
  expect(apiGet).toHaveBeenCalledTimes(reads)
  expect(apiPost).not.toHaveBeenCalled()
})

it('keeps out-of-order disputed light rows, missing settings and zero separate from power',async()=>{
  setup()
  const original = vi.mocked(apiGet).getMockImplementation()
  const same = {light_id:'3', light_name:'Kitchen', timestamp:today+'T20:15:00.000002Z'}
  vi.mocked(apiGet).mockImplementation(async path=>{
    if(path.startsWith('/api/events/lights')) return page([
      {...same, id:1, timestamp:today+'T20:15:00.000001Z', trigger:'scene'},
      {...same, id:2, trigger:'ws', bri_before:42, bri_after:0, ct_before:345, ct_after:345},
      {...same, id:3, trigger:'automation', bri_before:42, bri_after:70},
    ])
    return original?.(path)
  })
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:false,status:403}))
  render(Journal)
  const panel = await openHistory()
  await panel.findByText(/Unlock owner controls/)
  expect(panel.getByText(/Lighting incomplete/)).toBeInTheDocument()
  expect(panel.getByText(/Order and cause are unknown/)).toBeInTheDocument()
  expect(panel.getAllByText('Kitchen')).toHaveLength(2)
  expect(panel.getByText(/42 → 0/)).toBeInTheDocument()
  expect(panel.getByText(/42 → 70/)).toBeInTheDocument()
  expect(panel.getByText(/345 → 345 \(unchanged\)/)).toBeInTheDocument()
  expect(panel.getByText('Trigger · Dashboard request')).toBeInTheDocument()
  expect(panel.getByText('Trigger · Automation')).toBeInTheDocument()
  await fireEvent.click(panel.getByRole('button',{name:'Previous recorded instant'}))
  expect(panel.getByText('No settings recorded')).toBeInTheDocument()
  expect(panel.getByRole('slider')).toHaveAttribute('aria-valuetext','3:15:00.000001 PM EST')
  expect(apiPost).not.toHaveBeenCalled()
})

it('removes private values, cursor and markers on lock here, in another tab, or on pagehide',async()=>{
  setup()
  let lockElsewhere = () => {}
  vi.stubGlobal('BroadcastChannel', class {
    addEventListener(type, listener) { lockElsewhere = () => listener({data:'locked'}) }
    close() {}
  })
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(historyReply()))
  render(Journal)
  for (const lock of [()=>window.dispatchEvent(new Event(ownerLockEvent)), ()=>lockElsewhere(),
    ()=>window.dispatchEvent(new Event('pagehide'))]) {
    const panel = await openHistory()
    await panel.findByText('Private sunset')
    await fireEvent.click(panel.getByRole('button',{name:'Previous recorded instant'}))
    expect(panel.getByRole('slider')).toHaveAttribute('aria-valuetext','1:35:00 PM EST')
    lock()
    await tick()
    expect(panel.queryByText('Private sunset')).toBeNull()
    expect(panel.queryByText('Home')).toBeNull()
    expect(panel.getByRole('slider')).toHaveAttribute('aria-valuetext','2:00:00 PM EST')
    await fireEvent.click(panel.getByRole('button',{name:'Previous recorded instant'}))
    expect(panel.getByRole('slider')).toHaveAttribute('aria-valuetext','1:00:00 PM EST')
    await fireEvent.click(panel.getByRole('button',{name:'Time Machine'}))
  }
})

it.each(['lock','close','archive','refresh'])('discards delayed owner JSON after %s',async(action)=>{
  setup()
  let release = () => {}
  const pending = new Promise(resolve=>{release=()=>resolve(historyFixture())})
  const json = vi.fn(()=>pending)
  const get = vi.fn().mockResolvedValue({ok:true,status:200,json})
  vi.stubGlobal('fetch', get)
  render(Journal)
  const panel = await openHistory()
  await waitFor(()=>expect(json).toHaveBeenCalled())
  if(action==='lock')window.dispatchEvent(new Event(ownerLockEvent))
  if(action==='close')await fireEvent.click(panel.getByRole('button',{name:'Time Machine'}))
  if(action==='archive')await fireEvent.change(screen.getByLabelText('Choose a date'),{target:{value:archive}})
  if(action==='refresh')await fireEvent.click(screen.getByRole('button',{name:'Refresh'}))
  expect(get.mock.calls[0][1].signal.aborted).toBe(true)
  release()
  await pending
  await tick()
  expect(screen.queryByText('Private sunset')).toBeNull()
  expect(screen.queryByText('Home')).toBeNull()
  if(action==='archive')expect(screen.queryByRole('button',{name:'Time Machine'})).toBeNull()
  expect(get).toHaveBeenCalledTimes(1)
  expect(apiPost).not.toHaveBeenCalled()
})

it('uses each opening time for the private read and preserves the original moment read time through rollover',async()=>{
  setup({empty:true})
  vi.setSystemTime(new Date(today+'T17:00:00Z')) // Indianapolis noon
  const fixture = historyFixture()
  fixture.scenes.items[0].timestamp = today+'T17:10:00Z'
  const observed = fixture.checkpoints.items[0]
  observed.timestamp = today+'T17:20:00.012345Z'
  const get = vi.fn().mockImplementation(async()=>({ok:true,status:200,json:async()=>fixture}))
  vi.stubGlobal('fetch',get)
  render(Journal)
  const button = await screen.findByRole('button',{name:'Time Machine'})
  vi.setSystemTime(new Date(today+'T17:30:00Z'))
  const panel = await openHistory()
  await panel.findByText('Private sunset')
  const slider = panel.getByRole('slider')
  expect(slider).toHaveAttribute('aria-valuetext','12:20:00.012345 PM EST')
  expect(panel.getByText(/requested on 2026-11-30 at 12:00 PM EST/)).toBeInTheDocument()
  await fireEvent.click(button)
  observed.timestamp = '2026-12-01T04:59:59.999999Z'
  vi.setSystemTime(new Date('2026-12-01T05:02:00Z'))
  const reopened = await openHistory()
  await reopened.findByText('Private sunset')
  expect(reopened.getByRole('slider')).toHaveAttribute('aria-valuetext','11:59:59.999999 PM EST')
  expect(get.mock.calls.map(call=>call[0])).toEqual(Array(2).fill('/api/journal/history/'+today))
  expect(apiPost).not.toHaveBeenCalled()
})

it('marks the synthetic end boundary plainly and leaves Away activity unreported', async()=>{
  setup({empty:true})
  const fixture = {
    date:yesterday, scenes:{items:[],truncated:false},
    checkpoints:{items:[{timestamp:yesterday+'T18:00:00Z',state:{house:'away',activity:null}}],truncated:false},
  }
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:true,status:200,json:async()=>fixture}))
  render(Journal)
  await screen.findByRole('button',{name:'Time Machine'})
  await fireEvent.change(screen.getByLabelText('Choose a date'),{target:{value:yesterday}})
  const panel = await openHistory()
  await panel.findByText('Away')
  expect(panel.getByText('Activity not reported')).toBeInTheDocument()
  const slider = panel.getByRole('slider')
  await fireEvent.input(slider,{target:{value:'1440'}})
  expect(slider).toHaveAttribute('aria-valuetext','End of day')
  expect(panel.queryByText(/999999/)).toBeNull()
})

const selectedTime = today+'T19:00:00.000123Z'
function deskReply() {
  return {at:selectedTime,sample:{
    captured_at:today+'T18:59:58.000123Z',
    room:{mode:'gameday',source:'schedule'},desk:{qualified:true,mode:'watching'},
    desktop:{foreground:'game',game:'league_of_legends',fresh:true,age_s:3,pending:'gaming',committed:'watching'},
    hue:{fresh:true,age_s:0.1,observed_at:today+'T18:59:57.900123Z',
      shade:{on:true,brightness:43.25,ct:250,points:[]},
      glass:{on:false,brightness:0,ct:null,points:[]},
      gradient:{on:true,brightness:12,ct:null,points:['#338844','#992277']}},
    screen:{fresh:true,age_s:0,reason:'activity_mismatch',outcome:'skipped',
      activity:'gaming',target:'watching',swatches:['#F05632','#1200CC']},
  }}
}

async function deskPanel(reply) {
  setup()
  const history = historyFixture()
  history.scenes.items[0].timestamp=selectedTime
  const get=vi.fn().mockResolvedValueOnce({...historyReply(),json:async()=>history}).mockResolvedValue(reply)
  vi.stubGlobal('fetch',get)
  render(Journal)
  const panel=await openHistory()
  const button=await panel.findByRole('button',{name:/Desk lighting/})
  expect(get).toHaveBeenCalledTimes(1)
  await fireEvent.click(button)
  return {get,panel,button}
}

it('loads only the selected microsecond on demand and separates reported levels, requests, and Hue colors',async()=>{
  const {get,panel,button}=await deskPanel({ok:true,json:async()=>deskReply()})
  await panel.findByText('Off · 0%')
  expect(get).toHaveBeenLastCalledWith('/api/journal/history/'+today+'/desk?at='+selectedTime,expect.objectContaining({
    method:'GET',cache:'no-store',credentials:'same-origin',mode:'same-origin',redirect:'error',
  }))
  for (const evidence of ['1:59:58.000123 PM EST · 2s before selection','Game Day · Schedule','Watching · Qualified',
    'Desktop · League of Legends · Committed Watching · Pending Gaming','On · 43.25%', 'On · 12%', '4000 K',
    '#F05632 #1200CC','#992277 #338844','Skipped · Activity mismatch','Screen · Fresh at capture · 0s old']) {
    expect(panel.getByRole('region',{name:/Desk lighting/})).toHaveTextContent(evidence)
  }
  expect(panel.getByText(/Hue · Fresh at capture · 0.1s old · 1:59:57.900123 PM EST/)).toBeInTheDocument()
  await fireEvent.click(button)
  expect(panel.queryByText(/League of Legends/)).toBeNull()
  await fireEvent.click(button)
  await panel.findByText('Off · 0%')
  await fireEvent.click(panel.getByRole('button',{name:'Previous recorded instant'}))
  expect(panel.queryByText('Off · 0%')).toBeNull()
  expect(get).toHaveBeenCalledTimes(3)
  expect(apiPost).not.toHaveBeenCalled()
})

it('shows the observed native effect and physical Desk reason independently of a skipped frame',async()=>{
  const report=deskReply()
  Object.assign(report.sample.desk,{qualified:false,mode:null,reason:'desktop_person_only'})
  Object.assign(report.sample.hue.gradient,{effect:'fire',ct:400})
  const {get,panel,button}=await deskPanel({ok:true,json:async()=>report})
  await panel.findByText('On · 12%')
  const desk=panel.getByRole('region',{name:/Desk lighting/})
  expect(desk).toHaveTextContent('Native Fire')
  expect(desk).toHaveTextContent('Not qualified · Person detected, Desk unconfirmed')
  expect(desk).toHaveTextContent('Skipped · Activity mismatch')
  expect(desk).toHaveTextContent('#F05632 #1200CC')
  expect(desk).not.toHaveTextContent(/2500 K|#992277|#338844|No fresh colors recorded/)
  const next=deskReply()
  Object.assign(next.sample.desk,{qualified:false,mode:null,reason:'desktop_not_fresh'})
  next.sample.hue.gradient.effect='no_effect'
  get.mockResolvedValueOnce({ok:true,json:async()=>next})
  await fireEvent.click(button)
  await fireEvent.click(button)
  await panel.findByText('Not qualified · Desktop reading not fresh')
  expect(desk).toHaveTextContent('#992277 #338844')
  expect(desk).not.toHaveTextContent(/Native Fire|Person detected/)
  expect(apiPost).not.toHaveBeenCalled()
})

it('keeps old or conflicting Desk reasons neutral and never guesses an effect',()=>{
  const cursor=journalInstant(selectedTime)
  const report=deskReply()
  if (!cursor) throw new Error('Invalid selection')
  const read=()=>{
    const reading=deskReading(report,cursor)
    if (!reading) throw new Error('Expected a Desk sample')
    return reading
  }
  for(const reason of [undefined,'qualified','presence_unavailable','toString','unknown text',['desktop_no_face']]){
    Object.assign(report.sample.desk,{qualified:false,mode:null,reason})
    expect(read().desk).toBe('Not qualified')
  }
  Object.assign(report.sample.desk,{qualified:null,mode:null,reason:'presence_unavailable'})
  expect(read().desk).toBe('Presence unavailable')
  Object.assign(report.sample.desk,{qualified:true,mode:'gaming',reason:'zone_conflict'})
  expect(read().desk).toBe('Gaming · Qualified')
  const hue=report.sample.hue
  hue.shade.effect='fire'
  hue.gradient.points=[]
  for(const effect of [undefined,'no_effect','Fire','candle',['fire']]){
    hue.gradient.effect=effect
    expect(read().palettes[1].empty).toBe('No fresh colors recorded')
  }
  hue.gradient.effect='fire'
  hue.gradient.on=false
  expect(read().palettes[1].empty).toBe('Off')
  hue.gradient.on=true
  hue.fresh=false
  expect(read().palettes[1].empty).toBe('No fresh colors recorded')
  expect(read().lamps[2].level).toBe('Unknown')
})

it('keeps a sampling gap distinct from unavailable service, stale sources and owner denial',async()=>{
  const {get,panel,button}=await deskPanel({ok:true,json:async()=>({at:selectedTime,sample:null})})
  await panel.findByText(/Gap · No Desk sample/)
  const stale=deskReply()
  stale.sample.hue.fresh=false
  stale.sample.screen.fresh=false
  stale.sample.desktop.fresh=false
  get.mockResolvedValueOnce({ok:true,json:async()=>stale})
    .mockResolvedValueOnce({ok:false,status:503}).mockResolvedValueOnce({ok:false,status:403})
  async function reopen() {await fireEvent.click(button);await fireEvent.click(button)}
  await reopen()
  await panel.findByText(/Screen · Stale/)
  expect(panel.queryByText(/League of Legends|#992277|#F05632|Off · 0%|Activity mismatch/)).toBeNull()
  expect(panel.getByText('Watching · Qualified')).toBeInTheDocument()
  await reopen()
  await panel.findByText(/Desk history unavailable/)
  expect(panel.getByText('Private sunset')).toBeInTheDocument()
  await reopen()
  await panel.findByText(/Private history hidden/)
  expect(panel.queryByText('Private sunset')).toBeNull()
  expect(panel.queryByRole('button',{name:/Desk lighting/})).toBeNull()
})

it('keeps Desk lighting expanded while scrubbing, fetching only the settled cursor and collapsing on day change',async()=>{
  const {get,panel,button}=await deskPanel({ok:true,json:async()=>deskReply()})
  await panel.findByText('On · 12%')
  useCalendarClock(now)
  get.mockResolvedValueOnce({ok:true,json:async()=>({at:today+'T17:02:00.000000Z',sample:null})})
  const slider=panel.getByRole('slider')
  for (const value of ['720','721','722']) {
    await fireEvent.input(slider,{target:{value}})
    expect(button).toHaveAttribute('aria-expanded','true')
    expect(panel.queryByText('On · 12%')).toBeNull()
    await vi.advanceTimersByTimeAsync(90)
    expect(get).toHaveBeenCalledTimes(2)
  }
  await vi.advanceTimersByTimeAsync(110)
  await tick()
  expect(get).toHaveBeenCalledTimes(3)
  expect(panel.getByText(/Gap · No Desk sample/)).toBeInTheDocument()
  await fireEvent.change(screen.getByLabelText('Choose a date'),{target:{value:yesterday}})
  expect(screen.queryByRole('region',{name:/Desk lighting/})).toBeNull()
  expect(screen.getByRole('button',{name:'Time Machine'})).toHaveAttribute('aria-expanded','false')
})

it.each(['seek','lock','close','refresh'])('discards delayed Desk details after %s',async action=>{
  let release=()=>{}
  const pending=new Promise(resolve=>{release=()=>resolve(deskReply())})
  const json=vi.fn(()=>pending)
  const {get,panel,button}=await deskPanel({ok:true,json})
  await waitFor(()=>expect(json).toHaveBeenCalled())
  if(action==='lock')window.dispatchEvent(new Event(ownerLockEvent))
  if(action==='close')await fireEvent.click(button)
  if(action==='seek')await fireEvent.input(panel.getByRole('slider'),{target:{value:'720'}})
  if(action==='refresh')await fireEvent.click(screen.getByRole('button',{name:'Refresh'}))
  await tick()
  expect(get.mock.calls[1][1].signal.aborted).toBe(true)
  release()
  await pending
  await tick()
  expect(screen.queryByText(/League of Legends|#992277|#F05632|Off · 0%/)).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
})

it.each(['different day', 'rejected', 'timeout'])('keeps an unconfirmed generation separate from an existing summary (%s)', async variant => {
  setup()
  const delay = requestFailure('POST', '/api/journal/generate/'+yesterday, 'timeout')
  const dismiss = vi.fn()
  delay.dismissToast = dismiss
  if (variant === 'timeout') vi.mocked(apiPost).mockRejectedValueOnce(delay)
  else vi.mocked(apiPost).mockResolvedValueOnce(variant === 'different day'
    ? {status:'ok',date:today,path:'private'} : {status:'error',date:yesterday,detail:'private'})
  render(Journal)
  await screen.findByText(/No saved summary for this date yet/)
  await fireEvent.click(screen.getByRole('button',{name:'Generate yesterday'}))
  expect(await screen.findByText(/Summary generation unconfirmed/)).toHaveTextContent(
    variant === 'timeout' ? /timed out/ : /requested date/)
  if (variant === 'timeout') expect(dismiss).toHaveBeenCalledTimes(1)
  expect(screen.getByLabelText('Choose a date')).toHaveValue(today)
  expect(screen.queryByRole('heading',{name:'Saved summary'})).toBeNull()
  expect(apiPost).toHaveBeenCalledTimes(1)
  expect(document.body.textContent).not.toContain('private')
})

it('shows archive and event errors beside the affected source without exposing private details',async()=>{
  setup()
  const original = vi.mocked(apiGet).getMockImplementation()
  const dismiss = vi.fn()
  vi.mocked(apiGet).mockImplementation(async path=>{
    if(path==='/api/journal/entries' || path.startsWith('/api/events/lights')) {
      const err = requestFailure('GET',path,path==='/api/journal/entries'?503:403,'private')
      err.dismissToast=dismiss
      throw err
    }
    return original?.(path)
  })
  render(Journal)
  expect(await screen.findByText(/summary archive is unavailable.*503/)).toBeVisible()
  expect(screen.getByText(/Lighting.*Access denied.*403/)).toBeVisible()
  expect(dismiss).toHaveBeenCalledTimes(2)
  expect(document.body.textContent).not.toMatch(/private|\/api\//)
  expect(apiPost).not.toHaveBeenCalled()
})
