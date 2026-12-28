import { afterEach, describe, expect, it, vi } from 'vitest'
import cover from '../../static/night-mail/index.html?raw'
import page from '../../static/night-mail/post/index.html?raw'
import { refreshSky } from '../../devtools/night-mail/sky-pull.js'
import { almanac } from '../../static/night-mail/post/almanac.js'
import { plane } from '../../static/night-mail/post/carriers.js'
import { decode, encode, paintWindows, readWindows } from '../../static/night-mail/post/code.js'
import {
  addRecords, atlas, byJourney, channels, details, field, openBook, saveBook, totals
} from '../../static/night-mail/post/directory.js'
import { nearest, parseReports } from '../../static/night-mail/post/earth.js'
import { pass } from '../../static/night-mail/post/orbit.js'
import { skyAt } from '../../static/night-mail/post/overleaf.js'
import { encode36, receive36 } from '../../static/night-mail/post/radio.js'
import { panels } from '../../static/night-mail/post/controls.js'
import { postOffice } from '../../static/night-mail/post/postoffice.js'
import { limited } from '../../static/night-mail/post/sheets.js'

// The browser project has no Node type package. Only the fixture reader needs these three methods.
const { readFileSync, readdirSync } =
  /** @type {{readFileSync(path:string):Uint8Array, readdirSync(path:string):string[]}} */ (await vi.importActual('node:fs'))
const { gunzipSync } =
  /** @type {{gunzipSync(data:Uint8Array):Uint8Array}} */ (await vi.importActual('node:zlib'))
