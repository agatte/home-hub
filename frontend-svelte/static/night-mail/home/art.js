import { honey, line, paper, rect, star } from '../ink.js'
import { timestamp } from '../post/directory.js'
import { runningExpress } from '../post/running-express.js'
import { moon } from '../sky.js'
import { plate, paw } from '../album/press.js'
import { airship } from '../flight/airship.js'
import { backdrop, dye } from '../same-sky/linen.js'
import { hem } from '../same-sky/hem.js'
import { knot, silk } from '../same-sky/silk.js'
import { watchCat } from '../watch/watch-cat.js'
import { band, story } from './postbag.js'
import { room } from './den.js'
import { envelope, seal } from './marks.js'
import { wireless } from './wireless.js'

// Units are half a point. One folded page is 2¾ by 4¼ inches.
// A wide paper border keeps words, faces and numbers away from the edges.
export const width=396, height=612
const mid=width/2
const ink='#172f48', red='#a63126', sea='#116063', bronze='#92603a'
const snow='#ffffff', buff='#fff3d8', gold='#fbbb5c'
const book='Georgia, "Times New Roman", serif'

function words(c,txt,y,size,color=ink,style='',x=mid,w=296) {
  c.fillStyle=color
  c.font=style+' '+size+'px '+book
  c.textAlign='center'
  c.textBaseline='middle'
  c.fillText(txt,x,y,w)
}

function lines(c,msg,y,dy=28,size=23,color=ink,weight='italic') {
  for(const [i,t] of msg.entries())words(c,t,y+dy*i,size,color,weight)
}

// Keep words together, especially the two-letter state at the end.
// Prefer two balanced lines to squeezing long town names onto one.
function town(c,label,y,size=24) {
  c.font='bold '+size+'px '+book
  if(c.measureText(label).width<294)return words(c,label,y,size,ink,'bold')
  const a=label.split(' ')
  const cuts=a.slice(1).map((_,i)=>[a.slice(0,i+1).join(' '),a.slice(i+1).join(' ')])
  const cost=b=>Math.max(...b.map(t=>c.measureText(t).width))+(b[1].length<=2?120:0)
  const best=cuts.sort((a,b)=>cost(a)-cost(b))[0]
  if(!best)return words(c,label,y,19,ink,'bold')
  lines(c,best,y-12,24,20,ink,'bold')
}

function border(c,n,heading) {
  wordmark(c,heading,n===4||n===5?54:61)
  for(const side of [-1,1]) {
    const end=mid+side*146
    line(c,bronze,1.45,[mid+side*23,543,end,543])
    star(c,end,543,4.5,red)
  }
  words(c,String(n),543,19,red,'bold')
}

function wordmark(c,t,y,tone=red,x=mid) {
  words(c,t.toUpperCase().split('').join(' '),y,16,tone,'bold',x)
}

function mark(c,i,x,y,s) {
  c.save()
  c.translate(x,y)
  c.scale(s,s)
  seal(c,i)
  c.restore()
}

function crop(c,x,y,w,h,s,dx,dy,fn) {
  c.save()
  c.beginPath()
  c.rect(x,y,w,h)
  c.clip()
  c.translate(x+dx,y+dy)
  c.scale(s,s)
  fn()
  c.restore()
}

function cover(c,letter) {
  rect(c,ink,42,40,312,526)
  c.lineWidth=1.65
  c.strokeStyle='#d1a365'
  c.strokeRect(50,48,296,510)
  wordmark(c,'Night Mail',80,gold)
  words(c,'A Letter',133,56,buff,'italic bold')
  words(c,'Home',190,61,buff,'italic bold')
  for(const s of [-1,1])star(c,mid+s*112,187,7,gold)
  crop(c,55,237,286,244,.35,-4,-2,()=>room({...letter,progress:0,opened:false},.93)(c,2.6))
  wordmark(c,'Gannet Light',520,honey)
}

function posted(c,label) {
  border(c,2,'The keeper')
  envelope(c,mid,145,.87,-.105)
  wordmark(c,'Posted in',235,sea)
  town(c,label,274)
  lines(c,['Dear Captain,','Fig has been sleeping','on the wireless ever','since you left. Tonight','he tapped out a letter.','It’s addressed to you.'],328,27,22)
  words(c,'— Nell',498,25,red,'italic bold')
}

function midnight(c,place) {
  border(c,3,'Midnight Local')
  // Use only the locomotive. Never put the sender’s signal in a keepsake.
  crop(c,45,97,306,199,.612,0,0,()=>{
    backdrop(c,326,dye(-15),0,place.site)
    c.drawImage(moon(),208,-40,262,262)
    c.save()
    c.translate(0,99)
    hem(c,place,0,false)
    c.restore()
    rect(c,ink,0,291,500,37)
    for(const y of [291,306,312])line(c,gold,2.1,[0,y,500,y])
    c.translate(-364,174)
    c.scale(.42,.42)
    runningExpress(.71)(c,957)
  })
  c.save()
  c.translate(71,295)
  c.rotate(-.21)
  mark(c,0,0,0,1.04)
  c.restore()
  lines(c,['“I punched it twice.','Once for you and once','for whatever’s purring','in the envelope.”'],347)
  words(c,'— The conductor',485,23,red,'italic bold')
}

