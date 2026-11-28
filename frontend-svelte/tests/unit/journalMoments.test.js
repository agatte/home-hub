import { describe, expect, it } from 'vitest'
import { journalLocalDate, journalYesterday, parseJournalFeed, journalDayMoments } from '$lib/quietAtlas/journalMoments.js'

const date='2026-11-28'
const at='2026-11-28T15:00:00'
const event=(id,mode,source='automation',timestamp=at)=>({id,mode,source,timestamp})
const page=(events,total=events.length)=>({events,total})

describe('Journal moments',()=>{
  it('uses Indianapolis calendar dates for timezone-less UTC records and yesterday across DST',()=>{
    expect(journalLocalDate(Date.parse('2026-11-29T02:00:00Z'))).toBe(date)
    expect(journalYesterday(new Date('2026-11-29T02:00:00Z'))).toBe('2026-11-27')
    expect(journalYesterday(new Date('2026-03-09T04:30:00Z'))).toBe('2026-03-08')
    const result=parseJournalFeed('activity',page([event(1,'working','manual','2026-11-29T02:00:00')]))
    if(!result)throw Error('Valid activity fixture rejected')
    expect(result.items[0].date).toBe(date)
    expect(result.items[0].at).toBe(Date.parse('2026-11-29T02:00:00Z'))
  })
  it('uses known modes and source labels without inventing room, duration or presence',()=>{
    const result=parseJournalFeed('activity',page([{...event(1,'gaming','manual'),previous_mode:'working',duration_seconds:3600},event(2,'idle'),event(3,'away'),event(4,'sleeping'),event(5,'cooking','mystery')]))
    if(!result)throw Error('Valid activity fixture rejected')
    expect(result.items).toHaveLength(2)
    expect(result.items[0]).toMatchObject({title:'Gaming mode recorded',detail:'From Working',source:'Manual mode change',manual:true,automatic:false})
    expect(result.items[1].source).toBe('Source not reported or unrecognized')
    expect(result.items[0]).not.toHaveProperty('duration')
    expect(result.received).toBe(5)
  })
  it('keeps request provenance distinct from physical verification',()=>{
    const lights=parseJournalFeed('lights',page([{id:1,timestamp:at,light_id:'2',light_name:'Desk',trigger:'ws'}]))
    const music=parseJournalFeed('sonos',page([{id:1,timestamp:at,event_type:'suggestion',favorite_title:'Mix',triggered_by:'auto'}]))
    if(!lights||!music)throw Error('Valid history fixtures rejected')
    expect(lights.items[0]).toMatchObject({title:'Desk',detail:'Adjustment recorded',source:'Dashboard request',manual:false})
    expect(music.items[0]).toMatchObject({title:'Music suggestion recorded',detail:'Mix',source:'Automation'})
  })
  it('rejects malformed, duplicate or over-limit feeds instead of reporting empty data',()=>{
    for(const body of [null,{},page([event(1,'working')],0),page([event(1,'working'),event(1,'gaming')]),page([event(1,'working','manual','bad')]),page(Array.from({length:51},(_,i)=>event(i,'working')))])expect(parseJournalFeed('activity',body)).toBeNull()
  })
  it('sorts and filters by selected local date and exposes missing and truncated feeds',()=>{
    const activity=parseJournalFeed('activity',page([event(1,'working'),event(2,'relax','manual','2026-11-28T20:00:00Z'),event(3,'gaming','automation','2026-11-29T06:00:00Z')],100))
    const lights=parseJournalFeed('lights',page([{id:1,timestamp:'2026-11-28T17:00:00Z',light_id:'1',trigger:'automation'}]))
    const feeds=[{kind:'activity',report:activity},{kind:'lights',report:lights},{kind:'sonos',report:null}]
    const result=journalDayMoments(feeds,date)
    expect(result.items.map(i=>i.key)).toEqual(['activity:2','lights:1','activity:1'])
    expect(result.counts).toEqual({activity:2,lights:1,sonos:0})
    expect(result.unavailable).toBe(1)
    expect(result.limited).toBe(true)
    expect(journalDayMoments(feeds,date,'lights').items.map(i=>i.key)).toEqual(['lights:1'])
  })
})
