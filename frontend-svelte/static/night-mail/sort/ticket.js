import { amber, halo, line, oval, paper, random, rect, star, wash } from '../ink.js'
import { button, node, save } from '../post/controls.js'
import { courier } from '../album/press.js'
import { runningExpress } from '../post/running-express.js'
import { landscape } from './country.js'

// A pair of decimal digits per bag. 00–63 are six letter punches.
// 64 includes the return postmark. The last two digits catch typos.
// The number describes puzzle progress only. There is no account or ID.
const digits=n=>String(n).padStart(2,'0')
const check=text=>digits([...text].reduce((v,d)=>(10*v+Number(d))%97,1))

export function serial(log) {
  const rows=log.map(b=>digits(b.done?64:b.filed.reduce((v,id)=>v|(1<<id),0))).join('')
  return (rows+check(rows)).replace(/(.{4})(?=.)/g,'$1 ')
}

export function readTicket(raw) {
  if(typeof raw!=='string'||raw.length>40)return null
  const s=raw.replace(/[ -]/g,'')
  if(!/^[0-9]{20}$/.test(s)||check(s.slice(0,18))!==s.slice(-2))return null
  const rows=Array.from({length:9},(_,i)=>Number(s.slice(2*i,2*i+2)))
  return rows.every(n=>n<=64)?rows:null
}

export function addTicket(log,raw) {
  const rows=readTicket(raw)
  if(!rows)return null
  let added=0
  for(const [i,n] of rows.entries()){
    const bag=log[i]
    if(bag.done)continue
    const held=bag.pile
    bag.pile=[]
    for(const id of held){
      if(n===64||n&(1<<id)){
        bag.filed.push(id)
        added++
      }else bag.pile.push(id)
    }
    if(n===64){bag.done=true;added++}
  }
  return added
}

const navy='#102640', berry='#912929', teal='#104749',cream='#fff1c4'

export function souvenir(log) {
  const c=paper(1000,526,2)
  const full=log.every(b=>b.done)
  const total=log.reduce((n,b)=>n+b.filed.length+Number(b.done),0)
  const ink=(text,x,y,font,color=navy,width=1000)=>{
    c.font=font
    c.fillStyle=color
    c.textAlign='center'
    c.fillText(text,x,y,width)
  }
  rect(c,wash(c,0,526,'#f0ca82','#ffefca','#ffe7b0'),4,4,992,518)
  for(const x of [4,996])for(let i=0;i<18;i++) {
    c.globalCompositeOperation='destination-out'
    oval(c,'#000',x,8+i*30,8.5)
    c.globalCompositeOperation='source-over'
  }
  for(const pos of [19,24]){
    c.strokeStyle=navy
    c.lineWidth=pos===19?3:1
    c.strokeRect(pos,42-pos,1000-2*pos,442+2*pos)
  }
  rect(c,navy,35,34,704,454)
  rect(c,teal,761,34,204,454)
  c.save()
  c.beginPath()
  c.rect(40,39,694,260)
  c.clip()
  c.translate(36,33)
  c.scale(.587,.587)
  landscape(full?8:0,470,1.12)(c,438)
  const r=random(621)
  for(let i=0;i<95;i++){
    const age=i/94
    const x=965-635*age+r(-12,12),y=241-49*(1-Math.exp(-14*age))-24*age
    oval(c,'#ffe0bc40',x,y+9*Math.sin(age*17)+r(-7,7),r(10,29),r(8,23))
  }
  line(c,cream,5,[0,441,1200,441])
  line(c,navy,8,[0,448,1200,448])
  halo(c,1078,367,104,amber,.49)
  c.translate(-376,242)
  c.scale(.706,.706)
  runningExpress(.9)(c,959)
  c.restore()
  c.shadowColor=navy
  c.shadowBlur=8
  ink('N I G H T   M A I L',174,79,'bold 24px Georgia,serif',cream,245)
  ink('The Sorting Car',206,122,'italic bold 42px Georgia,serif',cream,305)
  c.shadowBlur=0
  line(c,cream,1.5,[40,302,733,302])
  line(c,cream,1.5,[40,410,733,410])
  for(const [i,bag] of log.entries()){
    const x=87+74*i+(i>=4?10:0)
    oval(c,cream,x,350,29)
    oval(c,bag.done?berry:navy,x,350,26)
    if(bag.done)ink(bag.bundle.reply.title[0],x,363,'bold 35px Georgia,serif',cream)
    else ink('0'+(i+1),x,358,'bold 22px monospace',cream)
    for(let j=0;j<6;j++)oval(c,bag.filed.includes(j)?'#ffd574':'#567180',x-25+j*10,393,3.55)
  }
  ink(serial(log),385,465,'bold 40px monospace',cream,644)
  ink('POSTAL RAILWAY',864,75,'bold 20px Georgia,serif',cream,180)
  ink('SORTER',864,112,'bold 33px Georgia,serif','#ffcf77',175)
  line(c,cream,1,[777,128,949,128])
  c.save()
  c.translate(771,137)
  c.scale(.92,.92)
  courier(c)
  c.restore()
  ink(total+' / 63',864,322,'bold 34px Georgia,serif',cream)
  ink('D E L I V E R E D',864,353,'bold 16px Georgia,serif',cream,168)
  line(c,cream,1,[777,379,949,379])
  for(const x of [786,942])star(c,x,421,7,'#ffc880')
  ink(full?'All aboard':'Good for',864,420,'italic bold 23px Georgia,serif',cream,126)
  ink(full?'Home, WA':'a return',864,451,'italic 24px Georgia,serif',cream)
  c.setLineDash([3,7])
  line(c,berry,2,[750,10,750,516])
  c.globalCompositeOperation='destination-out'
  for(const y of [4,522])oval(c,'black',750,y,12)
  return c.canvas
}