// A single illustrated spread. The connecting threads can cross the fold.
// All three actual star names and both towns stay on their respective pages.
function spread(c,plan) {
  const H=372
  crop(c,43,126,706,263,.706,0,0,()=>{
    plan.pair.forEach((place,i)=>{
      const style=dye(plan.views[i].sun)
      backdrop(c,H,style,i,place.site)
      c.save()
      c.translate(i*500,H-170)
      c.beginPath()
      c.rect(0,0,500,170)
      c.clip()
      hem(c,place,i,style.day)
      c.restore()
    })
    for(const [i,t] of plan.threads.entries()){
      const x=71+i*88, y=51+i*54, r=1000-x, z=y+Math.sign(t.l-t.r)*13
      c.save()
      c.setLineDash([8,5])
      c.beginPath()
      c.moveTo(x,y)
      c.bezierCurveTo(446,y-73,606,z+120,r,z)
      c.lineWidth=3.1
      c.strokeStyle=silk[t.slot]
      c.stroke()
      c.restore()
      knot(c,t.slot,x,y,1.12)
      knot(c,t.slot,r,z,1.12)
    }
    c.save()
    c.translate(495,177)
    c.rotate(-.09)
    c.scale(.48,.48)
    airship(.8)(c,1.2)
    c.restore()
  })
}

function pair(c,plan) {
  border(c,4,'The Starling')
  town(c,plan.pair[0].label,96,21)
  lines(c,['“A little white paw','rubbed off the address','above the clouds.”'],430,29,23)
  c.save()
  c.translate(width,0)
  border(c,5,'Same sky')
  town(c,plan.pair[1].label,96,21)
  words(c,'We stitched it back in stars.',418,22,ink,'italic')
  const all=plan.threads.map(t=>t.name)
  words(c,all.join('  ·  '),458,20,sea,'bold')
  words(c,timestamp(plan.time),497,18,bronze,'bold')
  c.restore()
  spread(c,plan)
}

function radio(c,letter) {
  const {station,plan}=letter
  border(c,6,'The wireless')
  lines(c,['In the last town,','a small amber light','came on.'],110,29,24)
  crop(c,43,211,310,161,.55,1,0,()=>wireless(1.25)(c,1.92,1,station.channel/6))
  town(c,plan.pair[1].label,416,22)
  words(c,station.id+'  ·  '+band(station.channel)+' MHz',464,23,red,'bold')
  words(c,'Weather radio directory',504,18,sea,'italic')
}

function reply(c,letter) {
  const [a,b,d,name]=story(letter)
  border(c,7,'The reply')
  crop(c,58,87,280,198,.56,8,4,()=>watchCat(1.24)(c,2.6,{watch:-.17,doze:0,touch:0}))
  words(c,a,309,24,red,'italic bold')
  const split=(s,n)=>[s.split(' ').slice(0,n).join(' '),s.split(' ').slice(n).join(' ')]
  lines(c,[...split(b,5),...split(d,6)],350,28,22)
  words(c,'— '+name,487,29,red,'italic bold')
  paw(c,278,486,.57,red)
}

function back(c,print) {
  wordmark(c,'Find Fig',60)
  c.drawImage(plate(print,1),56,88,284,246)
  for(const [i,t] of ['For','From'].entries()) {
    const y=382+i*53
    line(c,bronze,1.35,[i?117:99,y+7,343,y+7])
    words(c,t,y-3,22,ink,'italic',i?76:69)
  }
  for(let i=0;i<3;i++)mark(c,i,mid+(i-1)*92,518,.91)
}

export function paintBook(letter,print,scale=2) {
  if(!letter.opened||!print||print.ab!==letter.plan.pair[1].state.ab)throw new Error('Incomplete letter')
  const sheets=Array.from({length:8},()=>{
    const c=paper(width,height,scale)
    rect(c,snow,0,0,width,height)
    return c
  })
  cover(sheets[0],letter)
  posted(sheets[1],letter.plan.pair[0].label)
  midnight(sheets[2],letter.plan.pair[0])
  const both=paper(width*2,height,scale)
  rect(both,snow,0,0,width*2,height)
  pair(both,letter.plan)
  for(let i=0;i<2;i++){
    const w=both.canvas.width/2
    sheets[3+i].drawImage(both.canvas,w*i,0,w,both.canvas.height,0,0,width,height)
  }
  radio(sheets[5],letter)
  reply(sheets[6],letter)
  back(sheets[7],print)
  return sheets.map(c=>c.canvas)
}
