import { line, paper, rect, star, wash } from '../ink.js'
import { grain } from '../sky.js'
import { timestamp } from '../post/directory.js'
import { text, trim } from '../post/press.js'
import { band, story } from './postbag.js'
import { room, width, height } from './den.js'
import { seal } from './marks.js'

const serif='Georgia, "Times New Roman", serif'
const blue='#132c44', red='#9f3826', cedar='#633338'
const dark='#0a182f', light='#ffde95'
const center='center'

function banner(c,x,y,w) {
  for(const dir of [-1,1]){
    const a=x+w*dir
    line(c,'#ad6841',1,[x+14*dir,y,a,y])
    line(c,'#ad6841',1,[a-dir*20,y-4,a,y,a-dir*20,y+4])
    star(c,a-dir*29,y,4,red)
  }
  star(c,x,y,10,red)
}

function portrait(c,letter,x,y,size) {
  const paint=room(letter,1.75)
  c.save()
  c.translate(x,y)
  c.scale(size/width,size/width)
  rect(c,dark,-6,-6,width+12,height+12)
  rect(c,'#bc793a',-3,-3,width+6,height+6)
  c.beginPath()
  c.rect(0,0,width,height)
  c.clip()
  paint(c,3.2)
  c.restore()
}

function words(c,letter,x,y) {
  const [first,message,last,fig]=story(letter)
  const note=(textBody,d,size=29,font='italic ',color=blue)=>
    text(c,font+size+'px '+serif,color,textBody,x,y+d,489,center)
  note(first,0,37,'italic bold ',cedar)
  for(const [i,para] of [message,last].entries()){
    const start=i?172:69
    const parts=para.split(' ')
    const cut=Math.ceil(parts.length/2)
    note(parts.slice(0,cut).join(' '),start)
    note(parts.slice(cut).join(' '),start+38)
  }
  note('— '+fig,276,34,'italic bold ',red)
  for(let i=0;i<3;i++){
    c.save()
    c.translate(x+(i-1)*123,y+376)
    c.scale(1.46,1.46)
    seal(c,i)
    c.restore()
  }
}

// A keepsake, never an import format. Only the visible names, time, station
// and stitched stars travel with the artwork. No LP1, book, or file metadata.
export function keepsake(letter) {
  const c=paper(1350,900,2)
  const {pair,time,threads}=letter.plan
  trim(c,1350,900)
  rect(c,wash(c,0,900,'#ffe5bc','#fff3d0','#fff5d7','#ffdc9c'),26,26,1298,848)
  c.strokeStyle='#8f4a34'
  c.lineWidth=1.4
  c.strokeRect(32,32,1286,836)
  line(c,'#af633790',1.7,[769,77,769,821])
  for(const y of [65,833])star(c,769,y,7,red)
  const left=401, right=1041
  const say=(s,x,y,max,fs,color=blue)=>text(c,fs,color,s,x,y,max,center)
  say('N I G H T   M A I L     /     G A N N E T   L I G H T',left,90,599,'bold 20px '+serif,red)
  portrait(c,letter,68,145,666)
  rect(c,dark,63,740,676,72)
  say(threads.map(t=>t.name).join('     ·     '),left,765,626,'bold 23px '+serif,light)
  say(timestamp(time),left,792,626,'16px '+serif,'#ffe8bc')
  say('A Letter Home',right,118,461,'italic bold 63px '+serif,blue)
  say('From '+pair[0].label,right,189,457,'bold 26px '+serif,red)
  say('to '+pair[1].label,right,226,457,'bold 26px '+serif,red)
  banner(c,right,266,208)
  words(c,letter,right,326)
  say(letter.station.id+'     ·     '+band(letter.step)+' MHz',right,801,419,'bold 24px '+serif,cedar)
  rect(c,c.createPattern(grain(),'repeat'),0,0,1350,900)
  return c.canvas
}
