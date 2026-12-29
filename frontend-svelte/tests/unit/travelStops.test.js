import { afterEach, describe, expect, it, vi } from 'vitest'
import { atlas, saveBook } from '../../static/night-mail/post/directory.js'
import { itinerary, stationList } from '../../static/night-mail/globe/stops.js'
import { localStop, visitFile, visitLimit } from '../../static/night-mail/globe/visits.js'
import { localPosition } from '../../devtools/night-mail/here.js'
import { stopList } from '../../static/night-mail/globe/list.js'
import page from '../../static/night-mail/post/index.html?raw'
import { control, el } from '../../static/night-mail/post/controls.js'

const { readFileSync } =
  /** @type {{readFileSync(path:string):Uint8Array}} */ (await vi.importActual('node:fs'))
const { gunzipSync } =
  /** @type {{gunzipSync(bytes:Uint8Array):Uint8Array}} */ (await vi.importActual('node:zlib'))
const index=atlas(JSON.parse(new TextDecoder().decode(gunzipSync(readFileSync('static/night-mail/post/chart.gz')))))
const resolve=stationList(index)

// Same even-odd rule as the printed map, using its real outlines in jsdom.
const shapes=index.states.map(s=>({
  s, rings:s.path.split('M').slice(1).map(r=>r.slice(0,-1).split(' ').map(pair=>pair.split(',').map(Number)))
}))
function stateAt(x,y) {
  for(const {s,rings} of shapes) {
    let inside=false
    for(const ring of rings){
      for(let i=0,j=ring.length-1;i<ring.length;j=i++){
        const [a,b]=ring[i],[c,d]=ring[j]
        if((b>y)!==(d>y)&&x<(c-a)*(y-b)/(d-b)+a)inside=!inside
      }
    }
    if(inside)return s
  }
  return null
}
const suggest=(lat,lon,accuracy=0)=>localStop(index,stateAt,resolve,lat,lon,accuracy)
const header='visit_id,place_id,place_name,place_category,place_category_custom,place_unit,place_status,arrival_ts,arrival_utc,departure_ts,departure_utc,tz,duration_min,lat,lon,purpose,auto_confidence,source,user_status,point_count,notes'
const row='v1,p1,"Sample, Cafe",cafe,,,auto,1789443000.0,2026-09-15T03:30:00Z,1789445400.0,2026-09-15T04:10:00Z,America/Chicago,40.0,41.88,-87.63,meal,0.9,inferred,auto,18,"A ""quoted""\nnote"'
const csv=header+'\n'+row+'\n'
function sample(value=csv) {
  const bytes=new TextEncoder().encode(value)
  return {size:bytes.length,arrayBuffer:vi.fn(async()=>bytes.buffer)}
}
const parse=text=>visitFile(sample(text),suggest)