export function ticket(log,show,message,back,returned) {
  const panel=node('div','','sc-ticket')
  const number=node('input')
  number.readOnly=true
  number.value=serial(log)
  number.autocomplete='off'
  number.onclick=()=>number.select()
  number.setAttribute('aria-label','Current ticket number')
  const tools=node('div','','lh-actions')
  const previous=button('Mailbags',()=>{if(opened())back()})
  tools.append(previous)
  panel.append(node('p','Keep the picture or copy this number. It holds the letters you’ve sorted, with no trip or account details.'))
  let image
  try{
    image=souvenir(log)
    image.setAttribute('role','img')
    image.setAttribute('aria-label','A railway ticket with Fig and '+log.map(b=>b.done?b.bundle.reply.title[0]:digits(b.number+1)).join(', ')+'.')
    panel.append(image)
  }catch{/* A written number works without the illustrated ticket. */}
  panel.append(number,tools)
  const field=node('input')
  field.autocomplete='off'
  field.inputMode='numeric'
  field.maxLength=40
  field.spellcheck=false
  field.placeholder='20 digits'
  const help=node('label','Bring a ticket from another shift')
  help.append(field)
  const apply=()=>{
    if(!opened())return
    const n=addTicket(log,field.value)
    if(n===null)message('That number didn’t match. Check all five groups of digits.')
    else if(!n)message('Every punch on this ticket is already here.')
    else returned(n)
  }
  field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();apply()}}
  panel.append(help,node('p','This adds the punches on that ticket and keeps all your work here.'),button('Add punches',apply))
  const opened=show('My ticket',panel)
  if(image) {
    const copy=image
    const keep=button('Save ticket',()=>{
      if(!opened()||keep.disabled)return
      keep.disabled=true
      panel.setAttribute('aria-busy','true')
      const finish=()=>{
        keep.disabled=false
        panel.removeAttribute('aria-busy')
      }
      const fail=()=>{finish();message('Copy the ticket number instead.')}
      try {
        copy.toBlob(blob=>{
          if(!opened())return
          if(!blob){fail();return}
          try {
            save(blob,'Night Mail - Sorting Car.png')
            message('Keep the original picture. Enter the number under Mailbags → My ticket to continue on another copy.')
            finish()
          }catch{fail()}
        },'image/png')
      }catch{fail()}
    },'main-btn')
    tools.append(keep)
    opened.signal.addEventListener('abort',()=>{copy.width=copy.height=1},{once:true})
  }
}
