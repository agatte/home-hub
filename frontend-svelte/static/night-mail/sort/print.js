import { line, oval, paper, rect, star, wash } from '../ink.js'
import { plate, courier } from '../album/press.js'
import { editions } from '../album/registers.js'
import { width, height } from '../home/art.js'
import { readerBook } from '../home/pocket.js'
import { newBag } from './mail.js'

const ink='#102b42', milk='#fff0cc', teal='#0c615b', berry='#992a28', ochre='#a5643c'
const letters='ABCDEF'

function page(dark) {
  const c=paper(width,height,2)
  rect(c,'white',0,0,width,height)
  rect(c,dark?ink:'#fff7e4',28,29,width-56,height-58)
  const accent=dark?'#f5c782':ochre
  for(const d of [33,38]){
    c.lineWidth=d===33?2:.85
    c.strokeStyle=accent
    c.strokeRect(d,d,width-d*2,height-d*2)
  }
  for(const x of [38,width-38])for(const y of [38,height-38]){
    oval(c,dark?ink:'#fff7e4',x,y,6)
    star(c,x,y,9,accent)
  }
  return c
}
function words(c,text,x,y,size,fill=ink,style='',align='center',w=285) {
  c.fillStyle=fill
  c.textAlign=align
  c.font=style+' '+size+'px Georgia, serif'
  c.fillText(text,x,y,w)
}

function wrap(c,text,size,w) {
  c.font=size+'px Georgia, serif'
  const lines=['']
  for(const word of text.split(' ')){
    const i=lines.length-1
    const next=(lines[i]+' '+word).trim()
    if(c.measureText(next).width>w)lines.push(word)
    else lines[i]=next
  }
  return lines
}

export function destination(run,i) {
  return letters[run.slots.indexOf(i)]
}

export function key(run) {
  return [...run.pile,run.bundle.reply.index].map((k,n)=>(n+2)+destination(run,k)).join(' · ')
}

function cover(c,run) {
  const {title,prompt,letters:post}=run.bundle
  const gold='#ffcf84'
  words(c,'N I G H T   M A I L     /     0'+(run.number+1),198,69,15,gold,'bold')
  words(c,'The Sorting Car',198,107,37,milk,'italic bold')
  c.save()
  c.translate(107,106)
  c.scale(.91,.87)
  courier(c)
  c.restore()
  words(c,title,198,267,28,milk,'bold')
  const copy=wrap(c,prompt,18,287)
  copy.forEach((row,i)=>words(c,row,198,293+21*i,18,milk))
  for(const [i,id] of run.slots.entries()){
    const y=377+i*28
    words(c,letters[i],81,y,19,gold,'bold')
    words(c,post[id].town,105,y,21,milk,'','left',221)
    line(c,'#eac57d54',.82,[68,y+7,328,y+7])
  }
  words(c,'Use each town once. One writes back.',198,555,17,gold,'italic')
}

function body(c,greeting,text,name,y,space) {
  words(c,greeting+',',56,y,24,berry,'italic bold','left')
  let size=23
  while(size>16 && wrap(c,text,size,282).length*size*1.16>space)size--
  const rows=wrap(c,text,size,282)
  rows.forEach((row,i)=>words(c,row,56,y+12+(i+1)*size*1.16,size,ink,'','left'))
  words(c,'— '+name,331,y+space+47,24,teal,'italic','right')
}

function note(c,l,print,i) {
  words(c,'L E T T E R    '+(2+i),198,68,15,teal,'bold')
  c.drawImage(plate(print,.68),116,78,164,142)
  words(c,'From '+l.from,198,246,22,ink,'bold')
  body(c,l.to,l.body,l.by,286,153)
  words(c,'Send to',57,541,19,ink,'italic','left')
  line(c,ochre,1.3,[132,545,334,545])
}

function last(c,run,original) {
  words(c,'8    /    T H E   R E P L Y',198,76,17,berry,'bold')
  for(let i=0;i<10;i++){
    rect(c,teal,243+i*10,92,6,88)
    rect(c,teal,243,92+i*9,96,5)
  }
  rect(c,wash(c,94,180,ink,teal),245,94,92,84)
  c.save()
  c.translate(247,100)
  c.scale(.435,.46)
  courier(c)
  c.restore()
  words(c,'One last puzzle',57,120,22,teal,'bold','left',173)
  words(c,'Which town got the',57,147,19,ink,'italic','left',176)
  words(c,'letter this answers?',57,168,19,ink,'italic','left',176)
  body(c,original.by,run.bundle.reply.body,original.to,204,115)
  words(c,'From town',57,411,19,ink,'italic','left')
  line(c,ochre,1.25,[158,414,336,414])
  for(const [i,t] of ['For','From'].entries()){
    const y=459+35*i
    words(c,t,57,y,18,teal,'italic','left')
    line(c,ochre,1.1,[i?111:92,y+4,336,y+4])
  }
  c.translate(198,543)
  c.rotate(Math.PI)
  words(c,'Key    '+key(run),0,0,16,berry,'bold')
}

// Print from a fresh deal, even mid-shift. The answer strip always
// refers to this booklet’s page order. No game progress is included.
export function booklet(index,number) {
  const run=newBag(number)
  const {title,prompt,letters:post,reply}=run.bundle
  const original=post[reply.index]
  const names=run.slots.map(i=>destination(run,i)+'. '+post[i].town).join('. ')
  const prints=editions(index,[]).all
  const sheets=Array.from({length:8},(_,i)=>page(!i))
  cover(sheets[0],run)
  const paragraphs=['The Sorting Car. '+title+'. '+prompt+' '+names+'. Use each town once. One writes back.']
  for(const [i,j] of run.pile.entries()) {
    const l=post[j]
    const print=prints.find(p=>p.ab===l.from.slice(-2))
    note(sheets[i+1],l,print,i)
    paragraphs.push('From '+l.from+'. '+l.to+', '+l.body+' — '+l.by)
  }
  last(sheets[7],run,original)
  paragraphs.push('Which town got the letter this answers? '+original.by+', '+reply.body+' — '+original.to+'. Key. '+key(run))
  return {pages:sheets.map(c=>c.canvas),paragraphs}
}

export function puzzleBook(index,number,show,note,paused) {
  readerBook({...booklet(index,number),show,note,paused,
    filename:'Night Mail - Sorting Car 0'+(number+1)+'.pdf',
    caption:'One sheet · US Letter. A fresh puzzle with the answers upside down on the back.'})
}
