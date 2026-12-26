// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { bedroomReport, palettePaint, readHueFixtures, validHueAction } from '../../src/lib/quietAtlas/gradientLights.js'
import { buildLightingOverview } from '../../src/lib/quietAtlas/lightingModel.js'
import { homeRoomLightSummary, roomColorBackground } from '../../src/lib/quietAtlas/homeRoomLightSummary.js'

/** @type {import('../../src/lib/quietAtlas/gradientLights.js').HueFixture} */
const lamp = {
  token:'test-receipt', id:'42', name:'Projector light', role:'bedroom_gradient',
  on:true, brightness:61, color:null, points:['#FBA674','#AB5FA3'],
  mode:'interpolated_palette', modes:['interpolated_palette','segmented_palette'],
  max_points:3, reachable:true, eligible:true, manual:true,
}
const envelope = { status:'ready', secure:true, fixtures:[lamp], missing:false }

describe('Owner Hue inventory', () => {
  it('accepts a signed-in bridge report and preserves a missing lamp distinct from a replacement', () => {
    expect(readHueFixtures(envelope)?.lamp).toBe(lamp)
    const missing = { ...lamp, eligible:false, on:null, reachable:false, points:[], brightness:null }
    const other = { ...lamp, role:null, token:'different' }
    const parsed = readHueFixtures({...envelope, missing:true, fixtures:[other, missing]})
    expect(parsed?.lamp).toBe(missing)
    expect(parsed?.fixtures).toHaveLength(2)
  })

  it.each([
    {secure:false}, {status:'stale'}, {fixtures:{}}, {missing:true}, {missing:true,fixtures:[]},
    {fixtures:[lamp, {...lamp, id:'77', token:'second-binding'}]},
    {fixtures:[lamp,{...lamp, role:null, id:'31'}]}, {fixtures:[lamp,{...lamp,role:null,token:'second'}]},
  ])('does not infer a target from an ambiguous or incomplete envelope %j', override => {
    expect(readHueFixtures({...envelope, ...override})).toBeNull()
  })

  it.each([
    {token:''},{id:'0'},{id:'6'},{id:'34junk'},{eligible:1},{reachable:'yes'},
    {on:1},{manual:0},{brightness:0},{brightness:100.1},{max_points:-1},{mode:42},
    {name:''},{points:['url(x)']},{modes:[1]},{role:'another'},{color:'transparent'},
  ])('fails closed on invalid device evidence %j', change => {
    expect(readHueFixtures({...envelope,fixtures:[{...lamp,...change}]})).toBeNull()
  })
})

describe('One deliberate action for one device', () => {
  it.each([
    {resume:true},{enabled:false},{on:false},{brightness:1},{brightness:100},{color:'#FF8040'},
    {points:lamp.points,mode:'segmented_palette'},{points:lamp.points},
  ])('supports %j', action => expect(validHueAction(lamp,action)).toBe(true))

  it.each([
    {resume:false},{resume:true,on:true},{enabled:true},{on:true},{on:false,brightness:23},
    {on:true,color:'#ABCDEF'},{brightness:0},{brightness:256},{brightness:true},
    {brightness:5.5},{color:'#000000'},{color:'#112233',points:lamp.points},
    {points:['#121314']},{points:['#123456','#000000']},{points:[...lamp.points,...lamp.points]},
    {points:lamp.points,mode:'random_pixelated'},{mode:'segmented_palette'},{token:lamp.token,on:false},
  ])('rejects mixed, stale, or unsupported actions %j', action => {
    expect(validHueAction(lamp,action)).toBe(false)
  })

  it('allows choosing a capable lamp only, and permits unlinking a missing one without lighting it', () => {
    const candidate = {...lamp,role:null}
    expect(validHueAction(candidate,{enabled:true})).toBe(true)
    expect(validHueAction(candidate,{brightness:9})).toBe(false)
    for (const invalid of [{reachable:false},{eligible:false},{max_points:1}]) {
      expect(validHueAction({...candidate,...invalid},{enabled:true})).toBe(false)
      expect(validHueAction({...lamp,...invalid},{on:false})).toBe(false)
    }
    expect(validHueAction({...lamp,eligible:false,reachable:false},{enabled:false})).toBe(true)
  })
})

describe('Bedroom overview', () => {
  const map = {2:{on:false,reachable:true}, 5:{on:false,reachable:true}}
  it('counts just the bound extra in Bedroom and never adds a group writer', () => {
    const gradient = bedroomReport(lamp)
    const rooms = buildLightingOverview({...map,42:gradient,69:{on:true,reachable:true}},true,gradient)
    const bedroom = rooms.find(room=>room.id==='bedroom')
    if (!bedroom) throw new Error('No bedroom report')
    expect(bedroom.fixtureIds).toEqual(['2','5','42'])
    expect(bedroom.onCount).toBe(1)
    expect(bedroom.supportsGroupWrite).toBe(false)
    expect(rooms.find(room=>room.id==='other')?.fixtureIds).toEqual(['69'])
    const reported = {...map,42:gradient}
    expect(homeRoomLightSummary(bedroom.fixtureIds,reported,true).label).toBe('1 of 3 on')
    for (const color of lamp.points) expect(roomColorBackground(bedroom.fixtureIds,reported,true)).toContain(color)
    expect(buildLightingOverview(map,true).find(room=>room.id==='bedroom')?.total).toBe(2)
  })

  it.each([{on:false},{reachable:false},{brightness:null},{points:[]},{points:['a','b']}])(
    'keeps inactive or incomplete reports neutral %j', change => {
      const gradient = bedroomReport({...lamp,...change})
      expect(roomColorBackground(['2','5','42'],{...map,42:gradient},true)).toBe('')
    })

  it('accepts only valid colors and previews the reported mode separately from brightness', () => {
    expect(palettePaint(['#111111','url(unsafe)'])).toBe('')
    expect(palettePaint(lamp.points,'segmented_palette')).toContain('#FBA674 0% 50%')
    expect(palettePaint(lamp.points,'interpolated_palette_mirrored')).toContain('#FBA674, #AB5FA3, #FBA674')
  })
})
