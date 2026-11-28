import { beforeEach, afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import Journal from '../../src/routes/journal/+page.svelte'
import { journalLocalDate, journalYesterday } from '$lib/quietAtlas/journalMoments.js'
import { apiGet, apiPost } from '$lib/api.js'

vi.mock('$lib/api.js',()=>({apiGet:vi.fn(),apiPost:vi.fn()}))
const today=journalLocalDate(new Date())
const yesterday=journalYesterday()
const archive='2025-01-01'
const row={id:1,timestamp:today+'T18:00:00Z',mode:'working',previous_mode:'general',source:'manual'}
const entry=date=>({date,size_bytes:120,modified_utc:date+'T12:00:00Z'})
function setup({fail=false,empty=false}={}){
  vi.mocked(apiGet).mockImplementation(async path=>{
    if(path==='/api/journal/entries')return {entries:[entry(yesterday),entry(archive)]}
    if(path.startsWith('/api/events/activity'))return {total:empty?0:3,events:empty?[]:[row]}
    if(path.startsWith('/api/events/lights')){if(fail)throw Error('fixture unavailable');return {total:0,events:[]}}
    if(path.startsWith('/api/events/sonos'))return {total:0,events:[]}
    if(path.startsWith('/api/journal/'))return {date:path.split('/').at(-1),markdown:'# Saved summary\n\n## Modes\n- **Worked** — 1h (estimated).\n<script>bad()</script>'}
    throw Error('Unexpected request '+path)
  })
  vi.mocked(apiPost).mockResolvedValue({status:'ok'})
}
beforeEach(()=>{vi.clearAllMocks()})
afterEach(cleanup)
it('starts on the local day, reads bounded feeds, and shows manual source and sample limitations',async()=>{
  setup()
  render(Journal)
  await screen.findByText('Working mode recorded')
  expect(screen.getByText('Manual mode change')).toBeInTheDocument()
  expect(screen.getByText(/Some feeds contain more records/)).toBeInTheDocument()
  expect(screen.getByLabelText('Choose a date')).toHaveValue(today)
  expect(screen.getByText(/No saved summary for this date yet/)).toBeInTheDocument()
  expect(apiPost).not.toHaveBeenCalled()
  expect(apiGet).toHaveBeenCalledWith('/api/events/activity?days=7&limit=50&offset=0')
  await fireEvent.click(screen.getByRole('button',{name:'Music'}))
  expect(screen.queryByText('Working mode recorded')).toBeNull()
  expect(screen.getByText(/No displayable moments/)).toBeInTheDocument()
})
it('keeps archived summaries and escapes generated markdown text',async()=>{
  setup()
  const {container}=render(Journal)
  await screen.findByText('Working mode recorded')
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
  await screen.findByText(/Some history is unavailable: Lighting/)
  expect(screen.getByText(/No displayable moments/)).toBeInTheDocument()
  await fireEvent.click(screen.getByRole('button',{name:'Generate yesterday'}))
  await waitFor(()=>expect(apiPost).toHaveBeenCalledWith('/api/journal/generate/'+yesterday))
  await screen.findByRole('heading',{name:'Saved summary'})
  expect(screen.getByLabelText('Choose a date')).toHaveValue(yesterday)
  await waitFor(()=>expect(screen.getByRole('button',{name:'Regenerate'})).toBeEnabled())
  await fireEvent.click(screen.getByRole('button',{name:'Regenerate'}))
  await waitFor(()=>expect(apiPost).toHaveBeenCalledTimes(2))
})
