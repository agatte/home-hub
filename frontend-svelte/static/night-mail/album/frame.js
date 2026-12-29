import { line, oval, path, random, rect, shape, star, TAU, wash } from '../ink.js'
import { littlePaw, tabby } from '../tabby.js'

const fibre='#fff2cc'

function typeset(c,words,x,y,w,brush,size,font='Georgia',weight='bold',align='center') {
  c.fillStyle=brush
  c.font=weight+' '+size+'px '+font
  c.textBaseline='middle'
  c.textAlign=align
  c.fillText(words,x,y,w)
}
export function paperEdge(c) {
  // Unused paper around the perforations stays transparent.
  c.beginPath()
  c.rect(0,0,900,780)
  c.clip()
  for(let i=0;i<=30;i++)for(const y of [0,780]){
    c.moveTo(i*30+9,y)
    c.arc(i*30,y,9,0,TAU)
  }
  for(let i=1;i<26;i++)for(const x of [0,900]){
    c.moveTo(x+9,i*30)
    c.arc(x,i*30,9,0,TAU)
  }
  c.clip('evenodd')
  rect(c,wash(c,0,780,'#f7efd9','#fff9e6','#f0dbb5'),0,0,900,780)
}

export function engraving(c,title,ab,ribbon) {
  const pigment='#102133'
  rect(c,pigment,38,38,824,704)
  rect(c,fibre,42,42,816,696)
  rect(c,pigment,46,46,808,688)
  rect(c,ribbon,48,618,804,114)
  line(c,fibre,2,[59,629,840,629,840,722,59,722,59,629])
  const wide=title.length>10
  const name=ab==='DC'?'Washington, D.C.':title
  typeset(c,name.toUpperCase(),450,681,wide?476:473,fibre,wide?56:71)
  typeset(c,'N I G H T',124,660,99,fibre,19,'Arial')
  typeset(c,'M A I L',124,692,93,fibre,19,'Arial')
  typeset(c,ab,774,677,99,fibre,51)
  for(const x of [188,712])star(c,x,675,14,fibre)
}

function paperNoise(c,grains) {
  const r=random(331)
  c.save()
  c.globalAlpha=.17
  for(let i=0;i<grains;i++){
    rect(c,i%3===1?'#fbe7af':'#030f1a',r(9,894),r(9,772),r(.48,1.81),r(.32,1.93))
  }
  c.restore()
}

export function fig(c,x,y,look=0,paws=true) {
  c.save()
  c.translate(x,y)
  if(look<0)c.scale(-1,1)
  tabby(c,1,.7)
  if(paws)for(const side of [-1,1]) littlePaw(c,side*11,14)
  c.restore()
}

// The pose follows the perch. A sill, a lily pad and a wave can't all
// support a cat the same way. Keep the eyes close to the puzzle target.
const sitting = new Set('CO DE FL IA KS KY MD MN MO MS MT NE NH OR SD TX UT VA WV WY'.split(' '))
const swimming = new Set('AK HI ID MA'.split(' '))
const sills = {
  AL:[16,14,'#883b20'],CA:[17,27,'#eee0af'],IL:[18,22,'#173646'],
  LA:[24,23,'#44213b'],ME:[22,27,'#ac4837'],NJ:[20,20,'#b13f36'],
  NM:[20,23,'#643841'],NY:[18,27,'#dc8e28'],OK:[20,22,'#743034'],
  PA:[21,21,'#673132'],VT:[24,30,'#ca3430'],WA:[18,21,'#1b484b']
}

function perch(c,piece,ab) {
  const dark='#111b2a',fur='#69616a',cream='#ffe9bf'
  c.save()
  c.translate(piece.x,piece.y)
  if(piece.x>400)c.scale(-1,1)
  if(sitting.has(ab)){
    const floor=({CO:24,IA:16,KS:26,MO:20,MS:21,TX:17,WY:30})[ab] ?? 22
    if(ab==='MS'||ab==='MN'){
      oval(c,'#0b242f',0,floor+5,35,6)
      oval(c,'#318977',0,floor+2,33,6)
      path(c,'M-30 23 Q-27 17 1 17 L12 23Z','#98c469')
    }
    oval(c,'#10162685',0,floor+1,19,3.6)
    c.save()
    c.translate(0,floor-22)
    const flip=ab==='IA'||ab==='WY'||ab==='NE'
    path(c,flip?'M-7 17 Q-27 23 -25 7 Q-25 -1 -32 1':'M-9 17 C-30 25 -36 12 -26 10 C-22 9 -22 13 -24 14',null,dark,5)
    path(c,'M-10 0 Q-21 12 -13 20 Q-3 23 12 21 Q18 16 9 1Z',fur,dark,1.6)
    shape(c,cream,[-8,6,6,5,-2,15])
    line(c,dark,2,[2,13,1,21])
    littlePaw(c,7,21,.8)
    littlePaw(c,-6,21,.8)
    line(c,dark,1.5,[-16,11,-10,13,-16,14])
    if(['CO','WY','MT','WV','VA'].includes(ab)){
      path(c,'M-10 6 Q-16 3 -29 7 L-23 9 L-29 13 Q-22 9 -10 9Z','#e84824')
      line(c,'#ff7951',2,[-10,6,-3,8,9,6])
    }
    c.translate(0,-7)
    c.scale(.83,.83)
    c.rotate(flip?-.15:.107)
    fig(c,0,0,1,false)
    c.restore()
  }else if(swimming.has(ab)){
    // A little skiff cut from a scrap of mail.
    oval(c,'#10405b',0,16,28,4)
    line(c,cream,1.8,[-33,15,28,15])
    shape(c,'#9f3130',[-26,6,28,6,12,18,-12,18])
    fig(c,0,-3,1,false)
    shape(c,'#e45234',[-26,5,4,17,28,6,12,18,-13,18])
    shape(c,cream,[-25,5,-2,12,-14,18])
    shape(c,'#ffb83f',[-2,12,26,6,13,18])
    line(c,'#2b334b',1,[-26,5,-13,18,13,18,28,6])
    line(c,'#8dcfc1',1.8,[-15,21,23,21])
  }else{
    const ledge=sills[ab]
    const y=ledge ? ledge[0] : 16
    if(ledge){
      rect(c,ledge[2],-ledge[1],y-1,ledge[1]*2,4)
      line(c,'#ffce88',1.2,[-ledge[1],y-1,ledge[1],y-1])
    }
    if(ab==='WI'||ab==='ND')oval(c,dark,1,14,14,10)
    c.translate(0,y-16)
    if(ab==='MI'||ab==='WI'||ab==='GA'||ab==='NC')c.rotate(-.13)
    fig(c,0,0)
  }
  c.restore()
}

export function stamp(c,piece,title,ab,ribbon,print=true) {
  c.save()
  try {
    paperEdge(c)
    engraving(c,title,ab,ribbon)
    c.save()
    try {
      c.translate(50,50)
      c.beginPath()
      c.rect(0,0,800,570)
      c.clip()
      piece.draw(c)
      if(!piece.printed)perch(c,piece,ab)
    } finally { c.restore() }
    if(print)paperNoise(c,23000)
  } finally { c.restore() }
}
