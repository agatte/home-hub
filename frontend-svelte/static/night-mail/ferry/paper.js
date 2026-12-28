import { honey, paper, rect, star, wash } from '../ink.js'
import { button, el, node, symbol } from '../post/controls.js'
import { calendar, channels } from '../post/directory.js'
import { encounter } from './encounters.js'
import { finds } from './passages.js'
import { positions } from './helm.js'

export const action=(label,fn)=>button(label,fn,'brass')
export const subtle=(label,fn)=>button(label,fn,'soft')
export const text=label=>node('p',label,'note')
export const label=words=>node('p',words,'address')

export function row(...items) {
  const div=node('div','','choices')
  div.append(...items)
  return div
}

export function slip(body,close){
  const leaf=el('leaf'), page=el('leaf-page')
  let dismiss, origin
  function show(title,returnTo,...nodes) {
    if(leaf.hidden)origin=document.activeElement
    dismiss=returnTo
    const h=node('h2',title)
    h.id='leaf-title'
    const x=button('',dismiss,'corner')
    x.setAttribute('aria-label','Close page')
    x.append(symbol('cross'))
    page.replaceChildren(h,x,...nodes)
    leaf.hidden=false
    for(const part of body)part.inert=true
    close(true)
    leaf.scrollTop=0
    page.focus({preventScroll:true})
  }
  function hide(focus=false) {
    if(leaf.hidden)return
    leaf.hidden=true
    for(const part of body)part.inert=false
    page.replaceChildren()
    close(false)
    if(focus && origin instanceof HTMLElement && origin.isConnected)origin.focus({preventScroll:true})
    origin=dismiss=null
  }
  return {show,hide,back(){dismiss?.()}, get open(){return !leaf.hidden}}
}

function map(paint,spec) {
  const m=paper(520,312)
  m.scale(.26,.26)
  paint(m,spec.pair??[spec.place],spec.place,{small:true,pulseOn:false,label:false})
  m.canvas.setAttribute('aria-hidden','true')
  return m.canvas
}

const notes={
  station:'The radio tower blinks a little faster on a higher channel.',
  rail:'Each tap lights a window. A long tap lights the whole carriage.',
  air:'Wind speed sets the pace of the little red plane.',
  orbit:'The higher the pass, the higher the station sails.',
  water:'The wind reading moves the sailboat on the far bank.',
  sun:'The satellite trace shapes the ribbons in the sky.'
}

export function opening(paint,spec,n,count) {
  const side=node('div','','dispatch')
  const strip=node('div','','miniature')
  const message=node('div','','lines')
  let caption, signature, note
  if(spec.kind==='story'){
    caption='Home, KS  ·  Home, WA'
    note=spec.letter
    signature=spec.author
  }else if(spec.kind==='twins'){
    caption=spec.fact
    note='Two places called '+spec.title+' have asked for the same letter today. Will you take one end of the string? Fig has the other.'
    signature='Nell, sorting the morning post'
  }else {
    caption=[channels[spec.record.kind].label,calendar(spec.date)].filter(Boolean).join(' · ')
    if(count>1)caption=(n+1)+' / '+count+' · '+caption
    note=spec.fact
    const r=spec.record
    signature=(r.kind==='air' || r.kind==='water') && r.speed==null
      ? 'No wind reading. We’ll lend you a breeze.' : notes[r.kind]
  }
  strip.append(map(paint,spec),label(caption))
  message.append(text(note),node('p',signature,'signature'))
  side.append(strip,message)
  return side
}

export function reply(spec) {
  const p=node('div','','lines')
  p.append(text(spec.receipt),node('p',spec.signed,'signature'))
  return p
}

export function stamp(kind,seen) {
  const c=paper(424,233)
  rect(c,wash(c,0,233,'#0f253f','#456e80','#142b49'),0,0,424,233)
  for(let i=0;i<54;i++)star(c,i*123%424,i*63%184,i%4+.4,honey)
  c.translate(212,168)
  if(seen) {
    c.scale(.51,.51)
    encounter(c,kind,.64,3.6)
  }else{
    c.fillStyle='#ffedc8'
    c.font='italic 112px Georgia,serif'
    c.textAlign='center'
    c.fillText('?',0,-20)
  }
  c.canvas.setAttribute('aria-hidden','true')
  return c.canvas
}

export function fieldGuide(kind,seen,eligible,choose) {
  const item=button('',choose,'specimen')
  const words=node('span')
  words.append(node('b',finds[kind].name),node('span',finds[kind].how))
  const status=eligible ? 'Try this path' : 'Different crossing needed'
  item.append(stamp(kind,seen),words,node('small',(seen?'Found · ':'')+status))
  item.disabled=!eligible
  return item
}

export function diagram(play,choice) {
  const h=choice.at
  const board=node('div','','diagram')
  board.setAttribute('role','img')
  board.setAttribute('aria-label','Light '+(h+1)+'. '+positions(choice.boats))
  for(const [i,n] of [choice.boats[0],Number(play.pattern[h]),choice.boats[1]].entries()) {
    const pin=node('i')
    pin.style.gridColumn=String(i+1)
    pin.style.gridRow=String((i===1?n:n*2)+1)
    if(i===1)pin.append(symbol('mail'))
    board.append(pin)
  }
  return board
}
