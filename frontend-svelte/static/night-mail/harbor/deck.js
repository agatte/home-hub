import { control, el, node } from '../post/controls.js'
import { channels, details } from '../post/directory.js'
import { symbols } from './cargo.js'
import { docks, nameOf, stops, weigh } from './shipment.js'
import { replies } from './shift.js'

export const part=name=>el('wh-'+name)
export const key=name=>control('wh-'+name)
export const write=(name,value)=>{part(name).textContent=value}

function icon(k) {
  const ns='http://www.w3.org/2000/svg'
  const svg=document.createElementNS(ns,'svg')
  const path=document.createElementNS(ns,'path')
  path.setAttribute('d',symbols[k])
  svg.setAttribute('viewBox','-20 -20 40 40')
  svg.setAttribute('aria-hidden','true')
  svg.append(path)
  return svg
}

function destination(k) {
  const b=node('button')
  b.type='button'
  b.dataset.port=k
  b.setAttribute('aria-label',nameOf(k))
  return b
}

export function buildIndex() {
  const sites=part('sites'),route=part('route')
  for(const k of stops) {
    const b=destination(k)
    b.id='wh-to-'+k
    sites.append(b)
    const link=destination(k)
    const label=node('span')
    label.append(node('strong',nameOf(k)),docks[k][1])
    link.removeAttribute('aria-label')
    link.append(icon(k),label)
    route.append(link)
  }
  // A free destination, independent of the six parcel seals.
  const moon=node('button')
  moon.id='wh-to-sky'
  moon.title='Same Sky'
  moon.setAttribute('aria-label','Same Sky')
  // Where the sun sets behind the railway, the carriage is in front.
  sites.prepend(moon)
}

export function fillSlip(index,load,record,sent,available) {
  write('about',load.own?'Card '+(load.pos+1)+' of '+load.count+' from your travel book.':'A sample letter. Your travel book stays separate.')
  write('place',load.label)
  const info=details(index,record)
  write('reading',channels[record.kind].label+' · '+info.title)
  write('detail',info.line)
  const five=part('five')
  five.replaceChildren()
  five.setAttribute('role','img')
  five.setAttribute('aria-label','Signal heights from zero to four. '+load.lights.split('').join(', '))
  for(const value of load.lights){
    const mark=node('i')
    mark.style.marginBottom=(7+Number(value)*12)+'px'
    five.append(mark)
  }
  part('pick').hidden=!available||sent
  write('choose',load.own?'Use samples':'Use my book')
  key('skip').hidden=!load.own||load.count<2
}

const side=b=>b.side<0?'left':'right'
function tag(bag) {
  return bag.weight+(bag.address?' for '+nameOf(bag.address):'')
}

function labelParcels(bags,highlight) {
  const row=part('bags')
  const fresh=row.childElementCount!==bags.length
  if(fresh)row.replaceChildren()
  for(const [i,bag] of bags.entries()) {
    const dir=side(bag), other=dir==='left'?'right':'left'
    const parcel=fresh?node('button'):row.children[i]
    const num=node('b',bag.weight)
    if(bag.address)num.append(icon(bag.address))
    parcel.setAttribute('aria-label',tag(bag)+', on the '+dir+'. Move '+other)
    parcel.setAttribute('title',tag(bag)+' · move '+other)
    parcel.classList.toggle('wh-hint',i===highlight)
    parcel.replaceChildren(num,node('span',dir==='left'?'← Left':'Right →'))
    if(fresh) {
      parcel.setAttribute('data-bag',String(i))
      row.append(parcel)
    }
  }
}

function deliveries(seals) {
  const sent=part('mail')
  sent.replaceChildren()
  for(const {key:k} of seals) {
    const b=destination(k)
    b.title='Visit '+nameOf(k)
    b.append(icon(k))
    sent.append(b)
  }
  for(let n=seals.length;n<stops.length;n++)sent.append(node('i'))
}

export function labelShift(shift,load,clue=-1) {
  const {sent,bags,seals}=shift
  const {left,right,address}=weigh(bags)
  const newest=seals.at(-1)
  const final=seals.length===stops.length
  const label=key('slip').querySelector('span')
  if(label)label.textContent=(load.own?'Book':'Sample')+' · '+load.label
  key('slip').title='Choose the mail · '+load.label
  write('round',(sent?'Sent ':'Load ')+(seals.length+Number(!sent))+' / '+stops.length)
  for(const k of ['work','hint','help','ring'])part(k).hidden=sent
  for(const k of ['mail','next','replay'])part(k).hidden=!sent
  key('visit').hidden=!sent||final
  key('print').hidden=!final
  if(sent){
    deliveries(seals)
    write('heading',final?'The Lantern Run':nameOf(newest.key))
    write('message',replies(shift)+(final?' Your print shows all six stamps in order.':''))
    write('next',final?'New run':'Next load')
    key('visit').setAttribute('aria-label','Visit '+nameOf(newest.key))
    return
  }
  labelParcels(bags,clue)
  write('heading','One More Passenger')
  write('left','Left '+left)
  write('right','Right '+right)
  part('work').classList.toggle('ready',!!address)
  part('scale').style.transform='rotate('+Math.sign(right-left)*Math.min(13,Math.abs(right-left)*2.5)+'deg)'
  key('hint').hidden=!!address
  key('ring').disabled=!address
  const hint=bags[clue]
  write('message',address
    ? 'Fig takes the '+(left<right?'left':'right')+' side. Ring for '+nameOf(address)+'.'
    : hint?'Move '+tag(hint)+' from the '+side(hint)+' to the '+(side(hint)==='left'?'right':'left')+'.'
    : 'Tap a parcel to move it. Leave one side lighter by 1 for Fig.')
}