describe('Town suggestions from the offline chart',()=>{
  it('checks state boundaries before distance and handles the atlas insets',()=>{
    expect(suggest(40.7128,-74.006)?.label).toBe('New York, NY') // nearer Hoboken
    expect(suggest(41.88,-87.63)?.label).toBe('Chicago, IL')
    expect(suggest(39.768,-86.16)?.label).toBe('Indianapolis, IN')
    expect(suggest(21.307,-157.859)?.label).toBe('Urban Honolulu, HI')
    const place=resolve('Fairbanks, AK')
    expect(suggest(place.lat,place.lon)?.label).toBe('Fairbanks, AK')
  })
  it('suggests only the state if town centers are tied or distant',()=>{
    expect(suggest(39.74,-104.99)?.label).toBe('Colorado')
    expect(suggest(37.7749,-122.4194)?.label).toBe('California')
    expect(suggest(60,-150)?.label).toBe('Alaska')
  })
  it('skips offshore, out-of-range and unusable readings',()=>{
    for(const args of [[0,0],[43.65,-79.38],[51.5,-.13],[42.31,-83.04],[181,0],
      [10,NaN],[-91,-101],[41.88,-87.63,5001],[41.88,-87.63,-1],[41.88,-87.63,Infinity]])
      expect(suggest(args[0],args[1],args[2])).toBeNull()
  })
  it('stops before guessing across a border inside the accuracy radius',()=>{
    expect(suggest(39.103,-94.60,30)?.state.ab).toBe('MO')
    expect(suggest(39.103,-94.60,3000)).toBeNull()
  })
  it('does not parse more than 2,000 visits or silently truncate the selection',async()=>{
    const data='visit_id,lat,lon,tz,arrival_ts\n'
    const location='id,41.88,-87.63,America/Chicago,1789443000\n'
    const lookup=()=>resolve('Chicago, IL')
    expect((await visitFile(sample(data+location.repeat(2000)),lookup)).repeats).toBe(1999)
    await expect(visitFile(sample(data+location.repeat(2001)),lookup)).rejects.toThrow()
  })
  it('keeps only local days and atlas labels through the normal book path',async()=>{
    const report=await parse('\uFEFF'+(csv+row+'\n').replaceAll('\n','\r\n'))
    expect(report).toEqual({lines:['2026-09-14 Chicago, IL'],skipped:0,regions:0,repeats:1})
    const planned=itinerary(index,resolve,[],report.lines.join('\n'))
    expect(planned.added).toEqual(itinerary(index,resolve,[],'2026-09-14 Chicago, IL').added)
    expect(JSON.stringify([report,saveBook(planned.added)])).not.toMatch(/Sample|Cafe|41\.88|87\.63|note|America\/Chicago|03:30|1789443000/)
  })
  it('uses named columns across versions and the recorded timezone across midnight',async()=>{
    const text='extra,lon,tz,arrival_ts,visit_id,lat\n"x,y",-104.99,America/Denver,1789443000,id1,39.74\n' +
      ',-87.63,UTC,1789443000,id2,41.88\n,-87.63,America/Chicago,1789443000,id3,41.88'
    expect(await parse(text)).toEqual({lines:['2026-09-14 Colorado','2026-09-15 Chicago, IL','2026-09-14 Chicago, IL'],skipped:0,regions:1,repeats:0})
  })
  it('counts invalid rows without guessing their town or date',async()=>{
    const bad=['-87.63','America/Chicago','1789443000.0','41.88'].map(k=>row.replace(k,''))
    bad.push(row.replace('America/Chicago','MadeUp/Zone'),row.replace('41.88','41.88N'),
      row.replace('41.88','51.5').replace('-87.63','-.13'),row.replace('1789443000.0','5e10'))
    expect(await parse(csv+bad.join('\n'))).toEqual({lines:['2026-09-14 Chicago, IL'],skipped:bad.length,regions:0,repeats:0})
  })
  it('rejects wrong or broken files as a whole and checks size before reading',async()=>{
    for(const broken of ['','lat,lon\n1,2','SQLite format 3\0',header+'\n',csv+'too,few',csv+row.slice(0,-1),
      csv.replace('place_name','lat'),csv.replace('Sample, Cafe','Sample"oops'),csv.replace('Cafe"','Cafe"oops')])
      await expect(parse(broken)).rejects.toThrow()
    const huge={...sample(),size:visitLimit+1}
    await expect(visitFile(huge,suggest)).rejects.toThrow()
    expect(huge.arrayBuffer).not.toHaveBeenCalled()
  })
})

