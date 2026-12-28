import { atlas } from './directory.js'
import { parseReports } from './earth.js'

export const maxBytes = 4 * 1024 * 1024

// Account for expanded bytes before allocating a full string.
export async function limited(stream, max) {
  const reader=stream.getReader()
  const utf=new TextDecoder('utf-8',{fatal:true})
  let total=0, data=''
  try {
    while(true) {
      const {done,value}=await reader.read()
      if(done)return data+utf.decode()
      total+=value.length
      if(total>max)throw new Error('This chart is too large.')
      data+=utf.decode(value,{stream:true})
    }
  } finally {
    reader.cancel().catch(()=>{})
  }
}

export async function unpack(bytes) {
  if (bytes.length > maxBytes) throw new Error('The file exceeds 4 MiB.')
  if(bytes[0]===31 && bytes[1]===139) {
    if(typeof DecompressionStream==='undefined')throw new Error('Open this in a recent browser with gzip support.')
    return limited(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip')),maxBytes)
  }
  return new TextDecoder('utf-8',{fatal:true}).decode(bytes)
}

export async function readChart() {
  const packed=document.getElementById('edition')
  let bytes
  if(packed) {
    const data=atob(packed.textContent.trim())
    bytes=new Uint8Array(data.length)
    for(let j=0;j<data.length;j++)bytes[j]=data.charCodeAt(j)
  }else{
    const r=await fetch('./chart.gz',{credentials:'omit',mode:'same-origin',referrerPolicy:'no-referrer'})
    if(!r.ok)throw new Error('Chart unavailable')
    bytes=new Uint8Array(await r.arrayBuffer())
  }
  const db=JSON.parse(await unpack(bytes))
  if(db.places.length!==32041 || db.radio.length!==1028 || Object.keys(db.states).length!==51) {
    throw new Error('Incomplete atlas')
  }
  return atlas(db)
}

export async function readReports(file) {
  if(!file?.size||file.size>maxBytes)throw new Error('Choose one NOAA data file under 4 MiB.')
  const raw=await unpack(new Uint8Array(await file.arrayBuffer()))
  const rows=parseReports(raw).filter(r=>r.time >= Date.UTC(2000,0,1))
  if(!rows.length)throw new Error('No readings found. Use the original airport CSV or marine text file.')
  return {kind:rows[0].kind,rows}
}
