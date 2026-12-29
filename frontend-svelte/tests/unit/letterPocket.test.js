import { afterEach, describe, expect, it, vi } from 'vitest'
import { paintBook } from '../../static/night-mail/home/art.js'
import { fold, impose, order, pagePDF } from '../../static/night-mail/home/fold.js'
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
