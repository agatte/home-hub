import { beforeEach, afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte'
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
