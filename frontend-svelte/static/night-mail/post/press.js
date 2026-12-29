import { honey, line, oval, paper, rect, shape, star, TAU, wash } from '../ink.js'
import { stamp } from '../album/frame.js'
import { grain } from '../sky.js'
import { chart } from './atlas.js'
import { encode, paintWindows, readWindows } from './code.js'
import { channels, byJourney, calendar, details, totals } from './directory.js'
import { illustration } from './illuminations.js'
import { decode36, encode36 } from './radio.js'

const blue = '#13304b'
const red = '#ae352f'
const cream = '#fff1d0'
const series = '#27606b'
const serif = 'Georgia, "Times New Roman", serif'
const sans = 'Arial, sans-serif'
const tag = 'bold 20px ' + sans

export function text(c, face, color, words, x, y, maxWidth, align = 'left') {
  c.fillStyle = color
  c.textAlign = align
  c.textBaseline = 'middle'
  c.font = face
  if (maxWidth && c.measureText(words).width > maxWidth) {
    const scale = Math.max(.65,maxWidth/c.measureText(words).width)
    c.font = face.replace(/[\d.]+px/,a=>Math.floor(parseFloat(a)*scale)+'px')
  }
  c.fillText(words,x,y,maxWidth || 2000)
}

export function trim(c, w, h) {
  rect(c,wash(c,0,h,'#f6e0b5','#fff4d8','#f5e2be'),0,0,w,h)
  c.save()
  c.beginPath()
  c.rect(10,10,w-20,h-20)
  c.clip()
  for (let i=-h;i<w;i+=36) {
    shape(c,(i+h)%72 === 0 ? red : blue, [i,h,i+h,0,i+h+19,0,i+19,h])
  }
  c.restore()
  rect(c,cream,19,19,w-38,h-38)
}

// The postcard has a tilted seal. The book keeps the state upright for a town pin.
/** @param {{x:number, y:number, region?:boolean}} [pin] */
function stateSeal(c,s,x,y,pin) {
  const pairs = [...s.path.matchAll(/(\d+),(\d+)/g)]
  const [xs,ys] = [1,2].map(i => pairs.map(p => Number(p[i])))
  const xmin=Math.min(...xs), xmax=Math.max(...xs)
  const ymin=Math.min(...ys), ymax=Math.max(...ys)
  const size=Math.min((pin?110:88)/(xmax-xmin),(pin?84:64)/(ymax-ymin))
  c.save()
  c.translate(x,y)
  if(!pin)c.rotate(.16)
  for(const [radius,color] of [[89,blue],[86,honey],[81,blue],[76,'#2b5364']])oval(c,color,0,0,radius)
  for (let j=0;j<60;j++) {
    line(c,honey,j%5?1:2,[0,80,0,j%5?77:72])
    c.rotate(TAU/60)
  }
  if(!pin)for(const d of [-1,1])star(c,d*60,0,8,honey)
  c.save()
  c.translate(0,-12)
  c.scale(size,size)
  c.translate(-(xmin+xmax)/2,-(ymin+ymax)/2)
  c.fillStyle=cream
  c.fill(new Path2D(s.path),'evenodd')
  // A whole state has a reference station but no town to mark.
  if(pin&&!pin.region){
    oval(c,cream,pin.x,pin.y,13/size)
    oval(c,red,pin.x,pin.y,9/size)
  }
  c.restore()
  text(c,(pin?'bold 29px ':'bold 26px ')+serif,honey,s.ab,0,pin?51:42,82,'center')
  c.restore()
}

// The Night Globe assigns every typed stop a radio card. Give each state
// its own book cover without changing the postcard or its radio image.
function cover(place,print) {
  const c=paper(360,221)
  // Crop inside the 800 × 570 engraving at (50,50), without making a large print.
  // Keep low foregrounds and place the seal clear of Fig.
  c.save()
  c.scale(360/796,221/488)
  c.translate(-52,print.y>405?-116:-84)
  stamp(c,print,print.title,print.ab,print.ink,false)
  c.restore()
  c.translate(print.x>532 && print.y>262 ? 56 : 304,165)
  c.scale(.5,.5)
  stateSeal(c,place.state,0,0,place)
  return c.canvas
}

