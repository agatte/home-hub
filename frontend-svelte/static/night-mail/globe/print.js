import { line, oval, paper, rect, star } from '../ink.js'
import { plate } from '../album/press.js'
import { editions } from '../album/registers.js'
import { encode } from '../post/code.js'
import { calendar, channels, timestamp } from '../post/directory.js'
import { dial, frame } from './instrument.js'
import { receiving } from './route.js'

const gold='#edc17e',cream='#fee7ba',milk='#fff8df',red='#9a3f27',night='#0c1730'
function label(c,words,x,y,size,max,ink=milk,style='Georgia, serif',align='center'){
  c.save()
  c.textAlign=align
  c.fillStyle=ink
  c.font='bold '+size+'px '+style
  const w=c.measureText(words).width
  if(w>max)c.font='bold '+Math.floor(size*max/w)+'px '+style
  c.fillText(words,x,y,max)
  c.restore()
}

function rule(c,y,color){
  line(c,color,1.5,[60,y,424,y])
  line(c,color,1.5,[536,y,900,y])
  for(const x of [436,524])oval(c,color,x,y,3)
  star(c,480,y,10,color)
  for(const x of [458,502])star(c,x,y,5,color)
}

// A traveller gets one printed postmark here. An itinerary may have
// hundreds of cards. Its only complete portable copy is still the book.
export function keepsake(index,map,chart,focus,card,sample,play){
  const site=index.get(card.site)
  const count=chart.points.length
  const complete=!play&&chart.lit?.every(Boolean)
  const title=complete?'MY CONSTELLATION':play?'THE ORBITAL POST':'THE NIGHT GLOBE'
  const kind=sample?'S P E C I M E N':'N I G H T   M A I L'
  const view=play?receiving(site,play.pass):chart.home
  const sky=play?.pass.samples[play.pass.peak]
  const text=play?'ISS replay   /   '+timestamp(sky.time):
    count+' '+(count===1?'postmark':'postmarks')+'   /   '+chart.miles.toLocaleString('en-US')+' mi between pins'
  const caption=play?'Peak sample   ·   '+sky.elevation.toFixed(1)+'° above the horizon   ·   '+Math.round(sky.range)+' km away':
    'Stop '+(focus+1)+' of '+count+'   ·   '+channels[card.kind].label
  const p=paper(960,1280,2)
  rect(p,night,0,0,960,1280)
  p.save()
  p.translate(0,160)
  frame(p)
  dial(p,map(view),chart,view,focus,play)
  p.restore()
  rect(p,'#080e22',0,0,960,160)
  rect(p,cream,0,1080,960,200)
  for(const inset of [16,23]){
    p.strokeStyle=gold
    p.lineWidth=inset===16?3:1
    p.strokeRect(inset,inset,960-inset*2,1064-inset)
    p.strokeStyle=red
    p.strokeRect(inset,1095+(inset-16),960-inset*2,184-inset*2)
  }
  for(const x of [64,896]){
    star(p,x,73,17,gold)
    star(p,x,110,6,gold)
    star(p,x,46,6,gold)
  }
  label(p,kind+'     /     '+title,480,64,21,749,gold,'sans-serif')
  label(p,site.label,480,127,57,750)
  rule(p,153,gold)
  const print=editions(index,[]).all.find(entry=>entry.ab===site.state.ab)
  p.save()
  p.translate(133,1170)
  p.rotate(-.073)
  p.drawImage(plate(print,.48),-79,-69,158,137)
  p.restore()
  label(p,text,563,1139,31,641,night)
  label(p,caption,563,1171,21,640,red,'sans-serif')
  const ref=site.region?'State pin at '+site.reference:''
  const day=card.date?'Trip  '+calendar(card.date):''
  const heading=[ref,day,'This postmark'].filter(Boolean).join('   /   ')
  label(p,heading,563,1201,18,630,night,'sans-serif')
  label(p,encode(card),563,1231,22,647,night,'monospace')
  return p.canvas
}
