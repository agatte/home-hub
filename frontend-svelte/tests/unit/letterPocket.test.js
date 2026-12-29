import { afterEach, describe, expect, it, vi } from 'vitest'
import { paintBook } from '../../static/night-mail/home/art.js'
import { fold, impose, order, pagePDF } from '../../static/night-mail/home/fold.js'
import * as crease from '../../static/night-mail/home/crease.js'
import { lesson } from '../../static/night-mail/home/lesson.js'
import { facing } from '../../static/night-mail/home/pocket.js'

function bytes(blob) {
  return new Promise((resolve,reject)=>{
    const reader=new FileReader()
    reader.onload=()=>resolve(new Uint8Array(/** @type {ArrayBuffer} */ (reader.result)))
    reader.onerror=()=>reject(reader.error)
    reader.readAsArrayBuffer(blob)
  })
}

function leaves() {
  return Array.from({length:8},()=>{
    const page=document.createElement('canvas')
    page.width=792
    page.height=1224
    return page
  })
}

afterEach(()=>vi.restoreAllMocks())

describe('The paper edition of A Letter Home',()=>{
  it('keeps every physical leaf together across the central slit',()=>{
    const [a,b,c,d,e,f,g,h]=order
    expect([h,d,c,b,a,e,f,g]).toEqual([1,2,3,4,5,6,7,8])
    expect([g,h]).toEqual([8,1])
    expect([b,a]).toEqual([4,5])
  })

  it('turns the upper row upside down, with the cover at the bottom right',()=>{
    const pages=leaves()
    const where=Array(),inks=Array()
    const surface=document.createElement('canvas')
    const ctx={canvas:surface,scale:vi.fn(),translate:(x,y)=>where.push([x,y]),
      rotate:vi.fn(),save:vi.fn(),restore:vi.fn(),
      drawImage:p=>inks.push(pages.indexOf(p)+1),setLineDash:vi.fn(),
      beginPath:vi.fn(),moveTo:vi.fn(),lineTo:vi.fn(),stroke:vi.fn(),fillRect:vi.fn()}
    vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(
      /** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */(ctx)))
    impose(pages)
    expect(ctx.scale).toHaveBeenCalledWith(2,2)
    expect(ctx.rotate.mock.calls).toEqual(Array(4).fill([Math.PI]))
    expect(inks).toEqual([5,4,3,2,6,7,8,1])
    expect(where).toEqual([306,918].flatMap(y=>[198,594,990,1386].map(x=>[x,y])))
    expect(ctx.moveTo).toHaveBeenCalledWith(396,612)
    expect(ctx.lineTo).toHaveBeenCalledWith(1188,612)
  })

  it('rejects incomplete replies, a different destination stamp and wrong page sizes',()=>{
    expect(()=>paintBook({opened:false},{})).toThrow()
    expect(()=>paintBook({opened:true,plan:{pair:[{},{state:{ab:'AK'}}]}},{ab:'WA'})).toThrow()
    const pages=leaves()
    expect(()=>impose(pages.slice(1))).toThrow()
    pages[2].width=12
    expect(()=>impose(pages)).toThrow()
  })

  it('does not offer a disguised PNG or a blank page when the encoder fails',()=>{
    expect(()=>pagePDF(new Blob([new Uint8Array([2])],{type:'image/png'}))).toThrow()
    expect(()=>pagePDF(new Blob([],{type:'image/jpeg'}))).toThrow()
    expect(()=>pagePDF(null)).toThrow()
    expect(()=>fold([])).toThrow()
  })

  it('stores exactly one landscape Letter page and counts binary bytes in the offsets',async()=>{
    const jpeg=new Uint8Array([255,216,255,224,17,0,128,22,10,13,128,255,217])
    const pdf=pagePDF(new Blob([jpeg],{type:'image/jpeg'}))
    expect(pdf.type).toBe('application/pdf')
    const raw=await bytes(pdf)
    const s=String.fromCharCode(...raw)
    expect(s.startsWith('%PDF-1.4')).toBe(true)
    expect(s).toContain('/Count 1')
    expect(s).toContain('/MediaBox [0 0 792 612]')
    expect(s).toContain('/Width 3168 /Height 2448')
    expect(s).toContain('/Length '+jpeg.length+' >>\nstream\n'+String.fromCharCode(...jpeg)+'\nendstream')
    expect(s).not.toMatch(/Metadata|JavaScript|Launch|OpenAction|EmbeddedFile|\/URI/)
    const xref=Number(s.split('startxref\n')[1].split('\n')[0])
    const lines=s.slice(xref).split('\n')
    expect(lines.slice(0,3)).toEqual(['xref','0 6','0000000000 65535 f '])
    for(let i=1;i<6;i++){
      const pos=Number(lines[i+2].slice(0,10))
      expect(s.slice(pos,pos+7)).toBe(i+' 0 obj')
    }
  })

  for(const single of [true,false]){
    it('reads all pages in both directions with '+(single?'one':'two')+' at a time',()=>{
      for(const direction of [1,-1]){
        let page=direction>0?0:7
        const seen=[]
        while(page>=0&&page<=7&&seen.length<10){
          const v=facing(page,single)
          const visible=v.left===v.right?[v.left]:[v.left,v.right]
          expect(visible).toContain(page)
          expect(v.turn).toBe(Math.floor((page+1)/2))
          expect(Math.abs(v.shift)).toBe(visible.length===1?25:0)
          seen.push(...(direction>0?visible:visible.reverse()))
          page=direction>0?v.right+1:v.left-1
        }
        expect(seen).toEqual(direction>0?[0,1,2,3,4,5,6,7]:[7,6,5,4,3,2,1,0])
      }
    })
  }
})