const text = bytes => new TextDecoder().decode(bytes)
const dir = 'static/night-mail/post/'
const db = JSON.parse(text(gunzipSync(readFileSync(dir + 'chart.gz'))))
const index = atlas(db)
const place = s => index.search(s)[0]
const when = '2026-12-27'
const denver = index.tune(place('Denver CO').site, 'orbit', when)
const samples = [
  ['Seattle WA', 'water'], ['San Francisco CA', 'air'], ['Denver CO', 'orbit'],
  ['Chicago IL', 'rail'], ['Charleston SC', 'sun'], ['Portland ME', 'station']
]

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('Listening Post', () => {
  it('leaves remote updates out of HomeHub and starts with a blank book', () => {
    const parser = new DOMParser()
    const linked = parser.parseFromString(cover, 'text/html')
    expect(linked.querySelector('#listening-post')?.getAttribute('href')).toBe('./post/index.html')
    const desk = parser.parseFromString(page, 'text/html')
    expect(desk.querySelector('#night-mail')?.getAttribute('href')).toBe('../index.html')
    expect(desk.querySelector('#counter')?.textContent).toBe('0')
    expect(desk.querySelector('#kit')?.hasAttribute('download')).toBe(true)
    const library = desk.querySelector('#library')
    expect(library instanceof HTMLTemplateElement && library.content.querySelector('#sky-refresh')?.hasAttribute('hidden')).toBe(true)
    const code = readdirSync(dir).filter(f => f.endsWith('.js')).map(f => text(readFileSync(dir + f))).join('\n')
    expect(code).not.toMatch(/localStorage|sessionStorage|indexedDB|geolocation|getUserMedia|sendBeacon|refreshSky|\/api\//)
    expect(code.match(/fetch\([^,]+/g)).toEqual(["fetch('./chart.gz'"])
  })

  it('opens without the portable marker and explains a missing chart', async () => {
    const doc = new DOMParser().parseFromString(page, 'text/html')
    expect(doc.getElementById('edition')).toBeNull()
    vi.stubGlobal('document', doc)
    vi.stubGlobal('matchMedia', () => ({matches: true}))
    const fetch = vi.fn().mockRejectedValue(new Error('Offline'))
    vi.stubGlobal('fetch', fetch)
    const { launch } = await import('../../static/night-mail/post/listening.js')
    launch()
    await vi.waitFor(() => expect(doc.getElementById('loading')?.textContent).toContain('couldn’t open'))
    expect(fetch).toHaveBeenCalledExactlyOnceWith('./chart.gz', {
      credentials:'omit', mode:'same-origin', referrerPolicy:'no-referrer'
    })
  })

  it('indexes every place, with a separate state-only stop and a separate DC count', () => {
    expect(db.places).toHaveLength(32041)
    expect(index.places).toHaveLength(32041 + 51)
    expect(index.calls.size).toBe(1028)
    expect(place('Saint Louis, Missouri').label).toBe('St. Louis, MO')
    expect(place('Hawaiʻi').region).toBe(true)
    expect(place('Portland OR').state.ab).toBe('OR')
    expect(place('Washington, DC').region).toBeFalsy()
    expect(place('DC').region).toBe(true)
    expect(place('New York').region).toBe(true)
    for (const name of ['New York, NY', 'New York, New York', 'NYC', 'New York City']) {
      expect(place(name).label).toBe('New York, NY')
    }
    expect(index.search('NYC', 'AL')).toEqual([])
    const cards = index.search('').map(p => index.tune(p.site, 'station'))
    expect(totals(cards, index)).toEqual({states: 50, dc: true, places: 0, count: 51})
    for (const r of cards) {
      const p = index.get(r.site)
      expect(p.region).toBe(true)
      expect(index.get(p.state.capital).state.ab).toBe(p.state.ab)
      expect(details(index, r).note).toContain(p.reference)
    }
    expect(index.tune(place('Tucson AZ').site, 'water')).toBeNull()
    expect(index.tune(place('Seattle WA').site, 'water').id).toBe('WPOW1')
  })

  it('keeps the current book page and waits for confirmation of a local copy', () => {
    const doc = new DOMParser().parseFromString(page, 'text/html')
    const dialog = doc.querySelector('dialog')
    if (!dialog) throw new Error('Missing dialog')
    dialog.showModal = () => { dialog.open = true }
    vi.stubGlobal('document', doc)
    vi.stubGlobal('requestAnimationFrame', vi.fn())
    vi.stubGlobal('URL', {createObjectURL: () => 'blob:test', revokeObjectURL: vi.fn()})
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const cards = index.places.slice(0, 13).map(p => index.tune(p.site, 'rail'))
    const downloaded = vi.fn()
    const office = postOffice(index, panels(() => {}), {cards, downloaded})
    office.book()
    const press = selector => {
      const item = doc.querySelector(selector)
      if (!(item instanceof HTMLButtonElement)) throw new Error('Missing button')
      item.click()
    }
    press('#pages button:last-child')
    press('#pages button:last-child')
    expect(doc.querySelector('#pages span')?.textContent).toBe('3 / 3')
    office.book()
    expect(doc.querySelectorAll('#sheets button')).toHaveLength(1)
    cards.pop()
    office.book()
    expect(doc.querySelector('#pages span')?.textContent).toBe('2 / 2')
    press('#store')
    expect(click).toHaveBeenCalledOnce()
    expect(downloaded).not.toHaveBeenCalled()
    press('#notice button')
    expect(downloaded).toHaveBeenCalledWith(saveBook(cards))
  })

  it('survives every propeller angle through the second stop of the tour', () => {
    vi.stubGlobal('Path2D', class {})
    const noop = () => {}
    const gradient = () => ({addColorStop: noop})
    const radii = []
    const ctx = new Proxy({
      createLinearGradient: gradient, createRadialGradient: gradient,
      ellipse: (x, y, rx, ry) => radii.push(rx, ry)
    }, {get: (obj, name) => obj[name] ?? noop})
    for (let tick = 0; tick < 48; tick++) plane(ctx, tick / 30)
    expect(radii.length).toBeGreaterThan(96)
    expect(Math.min(...radii)).toBeGreaterThanOrEqual(0)
  })

  it('freezes a sample as a reversible reading independent of its trip date', () => {
    expect(encode(denver)).toBe('LP1-GCGCG-52KSP-4QEEG-E5RX2-JSP')
    expect(denver).toMatchObject({
      time: Date.UTC(2026, 11, 27, 7, 47), elevation: 64.3, azimuth: 279, range: 465
    })
    expect(index.tune(denver.site, 'orbit', '2020-02-29')).toEqual({...denver, date: '2020-02-29'})
    expect(pass({...db.orbit, xyz: db.orbit.xyz.slice(1)}, 40, -105)).toBeNull()
    expect(skyAt(index.get(denver.site), when)).toMatchObject({
      day: '9h 22m of daylight', moon: 'Waning gibbous · 81% lit', starLine: 'Mirfak · 80° N'
    })
    expect(almanac('2024-06-21', 71.3, -156.8)?.polar).toBe('day')
    expect(almanac('2024-12-21', 71.3, -156.8)?.polar).toBe('night')
    expect(almanac('2026-02-29', 39, -105)).toBeNull()
  })

  it('merges whole books, keeps same-day order and refuses invalid or oversized imports', () => {
    const all = samples.map(([name, kind]) => index.tune(place(name).site, kind, when))
    expect(new Set(all.map(r => r.kind))).toEqual(new Set(Object.keys(channels)))
    const tapped = index.tune(place('Chicago IL').site, 'rail', '', '...---..')
    expect(tapped).toMatchObject({tapped: true, beats: '...---..'})
    expect(details(index, decode(encode(tapped))).line).toBe('Tapped rhythm')
    const early = {...denver, date: '1970-01-01'}
    const merged = addRecords([tapped, denver], openBook(index, saveBook([...all, early])))
    expect(byJourney(merged)).toEqual([early, denver, ...all.filter(r => r.kind !== 'orbit'), tapped])
    expect(openBook(index, saveBook(merged))).toEqual(merged)
    const corrupt = encode(denver).slice(0, -1) + 'A'
    expect(() => openBook(index, saveBook(all).replace(encode(denver), corrupt))).toThrow()
    expect(() => openBook(index, saveBook(Array(501).fill(denver)))).toThrow()
    expect(() => openBook(index, saveBook([{...denver, site: 999}]))).toThrow()
    expect(() => openBook(index, saveBook([{...all[5], id: 'FAKE'}]))).toThrow()
    expect(() => encode({...denver, date: '2025-02-29'})).toThrow()
    expect(() => decode('LP1-invalid')).toThrow()
    expect(merged[1]).toEqual(denver)
  })
})

describe('Signals', () => {
  it('recovers the code from actual image tones, with no WAV metadata channel', () => {
    const pixels = new Uint8ClampedArray(320 * 240 * 4)
    const brush = {
      fillRect(x, y, w, h) {
        const colour = this.fillStyle === '#ffe7a6' ? 240 : 42
        for (let j = y; j < y + h; j++)
          for (let i = x; i < x + w; i++) pixels.fill(colour, (320*j + i)*4, (320*j + i)*4 + 3)
      }
    }
    paintWindows(brush, encode(denver))
    const wave = encode36(pixels)
    expect(wave.byteLength).toBe(44 + 36910 * 48 * 2)
    expect(readWindows(receive36(wave.buffer))).toEqual(denver)
    // One second of leading silence, as on a recording. No additional file fields.
    const lead = new Uint8Array(wave.length + 96000)
    lead.set(wave.subarray(0, 44))
    lead.set(wave.subarray(44), 44 + 96000)
    const view = new DataView(lead.buffer)
    view.setUint32(4, lead.byteLength - 8, true)
    view.setUint32(40, lead.byteLength - 44, true)
    expect(readWindows(receive36(lead.buffer))).toEqual(denver)
    expect(() => receive36(wave.buffer.slice(0, -40))).toThrow()
    expect(readWindows(new Uint8ClampedArray(pixels.length))).toBeNull()
    brush.fillStyle = '#274358'
    brush.fillRect(17, 199, 7, 6)
    expect(readWindows(pixels)).toBeNull()
  }, 15000)

  it('distinguishes station units, missing values, bad dates and distance cutoffs', () => {
    const rows = parseReports([
      'station_id,latitude,longitude,wind_dir_degrees,wind_speed_kt,temp_c,observation_time',
      'KSEA,47.45,-122.31,360,10,0,2026-12-28T03:01:00Z',
      'KSEA,47.45,-122.31,45,28,18,2026-12-28T03:00:00Z',
      'XXXX,47.45,-122.31,0,0,0,2026-02-30T12:00:00Z',
      'KCUT,47.45,-122.31,0,0,,2026-12-28T03:00:00Z,extra'
    ].join('\n'))
    expect(rows).toHaveLength(1)
    expect(nearest(rows, 47.45, -122.31)).toMatchObject({dir: 360, km: 0, temp: 0, speed: 18520/3600})
    expect(nearest(rows, 45.45, -122.31)).toBeNull()
    const sea = parseReports([
      '#STN LAT LON WDIR WSPD WTMP YYYY MM DD hh mm',
      '#text deg deg degT m/s degC yr mo dy hr mn',
      'ABCD 53 179.98 MM 5 MM 2026 12 28 01 00'
    ].join('\n'))
    expect(nearest(sea, 53, -179.98)).toMatchObject({kind:'water', temp:null, speed:5, dir:null})
  })

  it('requires eight consecutive good GOES samples from the same satellite', () => {
    const last = db.sky.slice(-8)
    expect(field(last)?.trace).toEqual([31, 18, 10, 0, 9, 16, 18, 15])
    for (const patch of [{arcjet_flag:true}, {total:null}, {satellite:17}, {time_tag:last[1].time_tag}]) {
      expect(field([{...last[0], ...patch}, ...last.slice(1)])).toBeNull()
    }
  })

  it('requests two fixed global feeds and retains useful partial results without personal context', async () => {
    const clock = Date.UTC(2026, 11, 28, 4, 24)
    const now = vi.spyOn(Date, 'now').mockReturnValue(clock)
    const fetch = vi.fn(async (url, options) => new Response(JSON.stringify(url.includes('noaa.gov') ? db.sky : [])))
    vi.stubGlobal('fetch', fetch)
    const signal = new AbortController().signal
    expect(await refreshSky(signal)).toEqual({orbit:null, sky:db.sky})
    expect(fetch.mock.calls.map(([url]) => url)).toEqual([
      'https://sscweb.gsfc.nasa.gov/WS/sscr/2/locations/iss/20261227T042400Z,20261228T042400Z/geo/',
      'https://services.swpc.noaa.gov/json/goes/primary/magnetometers-6-hour.json'
    ])
    for (const [, opts] of fetch.mock.calls) {
      expect(opts).toEqual({signal, credentials:'omit', referrerPolicy:'no-referrer', redirect:'error',
        cache:'no-store', headers:{Accept:'application/json'}})
    }
    now.mockReturnValue(clock + 3600000)
    expect(await refreshSky(signal)).toEqual({orbit:null, sky:null})
    fetch.mockRejectedValue(new Error('Disconnected'))
    expect(await refreshSky(signal)).toEqual({orbit:null, sky:null})
    await expect(limited(new Response('abcdefgh').body, 7)).rejects.toThrow()
  })
})