describe('Bringing a work trip home',()=>{
  const seconds=iso=>Date.parse(iso)/1000
  function stay(city,begin,end='',zone='America/Chicago') {
    const p=resolve(city)
    return ['v1',p.lat,p.lon,seconds(begin),zone,end?seconds(end):''].join(',')
  }
  const diary=(...rows)=>['visit_id,lat,lon,arrival_ts,tz,departure_ts',...rows].join('\n')
  const trip=diary(
    stay('Chicago, IL','2026-12-14T14:00-06:00','2026-12-16T09:00-06:00'),
    stay('Evanston, IL','2026-12-16T10:00-06:00','2026-12-16T13:00-06:00'),
    stay('Evanston, IL','2026-12-16T14:00-06:00','2026-12-16T15:00-06:00'),
    stay('Milwaukee, WI','2026-12-16T17:30-06:00','2026-12-17T14:00-06:00'),
    stay('Chicago, IL','2026-12-17T17:00-06:00'))
  it('counts local city-days across hotel nights, nearby suburbs and a return, once per place per date',async()=>{
    const report=await parse(trip)
    expect(report.lines).toEqual([
      '2026-12-14 Chicago, IL','2026-12-15 Chicago, IL','2026-12-16 Chicago, IL',
      '2026-12-16 Evanston, IL','2026-12-16 Milwaukee, WI',
      '2026-12-17 Milwaukee, WI','2026-12-17 Chicago, IL'
    ])
    expect(report.repeats).toBe(1)
    const text=report.lines.join('\n')
    const cards=itinerary(index,resolve,[],text).records
    expect(itinerary(index,resolve,cards,text).additions).toBe(0)
  })
  it('walks calendar dates across both DST changes, with an exclusive departure',async()=>{
    const result=await parse(diary(
      stay('Chicago, IL','2026-03-07T23:50-06:00','2026-03-09T00:01-05:00'),
      stay('Chicago, IL','2026-10-31T23:50-05:00','2026-11-03T00:00-06:00')))
    expect(result.lines.map(s=>s.slice(0,10))).toEqual([
      '2026-03-07','2026-03-08','2026-03-09','2026-10-31','2026-11-01','2026-11-02'
    ])
  })
  it('never fills in a gap, or extrapolates from an open, reversed or malformed visit',async()=>{
    const t=stay('Evanston, IL','2024-02-28T21:00-06:00')
    for(const bad of ['','unknown','0','1e10','000000000000000000']){
      expect((await parse(diary(t+bad))).lines).toEqual(['2024-02-28 Evanston, IL'])
    }
    const result=await parse(diary(t+seconds('2024-03-01T12:00Z'),stay('Evanston, IL','2024-03-04T09:00Z')))
    expect(result.lines).toEqual(['2024-02-28 Evanston, IL','2024-02-29 Evanston, IL',
      '2024-03-01 Evanston, IL','2024-03-04 Evanston, IL'])
  })
  it('does not silently keep a partial stay on oversized input',async()=>{
    await expect(parse(diary(stay('Chicago, IL','2000-01-01T10:00Z','2099-12-30T19:00Z')))).rejects.toThrow()
  })
  it('previews a fresh iPhone export in one step, only importing on Add',async()=>{
    const {choose,lines,desk}=form()
    await choose(sample(trip))
    expect(control('ng-commit').textContent).toBe('Add 7 cards')
    expect(desk.change).not.toHaveBeenCalled()
    expect(el('ng-source-note').textContent).toContain('1 repeated')
    expect(control('ng-commit').classList.contains('ng-key')).toBe(true)
    expect(control('ng-check').classList.contains('ng-key')).toBe(false)
    expect(lines.value).toContain('Chicago')
    control('ng-commit').click()
    expect(desk.change).toHaveBeenCalledOnce()
    expect(desk.change.mock.calls[0][0]).toHaveLength(7)
  })
  it('can exclude a town from the preview without dropping another visit on the same day',async()=>{
    const {choose,lines,desk}=form()
    await choose(sample(trip))
    const skip=Array.from(el('ng-rows').querySelectorAll('button')).find(b=>b.getAttribute('aria-label')==='Skip all dates for Chicago, IL')
    expect(skip).toBeDefined()
    skip?.click()
    expect(lines.value).not.toContain('Chicago')
    expect(lines.value).toContain('Evanston')
    expect(control('ng-commit').textContent).toBe('Add 3 cards')
    expect(desk.change).not.toHaveBeenCalled()
    control('ng-undo').click()
    expect(control('ng-commit').textContent).toBe('Add 7 cards')
    expect(lines.value).toContain('Chicago')
    expect(desk.change).not.toHaveBeenCalled()
  })
})

let detach
function form(locate) {
  const doc=new DOMParser().parseFromString(page,'text/html')
  document.body.replaceChildren(...doc.body.children)
  const sheet=el('ng-sheet',HTMLDialogElement)
  sheet.showModal=()=>{sheet.open=true}
  sheet.close=()=>{sheet.open=false}
  const hidden=vi.spyOn(document,'hidden','get').mockReturnValue(false)
  const life=new AbortController()
  const desk={cards:[],change:vi.fn()}
  const list=stopList(index,desk,{stateAt,locate,refresh:vi.fn(),added:vi.fn(),
    on:(node,type,fn)=>node.addEventListener(type,fn,{signal:life.signal})})
  detach=()=>{list.wipe();life.abort()}
  list.open()
  const lines=el('ng-lines',HTMLTextAreaElement)
  const edit=s=>{lines.value=s;lines.dispatchEvent(new Event('input'))}
  const pick=vi.spyOn(HTMLInputElement.prototype,'click').mockImplementation(()=>{})
  function choose(file) {
    control('ng-import').click()
    const field=pick.mock.contexts.at(-1)
    if(!(field instanceof HTMLInputElement))throw new Error('No picker')
    Object.defineProperty(field,'files',{value:[file]})
    return field.onchange?.(new Event('change'))
  }
  return {desk,list,hidden,lines,edit,choose}
}
afterEach(()=>{detach?.();detach=null;vi.restoreAllMocks();vi.unstubAllGlobals();vi.useRealTimers()})

