import { paper } from '../ink.js'
import { pngImage } from '../post/book-png.js'

// The order belongs to the printed ticket even if the atlas changes order.
// The card carries just the states where Fig was found in the game.
export const places = 'AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY'.split(' ')
export const width=2160, height=1260

const jobs=[
  [0,'Passenger'], [1,'Messenger'], [5,'Keeper'], [12,'Conductor'],
  [24,'First mate'], [36,'Pilot'], [51,'Postmaster']
]
export function station(count) {
  const i=jobs.findIndex(([mark])=>count<mark)
  return { title:jobs[i===-1?jobs.length-1:i-1][1], next:i===-1?0:Number(jobs[i][0]) }
}

// Each gold punch also makes a gold tooth down the tear line.
// The reader checks both marks, not the portrait, text or file name.
export const tooth=i=>({ x:1080+21, y:80+22*i })
export const spot=i=>({
  x:1620+(i%9-4+(i>=45?1.5:0))*98,
  y:346+Math.floor(i/9)*119
})
export const navy='#122c42', ivory='#ffedc6', foil='#ffb834'
const colors=[navy,ivory,foil].map(s=>[1,3,5].map(i=>parseInt(s.slice(i,i+2),16)))
const invalid=()=>new Error('Choose a Night Mail punch card saved as a PNG here.')

export function readPunches(pixels) {
  if(pixels.length!==width/2*height*4)throw invalid()
  function test({ x,y },index) {
    for(const dx of [-2,0,2])for(const dy of [-2,0,2]){
      const at=((y+dy)*(width/2)+x+dx-width/2)*4
      if(pixels[at+3]!==255 || colors[index].some((v,k)=>Math.abs(pixels[at+k]-v)>15))return false
    }
    return true
  }
  const marks=[]
  for(const [i,ab] of places.entries()){
    const p=spot(i)
    const t=tooth(i)
    if(test(p,2) && test(t,2))marks.push(ab)
    else if(!test(p,1) || !test(t,0))throw invalid()
    if(!test({x:p.x-26,y:p.y},0))throw invalid()
  }
  return marks
}

export async function readCard(blob) {
  if(blob.size<=0 || blob.size>12*1024*1024)throw invalid()
  const bytes=new Uint8Array(await blob.arrayBuffer())
  const png=pngImage(bytes,width,height)
  if(typeof createImageBitmap!=='function')throw invalid()
  const image=await createImageBitmap(png)
  try{
    if(image.width!==width || image.height!==height)throw invalid()
    const c=paper(width/2,height)
    c.drawImage(image,-width/2,0)
    return readPunches(c.getImageData(0,0,width/2,height).data)
  }finally{image.close()}
}