export function thumbnail(pic,record,place,print) {
  const c=pic.getContext('2d')
  if(!c)return
  if(print){
    try {
      c.drawImage(cover(place,print),0,0,pic.width,pic.height)
      return
    } catch {
      // A missing illustration must not block this card or the rest of the page.
    }
  }
  c.save()
  c.scale(pic.width/960,pic.height/588)
  illustration(record)(c,2.25)
  c.restore()
}

function texture(c,w,h){
  rect(c,c.createPattern(grain(),'repeat'),0,0,w,h)
}

function scene(r) {
  const c=paper(960,588)
  illustration(r)(c,2.25)
  return c.canvas
}

// The full-size print and the audio share a plate. The lower strip of the
// 320 × 240 transmission is a whole, recoverable postmark, including its date.
export function impression(index,r,art=scene(r)) {
  const c=paper(1200,800,1.5)
  const p=index.get(r.site), ch=channels[r.kind]
  const info=details(index,r)
  trim(c,1200,800)
  rect(c,blue,29,29,1142,644)
  c.drawImage(art,31,31,1138,640)
  rect(c,wash(c,456,671,'#05152900','#0412257f','#041128f5'),31,410,1138,261)
  text(c,'italic 27px '+serif,honey,r.date ? 'Trip   ·   ' + calendar(r.date) : 'Somewhere along the way',68,544,830)
  text(c,'bold 84px '+serif,cream,p.label,65,609,845)
  stateSeal(c,p.state,1045,553)
  text(c,tag,red,'N I G H T   M A I L     /     ' + ch.issue,51,710,348)
  text(c,'bold 27px '+serif,blue,ch.label,51,744,358)
  line(c,'#bfa784',2,[421,698,421,757])
  text(c,'bold 25px '+serif,blue,info.title,448,709,413)
  text(c,'18px '+sans,series,(r.time ? 'Data   ·   ' : '')+info.line,448,743,410)
  text(c,'italic 22px '+serif,series,'The Listening Post',1142,727,255,'right')
  texture(c,1200,800)
  return c.canvas
}

export function send(r) {
  const c=paper(320,240)
  c.imageSmoothingQuality='high'
  c.drawImage(scene(r),0,0,320,196)
  const code=encode(r)
  paintWindows(c,code)
  const wav=encode36(c.getImageData(0,0,320,240).data)
  const pixels=decode36(wav.buffer)
  const recovered=readWindows(pixels)
  if(!recovered || encode(recovered)!==code)throw new Error('The signal lost a window. Try the code instead.')
  return { pixels, wav, record:recovered }
}

export function contactSheet(index, records) {
  const stats=totals(records,index)
  const ordered=byJourney(records)
  const stops=ordered.map(r=>index.get(r.site))
  const c=paper(1600,1200,1.5)
  trim(c,1600,1200)
  text(c,'bold 61px '+serif,blue,'The Listening Post',70,92,670)
  const names=[...new Set(stops.map(p=>p.state.ab))].sort()
  text(c,'italic 28px '+serif,series,stats.states+' of 50 states'+(stats.dc?' + DC':'')+'     ·     '+stats.count+(stats.count===1?' card':' cards'),1530,97,750,'right')
  const map=chart(index,1.15)
  c.save()
  c.translate(40,161)
  c.scale(.76,.76)
  map.paint(c,stops,null)
  c.restore()
  text(c,'bold 22px '+sans,red,'N I G H T   M A I L',66,1128,288)
  text(c,'bold 24px '+sans,series,names.join('   '),1530,1128,1170,'right')
  texture(c,1600,1200)
  return c.canvas
}