describe('Folding my own letter',()=>{
  it('keeps every page rigid and every uncut seam joined, including the four wings',()=>{
    const gap=(a,b)=>Math.hypot(...a.map((x,k)=>x-b[k]))
    const lowerRight=f=>f.r.map((x,k)=>x+f.d[k]-f.o[k])
    let error=0
    for(let i=0;i<=1172;i++){
      const {faces,project,join}=crease.paperScene(i/20)
      const p=Object.fromEntries(faces.map(f=>[f.num,f]))
      for(let n=1;n<=8;n++){
        const f=p[n],next=p[n%8+1]
        const far=lowerRight(f)
        const h=17/11
        error=Math.max(error,Math.abs(gap(f.o,f.r)-1),Math.abs(gap(f.o,f.d)-h),
          Math.abs(gap(f.d,f.r)-Math.hypot(1,h)),gap(f.r,next.o))
        if(n!==1&&n!==5)error=Math.max(error,gap(far,next.d))
        if(n%2&&(n===1||n===5||join===1))error=Math.max(error,gap(f.o,next.r))
        for(const corner of [f.o,f.r,f.d,far]){
          const [x,y]=project(corner)
          error=Math.max(error,Math.abs(x)*.966-424,Math.abs(y)*.966-333)
        }
      }
      error=Math.max(error,gap(p[3].o,p[8].r),gap(p[4].r,p[7].o))
      if(join===0)error=Math.max(error,gap(p[3].r,p[7].r))
      // The two tips are opposite only in the open cross, before binding.
      if(i===840)error=Math.max(error,Math.abs(gap(p[3].r,p[7].r)-2))
    }
    expect(error).toBeLessThan(1e-8)
    const open=crease.paperScene(36.9).faces
    expect(open.find(f=>f.num===7).r[2]).toBeGreaterThan(.5)
    expect(open.find(f=>f.num===3).r[2]).toBeLessThan(-.5)
  })

  function setup() {
    const life=new AbortController()
    const steps=document.createElement('div')
    const list=document.createElement('details')
    list.open=true
    list.append(document.createElement('summary'))
    steps.append(list)
    const canv=document.createElement('canvas')
    const ctx=/** @type {CanvasRenderingContext2D} */(/** @type {unknown} */({canvas:canv,scale:vi.fn()}))
    vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(ctx)
    const draw=vi.spyOn(crease,'picture').mockImplementation(()=>{})
    const jobs=new Map()
    let id=0
    vi.stubGlobal('requestAnimationFrame',fn=>{jobs.set(++id,fn);return id})
    vi.stubGlobal('cancelAnimationFrame',k=>jobs.delete(k))
    const tick=ms=>{
      const due=[...jobs.values()]
      jobs.clear()
      for(const fn of due)fn(ms)
    }
    const pages=leaves()
    const current=Object.assign(()=>!life.signal.aborted,{signal:life.signal})
    const pause=lesson(steps,pages,current)
    const [prev,play,next]=steps.querySelectorAll('button')
    const slider=steps.querySelector('input'),select=steps.querySelector('select')
    if(!slider||!select)throw new Error('No fold controls')
    return {pause,prev,play,next,slider,select,list,life,steps,pages,jobs,tick,draw,canv}
  }

  afterEach(()=>vi.unstubAllGlobals())

  it('waits for Play, stops at a selected pose and gives the keyboard the finished book',()=>{
    const {play,prev,next,slider,select,jobs,draw,pages}=setup()
    expect(jobs.size).toBe(0)
    expect(draw).toHaveBeenCalledWith(expect.anything(),0,pages)
    prev.click()
    expect(slider.value).toBe('0')
    play.click()
    expect(jobs.size).toBe(1)
    select.selectedIndex=5
    select.dispatchEvent(new Event('change'))
    expect(draw).toHaveBeenLastCalledWith(expect.anything(),21,pages)
    expect(jobs.size).toBe(0)
    next.click()
    expect(slider.value).toBe('26.8')
    prev.click()
    expect(slider.value).toBe('21')
    play.click()
    slider.value=slider.max
    slider.dispatchEvent(new Event('input'))
    expect(jobs.size).toBe(0)
    expect(play.textContent).toBe('Replay')
    expect(select.value).toContain('Yours to keep')
    play.click()
    expect(slider.value).toBe('0')
    play.click()
    expect(jobs.size).toBe(0)
  })

  it('pauses while reading the steps or choosing another fold',()=>{
    const {play,list,select,tick,jobs}=setup()
    vi.spyOn(performance,'now').mockReturnValue(1000)
    play.click()
    tick(38200)
    expect(select.value).toContain('Open a diamond')
    list.open=true
    list.dispatchEvent(new Event('toggle'))
    expect.soft(jobs.size).toBe(0)
    expect.soft(play.textContent).toBe('Play')
    play.click()
    select.dispatchEvent(new Event('pointerdown'))
    expect(jobs.size).toBe(0)
  })

  it('rejects old animation callbacks on return and blanks the diagram on dismissal',()=>{
    const {play,draw,pause,life,jobs,tick,canv}=setup()
    vi.spyOn(performance,'now').mockReturnValue(100)
    play.click()
    const late=[...jobs.values()][0]
    pause()
    play.click()
    late(8900)
    expect(draw).toHaveBeenCalledTimes(1)
    tick(59600)
    expect(play.textContent).toBe('Replay')
    expect(jobs.size).toBe(0)
    play.click()
    const pending=[...jobs.values()][0]
    life.abort()
    draw.mockClear()
    pending(16000)
    play.click()
    expect(jobs.size).toBe(0)
    expect(draw).not.toHaveBeenCalled()
    expect([canv.width,canv.height]).toEqual([1,1])
  })

  it('falls back to the printed steps on a failed frame',()=>{
    const {list,play,draw,canv,jobs,tick}=setup()
    vi.spyOn(performance,'now').mockReturnValue(0)
    draw.mockImplementationOnce(()=>{throw new Error('No graphics surface')})
    play.click()
    tick(1000)
    expect(jobs.size).toBe(0)
    expect(list.open).toBe(true)
    expect(canv.width).toBe(1)
    expect(canv.parentElement?.hidden).toBe(true)
  })
})
