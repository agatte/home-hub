import { afterEach, describe, expect, it, vi } from 'vitest'
import { crossings, crossing, patterns, sights, wake } from '../../static/night-mail/ferry/crossing.js'
import {
  almanacRoutes, cardPattern, fromCard, localDate, readProgress, remember
} from '../../static/night-mail/ferry/passages.js'
import { keepFinds, key, loadFinds } from '../../static/night-mail/ferry/shelf.js'
import { direction } from '../../static/night-mail/ferry/helm.js'
import { readCourse, sendCourse } from '../../static/night-mail/ferry/dispatch.js'
import { atlas } from '../../static/night-mail/post/directory.js'
import { encode, paintThread, paintWindows, readWindows } from '../../static/night-mail/post/code.js'
import { receive36 } from '../../static/night-mail/post/radio.js'

const { readFileSync } =
  /** @type {{readFileSync(path:string):Uint8Array}} */ (await vi.importActual('node:fs'))
const { gunzipSync } =
  /** @type {{gunzipSync(bytes:Uint8Array):Uint8Array}} */ (await vi.importActual('node:zlib'))
const bytes = gunzipSync(readFileSync('static/night-mail/post/chart.gz'))
const index = atlas(JSON.parse(new TextDecoder().decode(bytes)))
const routes = almanacRoutes(index)
const denver = 'LP1-GCGCG-52KSP-4QEEG-E5RX2-JSP'

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('Two Knocks', () => {
  it('delivers three letters between the two Homes and keeps both ends of the wall', () => {
    const stops = [0,1,2].map(routes.story)
    expect(stops.map(s => s.place.label)).toEqual(['Home, KS','Home, WA','Home, KS'])
    expect(stops.map(s => s.pattern)).toEqual(['12321','32012','32123'])
    const first = crossings(stops[0].pattern)
    expect(sights.map(s => first.filter(path => s === path.sight).length)).toEqual([2,6,8,2])
    expect(wake([[1,2],[1,1],[2,1],[1,0],[0,1]])).toBe('whale')
    expect(wake([[0,1],[1,1],[1,1],[2,1],[2,2]])).toBe('bow')
    expect(wake([[2,2],[1,2],[1,1],[1,2],[2,2]])).toBe('lily')
    expect(wake([[1,2],[0,1],[0,2],[1,2],[1,2]])).toBe('shoal')
  })

  it('rejects a tempting alignment at the bank without spending a light', () => {
    const game=crossing('32012')
    expect(game.move(1,2)).toBe(true)
    expect(game.send()).toBe(true)
    expect(direction(game.state())).toContain('both boats')
    game.move(0,0)
    expect(game.state()).toMatchObject({aligned:true,blocked:true,step:1})
    expect(game.send()).toBe(false)
    expect(game.hint('whale')).toBeNull()
    expect(game.hint()).toEqual({at:1,boats:[1,1]})
    game.help()
    expect(game.send()).toBe(true)
    expect(game.move(1,-1)).toBe(false)
    game.help()
    game.send()
    expect(game.move(1,2)).toBe(false)
    expect(game.back()).toBe(true)
    expect(game.state()).toMatchObject({step:2,boats:[0,0]})
    expect(game.back()).toBe(true)
    expect(game.back()).toBe(true)
    expect(game.back()).toBe(false)
    expect(() => crossing('04040')).toThrow()
  })

  it('can rewind a committed choice and guide every postcard to any of the four wakes', () => {
    const guide=crossing('12321')
    for(let i=0;i<4;i++){guide.help('shoal');guide.send()}
    const before=guide.state()
    const alternate=guide.hint('whale')
    if (!alternate) throw new Error('Expected a route to the whale')
    expect(guide.state()).toEqual(before)
    expect(alternate.at).toBeLessThan(before.step)
    expect(guide.help('whale')).toBe(alternate.at)
    expect(guide.state().boats).toEqual(alternate.boats)

    const catalogue=patterns()
    expect(catalogue).toHaveLength(60)
    expect([...catalogue].sort()).toEqual(catalogue)
    let completed=0
    for (const pattern of catalogue) {
      const records=crossings(pattern)
      for (const target of sights) {
        const game=crossing(pattern)
        for(let i=0;i<5;i++){
          game.help(target)
          if (!game.send()) throw Error(pattern+' at '+i)
        }
        expect(game.state().sight).toBe(target)
      }
      for(const {course,sight} of records){
        const game=crossing(pattern)
        for(const [a,b] of course){
          if(!game.move(0,a)||!game.move(1,b)||!game.send())throw Error(pattern+' '+course)
        }
        if(game.state().sight!==sight || game.send())throw Error(pattern)
        completed++
      }
    }
    expect(completed).toBe(1092)
  })

  it('deals a new pair for each local day, even across clock changes', () => {
    expect(routes.size).toBe(2023)
    const date=localDate(new Date(2026,11,28,0,1))
    expect(date).toBe('2026-12-28')
    expect(routes.daily(date,1).route).toBe(routes.daily('2026-12-29').route)
    const pairs=new Set()
    for(let i=0;i<routes.size;i++){
      const [a,b]=routes.daily(date,i).pair
      if(a.name!==b.name || a.state.ab===b.state.ab || a.region || b.region)throw Error(a.label)
      pairs.add(a.name)
    }
    expect(pairs.size).toBe(routes.size)
    expect(routes.daily(date,routes.size).route).toBe(routes.daily(date).route)
  })

  it('keeps only chapter progress and finds, including across tabs with a blocked write', () => {
    const storage={getItem:vi.fn(()=>JSON.stringify({chapters:2,sights:10})),setItem:vi.fn()}
    vi.stubGlobal('localStorage',storage)
    const data={chapters:1,sights:1,private:'do not persist'}
    expect(keepFinds(data)).toEqual({chapters:2,sights:11})
    expect(storage.setItem).toHaveBeenCalledExactlyOnceWith(key,'{"chapters":2,"sights":11}')
    expect(remember(data,null)).toEqual({chapters:1,sights:1})
    expect(readProgress({chapters:5,sights:4})).toEqual({chapters:0,sights:0})
    expect(readProgress({chapters:1,sights:16})).toEqual({chapters:0,sights:0})
    storage.setItem.mockImplementation(()=>{throw Error('No space')})
    expect(keepFinds(data)).toBeNull()
    storage.getItem.mockImplementation(()=>{throw Error('Blocked')})
    expect(loadFinds()).toBeNull()
  })
})

