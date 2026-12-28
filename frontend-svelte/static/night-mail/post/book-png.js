import { band, crc32, readBookLights, square } from './windows.js'

// Original single-frame canvas PNGs only. Check the small envelope before
// asking the browser for pixels. Keep the image data, never ancillary text,
// profiles, orientation tags or previews. Never display an imported image.
const signature = [137,80,78,71,13,10,26,10]
const check = ok => { if (!ok) throw new Error('Choose an original Night Mail picture book PNG or your JSON book.') }
const maximum = 24*1024*1024

export function pngImage(bytes, width=square, height=square) {
  check(bytes.length<=maximum && signature.every((b,i)=>bytes[i]===b))
  const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength)
  const parts=[bytes.subarray(0,8)]
  let data=false, tail=false, chunks=0
  for(let at=8;at+12<=bytes.length;){
    const len=view.getUint32(at)
    const end=at+len+12
    check(++chunks<=4096 && end<=bytes.length)
    const tag=String.fromCharCode(...bytes.subarray(at+4,at+8))
    check(/^[A-Za-z]{4}$/.test(tag))
    check(crc32(bytes.subarray(at+4,end-4))===view.getUint32(end-4))
    if(at===8){
      check(tag==='IHDR' && len===13 && view.getUint32(16)===width && view.getUint32(20)===height)
      check(bytes[24]===8 && [2,6].includes(bytes[25]) && !bytes[26] && !bytes[27] && !bytes[28])
    }else if(tag==='IDAT'){
      check(!tail)
      data=true
    }else if(tag==='IEND'){
      check(data && len===0 && end===bytes.length)
      parts.push(bytes.subarray(at,end))
      return new Blob(parts,{type:'image/png'})
    }else{
      check(/^[a-z]/.test(tag) && !['acTL','fcTL','fdAT','tRNS'].includes(tag))
      tail=data
      at=end
      continue
    }
    parts.push(bytes.subarray(at,end))
    at=end
  }
  throw new Error('This picture book is incomplete.')
}

export async function openPicture(index,file) {
  check(file.size>0 && file.size<=maximum)
  const png=pngImage(new Uint8Array(await file.arrayBuffer()))
  if(typeof createImageBitmap!=='function')throw new Error('Picture books need a newer browser. You can still use JSON.')
  const pic=await createImageBitmap(png)
  try {
    check(pic.width===square && pic.height===square)
    const canvas=document.createElement('canvas')
    canvas.width=square
    canvas.height=band.height
    const c=canvas.getContext('2d')
    if(!c)throw new Error('Unable to read the window lights here.')
    c.drawImage(pic,0,band.y,square,band.height,0,0,square,band.height)
    return readBookLights(index,c.getImageData(0,0,square,band.height).data)
  }finally{ pic.close() }
}
