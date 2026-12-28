import { encode, fromWindows, windowBits } from './code.js'
import { bookLimit, saveBook } from './directory.js'

// LPB1. Each card uses the same 160 lit or dark windows as the WAV.
// One fixed row under the buildings says how many cards are on the street.
// The diagram, lights and reader all use original, unscaled pixel positions.
export const square = 2400
export const band = { y:1040, height:640 }
const roofs = [1060, 1180, 1190, 1230, 1210, 1240, 1110, 1040]
export const blocks = roofs.map((y,i) => ({ x:86+284*i, y }))
const marquee = 1664
const valid = ok => { if (!ok) throw new Error('Choose the original Night Mail picture book PNG. Crops and edited copies can lose windows.') }

// Standard PNG CRC-32, also used to catch accidental changes in the card order.
// Neither a checksum nor the visible art authenticates a book.
const table = Array.from({length:256}, (_,n) => {
  for(let i=0;i<8;i++)n = (n>>>1) ^ ((n&1) ? 0xedb88320 : 0)
  return n
})

export function crc32(bytes) {
  let value=0xffffffff
  for(const b of bytes)value = (value>>>8) ^ table[(value^b)&255]
  return (value^0xffffffff)>>>0
}

const binary = (n,width) => n.toString(2).padStart(width,'0')
const magic = binary(0x4c504231,32)
const flip = bits => bits.replace(/[01]/g,b=>b==='1'?'0':'1')
function ticket(records) {
  const check = crc32(new TextEncoder().encode(saveBook(records)))
  const row = magic+binary(records.length,16)+binary(check,32)
  return row+flip(row)
}

export function floors(count) {
  valid(Number.isInteger(count) && count>=1 && count<=bookLimit)
  return count<=8 ? 1 : count<=32 ? 2 : count<=128 ? 4 : 8
}

// Fill one flat on each block before starting the next floor of flats.
export function flat(slot, n) {
  const block=blocks[slot%8]
  const room=Math.floor(slot/8)
  const pitch=24/n
  return { x:block.x+room%n*10*pitch, y:block.y+Math.floor(room/n)*16*pitch, pitch }
}

function lights(slot,n,visit) {
  if(slot<0) {
    for(const {x} of blocks) {
      for(let i=0;i<20;i++)visit(x+6+i*12,marquee,12)
    }
    return
  }
  const {x,y,pitch}=flat(slot,n)
  const center=Math.floor(pitch/2)
  for(let row=0;row<16;row++){
    for(let col=0;col<10;col++)visit(x+col*pitch+center,y+row*pitch+center,pitch)
  }
}

const gold=[255,231,166], blue=[39,67,88]
export function paintBook(records,paint) {
  const n=floors(records.length)
  function draw(slot,bits) {
    let i=0
    lights(slot,n,(x,y,pitch)=>paint(x,y,pitch,bits[i++]==='1',slot))
  }
  draw(-1,ticket(records))
  records.forEach((r,i)=>draw(i,windowBits(encode(r))))
}

export function readBookLights(index,rgba) {
  valid(rgba.length===square*band.height*4)
  function scan(slot,n) {
    let bits=''
    lights(slot,n,(x,y)=>{
      const start=4*((y-band.y)*square+x)
      // A dark room is blue. A missing, transparent or black room is damage.
      const matches=rgb=>rgb.every((k,i)=>Math.abs(rgba[start+i]-k)<=6)
      valid(rgba[start+3]===255 && (matches(gold)||matches(blue)))
      bits+=rgba[start]>128?'1':'0'
    })
    return bits
  }
  const row=scan(-1,1)
  valid(row.startsWith(magic) && row.slice(80)===flip(row.slice(0,80)))
  const count=parseInt(row.slice(32,48),2)
  const n=floors(count)
  const records=Array.from({length:count},(_,i)=>{
    const r=fromWindows(scan(i,n))
    valid(r)
    return index.verify(r)
  })
  valid(ticket(records)===row && new Set(records.map(encode)).size===count)
  return records
}