function signal() {
  const data=new Uint8ClampedArray(320*240*4)
  const brush={
    fillStyle:'',
    drawImage(){},
    getImageData:()=>({data}),
    scale(){},
    fillRect(x,y,w,h) {
      const level=['#afffed','#ffe7a6'].includes(this.fillStyle)?236:41
      for(let j=y;j<y+h;j++)for(let i=x;i<x+w;i++)data.fill(level,4*(i+320*j),4*(i+320*j+1))
    }
  }
  return {brush,data}
}

describe('A course by radio', () => {
  it('keeps original cards readable and binds the sixth row to the exact postcard', () => {
    const card=index.receive(denver)
    const route=fromCard(index,card)
    expect(encode(route.record)).toBe(denver)
    expect(cardPattern(card)).toBe('31121')
    const {brush,data}=signal()
    paintWindows(brush,denver)
    expect(readCourse(data,card)).toBeNull()
    const trip=crossings(route.pattern)[0]
    const id=trip.course.reduce((v,[a])=>3*v+a,0)
    paintThread(brush,denver,id)
    expect(readCourse(data,card)).toEqual(trip.course)
    const changed={...card,date:'2026-12-12'}
    paintWindows(brush,encode(changed))
    expect(readCourse(data,card)).toBeNull()
    expect(readCourse(data,changed)).toBeNull()
    paintWindows(brush,denver)
    brush.fillStyle='#09283c'
    brush.fillRect(17,186,7,6)
    expect(readCourse(data,card)).toBeNull()
    expect(readWindows(data)).toEqual(card)
    paintThread(brush,denver,0)
    expect(readCourse(data,card)).toBeNull()
    expect(()=>paintThread(brush,denver,243)).toThrow()
  })

  it('broadcasts five legal moves and the original LP1 mark through the audio samples alone', () => {
    const card=index.receive(denver)
    const course=[[1,2],[0,1],[1,0],[1,1],[0,1]]
    const {brush}=signal()
    vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(
      /** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */ (brush))
    )
    expect(()=>sendCourse(null,card,course.slice(1))).toThrow()
    const sound=sendCourse(null,card,course)
    expect(sound.byteLength).toBe(44+36910*48*2)
    const pixels=receive36(sound.buffer)
    expect(readWindows(pixels)).toEqual(card)
    expect(readCourse(pixels,card)).toEqual(course)
  },15000)
})
