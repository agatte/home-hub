import { button, node } from '../post/controls.js'
import { plate } from '../album/press.js'
import { editions } from '../album/registers.js'

// After delivery, underline the letters that carried the hidden address.
// Return positions in the original text so marks never change its wording.
export function emphasis(number,text,town) {
  if(number===5)return [...text.matchAll(/\b[A-Za-z]/g)].map(m=>m.index)
  if(number!==2)return []
  const tokens=[...text.matchAll(/[a-z]/gi)]
  const letters=tokens.map(m=>m[0]).join('').toLowerCase()
  const name=town.split(',')[0].toLowerCase()
  const i=letters.indexOf(name)
  return i<0?[]:tokens.slice(i,i+name.length).map(m=>m.index)
}

export function underline(paragraph,number,letter) {
  let start=0
  const points=emphasis(number,letter.body,letter.town)
  if(!points.length)return
  paragraph.replaceChildren()
  for(const p of points) {
    paragraph.append(letter.body.slice(start,p),node('mark',letter.body[p]))
    start=p+1
  }
  paragraph.append(letter.body.slice(start))
}

function postage(index,from) {
  const ticket=node('div','','sc-issue')
  ticket.setAttribute('aria-hidden','true')
  const code=from.slice(-2)
  if(from!=='Postmark lost'){
    try {
      const print=editions(index,[]).all.find(p=>p.ab===code)
      const stamp=plate(print,.4)
      ticket.append(stamp,node('span','✦'))
      return ticket
    }catch{/* A decorative stamp is optional. */}
  }
  ticket.append(node('b',from==='Postmark lost'?'?':code))
  return ticket
}

export function note(index,paper,l) {
  const p=node('p',l.body)
  const heading=node('div','', 'sc-heading')
  heading.append(node('small',l.from==='Postmark lost'?l.from:'From '+l.from),node('i',l.to+','))
  paper.replaceChildren(postage(index,l.from),heading,p,node('i','— '+l.by,'sc-end'))
  return p
}

export function receipt(paper,run,finished) {
  const title=run.bundle.reply.title
  const start=run.bundle.letters[run.bundle.reply.index]
  const seal=node('strong',title[0],'sc-seal')
  seal.setAttribute('aria-hidden','true')
  paper.replaceChildren(seal,node('small',finished?'All nine mailbags · 63 letters':'All six delivered · Reply traced'),
    node('h3',title),
    node('p',start.to+' wrote back to '+start.by+' from '+start.town+'.'),
    node('p',finished?'There’s one more envelope under the cat.':'“'+run.returning.body+'”','sc-quote'))
}

export function fileCard(run) {
  const group=node('div','','sc-ledger')
  if(!run.filed.length)group.append(node('p','The ledger is empty. Each letter you sort will stay here to read again.'))
  for(const id of run.filed) {
    const l=run.bundle.letters[id]
    const entry=node('section')
    const copy=node('p',l.body)
    underline(copy,run.number,l)
    entry.append(node('h4',l.to+' in '+l.town),node('small','From '+l.by+' · '+l.from),copy)
    group.append(entry)
  }
  if(run.done){
    const answer=node('section')
    const l=run.returning
    answer.append(node('h4',l.title),node('small','Reply from '+l.by+' to '+l.to),node('p',l.body))
    group.append(answer)
  }
  return group
}

export function rack(run,choose) {
  return run.slots.map((id,n)=>{
    const town=run.bundle.letters[id].town
    const full=run.pile.length>0&&run.filed.includes(id)
    const slot=button('',()=>choose(id,slot),'sc-slot')
    slot.setAttribute('aria-label',(run.done?'Tune a letter to ':full?'Delivered to ':run.pile.length?'Send to ':'Reply from ')+town)
    slot.disabled=full
    const opening=node('span','','sc-mouth')
    opening.append(node('span','', 'sc-edge'))
    const label=node('span','','sc-name')
    // Keep punctuation attached to the name at narrow widths.
    const words=node('span',town,town.split(/[ ,]/).some(w=>w.length>=10)?'sc-long':'')
    label.append(words)
    const pin=node('b',full?'✓':run.done?'✦':'ABCDEF'[n])
    pin.setAttribute('aria-hidden','true')
    label.prepend(pin)
    slot.append(opening,label)
    return slot
  })
}

export function manifest(sorting,visit) {
  const list=node('div','','sc-index')
  for(const bag of sorting.log) {
    const name=bag.bundle.title
    const item=button('',()=>visit(bag.number))
    item.append(node('b',bag.done?bag.bundle.reply.title[0]:'0'+(bag.number+1)),
      node('strong',name),node('small',bag.done?'Sorted':bag.pile.length?bag.filed.length+' / 6':'Reply'))
    if(bag.number===sorting.run)item.setAttribute('aria-current','true')
    list.append(item)
  }
  return list
}