describe('Adding stops to the open draft',()=>{
  it('keeps manual work, hides the location action on HomeHub and asks before saving',async()=>{
    const {lines,edit,desk,choose}=form()
    expect(control('ng-here').hidden).toBe(true)
    edit('NM')
    control('ng-check').click()
    await choose(sample())
    expect(lines.value).toBe('NM\n2026-09-14 Chicago, IL')
    expect(control('ng-commit').disabled).toBe(true)
    expect(document.body.textContent).not.toContain('Sample, Cafe')
    expect(desk.change).not.toHaveBeenCalled()
    control('ng-check').click()
    control('ng-commit').click()
    expect(desk.change).toHaveBeenCalledWith(itinerary(index,resolve,[],'NM\n2026-09-14 Chicago, IL').records,expect.anything())
    expect(lines.value).toBe('')
  })
  it('leaves the list intact on errors, a newer edit, or when the sheet closes',async()=>{
    const {list,lines,edit,choose}=form()
    edit('NM')
    await choose(sample('bad'))
    expect(lines.value).toBe('NM')
    expect(el('ng-source-note').textContent).toContain('visits.csv')
    const late=choose(sample())
    edit('UT')
    await late
    expect(lines.value).toBe('UT')
    const older=choose(sample())
    list.wipe()
    list.open()
    await older
    expect(lines.value).toBe('')
    expect(el('ng-source-note').textContent).toBe('')
  })
  it('cannot replace an earlier draft with a larger list or an interrupted file read',async()=>{
    const {lines,edit,choose,hidden}=form()
    const previous=Array(500).fill('NM').join('\n')
    edit(previous)
    await choose(sample())
    expect(lines.value).toBe(previous)
    expect(el('ng-source-note').textContent).toContain('Too many')
    edit('NM')
    const pending=choose(sample())
    for(const h of [true,false]){hidden.mockReturnValue(h);document.dispatchEvent(new Event('visibilitychange'))}
    await pending
    expect(lines.value).toBe('NM')
    expect(el('ng-source-note').textContent).toBe('')
  })
  it('ignores a late fix after a close, hide, new draft, new source or timeout',async()=>{
    vi.useFakeTimers()
    const locate=vi.fn()
    const {list,lines,hidden,edit,choose,desk}=form(locate)
    const button=control('ng-here')
    expect(button.hidden).toBe(false)
    expect(locate).not.toHaveBeenCalled()
    const fix={coords:{latitude:41.88,longitude:-87.63,accuracy:23},timestamp:new Date(2026,7,7,10).valueOf()}
    vi.setSystemTime(fix.timestamp)
    const request=()=>{button.click();return locate.mock.lastCall?.[1]}
    let reply=request()
    list.wipe()
    list.open()
    reply(fix)
    expect(lines.value).toBe('')
    reply=request()
    for(const h of [true,false]){hidden.mockReturnValue(h);document.dispatchEvent(new Event('visibilitychange'))}
    reply(fix)
    expect(lines.value).toBe('')
    reply=request()
    vi.advanceTimersByTime(30000)
    reply(fix)
    expect(lines.value).toBe('')
    reply=request()
    edit('OR')
    reply(fix)
    expect(lines.value).toBe('OR')
    reply=request()
    await choose(sample())
    reply(fix)
    expect(lines.value).toBe('OR\n2026-09-14 Chicago, IL')
    request()(null)
    request()({...fix,timestamp:fix.timestamp-61000})
    request()({...fix,coords:{...fix.coords,accuracy:10000}})
    expect(lines.value).toBe('OR\n2026-09-14 Chicago, IL')
    request()(fix)
    expect(lines.value).toBe('OR\n2026-09-14 Chicago, IL\n2026-08-07 Chicago, IL')
    expect(desk.change).not.toHaveBeenCalled()
  })
  it('offers no location action at a download URL, even over secure HTTP',()=>{
    const getCurrentPosition=vi.fn()
    const device={location:{protocol:'https:'},isSecureContext:true,navigator:{geolocation:{getCurrentPosition}}}
    for(const protocol of ['https:','http:','blob:','data:']){
      device.location.protocol=protocol
      expect(localPosition(device)).toBeUndefined()
    }
    expect(getCurrentPosition).not.toHaveBeenCalled()
  })
  it('requires a trusted local file action for one fresh fix',()=>{
    const getCurrentPosition=vi.fn(), done=vi.fn()
    const device={location:{protocol:'file:'},isSecureContext:false,navigator:{geolocation:{getCurrentPosition}}}
    const ask=localPosition(device)
    if(!ask)throw new Error('Missing portable action')
    ask({isTrusted:true},done)
    device.isSecureContext=true
    ask({isTrusted:false},done)
    device.location.protocol='https:'
    ask({isTrusted:true},done)
    expect(getCurrentPosition).not.toHaveBeenCalled()
    device.location.protocol='file:'
    ask({isTrusted:true},done)
    expect(getCurrentPosition).toHaveBeenCalledOnce()
    expect(getCurrentPosition.mock.calls[0][2]).toMatchObject({maximumAge:0,timeout:12000,enableHighAccuracy:false})
    getCurrentPosition.mock.calls[0][1]({message:'Sensitive error text'})
    expect(done).toHaveBeenLastCalledWith(null)
  })
})
