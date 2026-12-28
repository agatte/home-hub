import { control, el, say, symbol } from '../post/controls.js'
import { channels, details } from '../post/directory.js'
import { answer, letterFrom } from './letters.js'
import { aligned, heights, lit, options, post, stopAt, thread, stars } from './mail.js'

const parts=['cover','jib','crew','wind','finish']
const same=(id,s)=>{if(el(id).textContent!==s)say(id,s)}
const pressed=(button,active)=>button.setAttribute('aria-pressed',String(active))
export function panelFor(r){
  if(r.stage==='cover')return 'cover'
  if(r.auto)return 'crew'
  if(r.stage==='approach'||r.stage==='exchange')return 'jib'
  if(r.stage==='arrival')return 'finish'
  return 'wind'
}

function describe(r,book,still) {
  const {i,places,cards,sample}=book
  const card=cards[i],p=places[i]
  const where=p.label
  const n=i+1
  const total=places.length
  const leg=(sample?'Sample flight':'Your flight')+'  ·  '+n+' / '+total
  if(r.stage==='cover') {
    if(book.from)return ['A Letter Home  ·  '+(sample?'Sample flight':'Airmail'),
      book.from.label+'  →  '+where]
    const other=total>1?'First delivery':'Destination'
    return [leg+'  ·  '+channels[card.kind].title,
      (i===0?other:'Next delivery')+' in '+where+'.']
  }
  if(r.stage==='wind'){
    const count=lit(r).filter(Boolean).length
    return [where+'  ·  '+count+' / 3 stars',count===3?'All three stars are lit. Send your letter.':
      r.auto?'Fig bends the wind around the stars.':'Drag both knots up or down to catch the three stars.']
  }
  if(r.stage==='send')return [where+'  ·  3 / 3 stars','Special delivery for the night porter.']
  if(r.stage==='arrival'){
    const header=where+'  ·  '+answer(r)
    if(r.auto)return [header,letterFrom(card,r,i,sample,!!book.from)[1]]
    if(book.from)return [header,'Bea slipped a note under the string.']
    return [header,sample?['A letter in a pilot’s cap.','A gull with a good memory.','There are whiskers in the gum.','A most unusual ticket.','A red chair in an envelope.','For the one who keeps my place.'][i]:'The night porter has a reply for you.']
  }
  const catching=r.stage==='exchange'
  const j=catching?r.mail.length-1:r.mail.length
  const heading=where+'  ·  Letter '+(j+1)+' of 4'
  if(catching)return [heading,'A clean catch.']
  const marked=options(r).filter(o=>o!==null)
  if(r.auto)return [heading,'Fig has the helm.']
  if(aligned(r)){
    const choice=marked.find(o=>o.h===r.height)
    return [heading,still?'Tap '+heights[r.height]+' to take the letter.':((choice?.name||'Hook')+' lined up.')]
  }
  if(r.manual&&r.selected) {
    const slack=post(r)-r.height
    if(slack===0||slack===1)return [heading,slack?'Let out the long line for the moon.':'Use the short line for the sun.']
  }
  if(marked.length===2)return [heading,'Sun for '+marked[1].name.toLowerCase()+', moon for '+marked[0].name.toLowerCase()+'. Choose one.']
  return [heading,(r.waiting?'Fig can wait. ':'')+'Tap '+marked[0].height+' to meet the '+marked[0].seal.toLowerCase()+'.']
}

function deck(r,still) {
  if(r.stage==='approach'){
    const list=options(r)
    const passing=String(!still&&r.elapsed>stopAt)
    for(const [i,h] of heights.entries()){
      const b=control('st-h'+i), mark=list[i]
      const tag=mark?(mark.slack?'☾ ':'☀ ')+mark.name:'—'
      const label=b.querySelector('span')
      if(label&&label.textContent!==tag)label.textContent=tag
      b.classList.toggle('st-lit',!!mark)
      b.setAttribute('aria-label',h+(mark?', '+[...new Set([mark.seal,mark.name])].join(', '):''))
      b.setAttribute('aria-disabled',passing)
      pressed(b,i===r.height&&r.selected)
    }
    const line=control('st-line')
    line.setAttribute('aria-disabled',passing)
    same('st-line','Line · '+(r.manual?r.winch?'Long':'Short':'Auto'))
    line.title='Tap for '+(r.manual?r.winch?'Auto':'Long':'Short')
  }else if(r.stage==='exchange'){
    for(const id of ['st-line','st-h0','st-h1','st-h2'])control(id).setAttribute('aria-disabled','true')
  }else if(r.stage==='wind'||r.stage==='send'){
    const ok=lit(r).every(Boolean)
    const lock=r.stage==='send'
    const focused=document.activeElement
    control('st-send').disabled=!ok||lock
    control('st-guide').disabled=ok||lock
    for(const [i,name] of ['left','right'].entries()){
      const v=r.gust[i]
      const up=control('st-'+name+'-up')
      const down=control('st-'+name+'-down')
      up.disabled=lock||v<=112
      down.disabled=lock||v>=690
      up.parentElement?.classList.toggle('st-current',i===r.handle)
      up.parentElement?.setAttribute('aria-label',name+' wind, '+(
        ok||Math.abs(v-r.letter.goal[i])<=28?'in place':v>r.letter.goal[i]?'raise':'lower'))
    }
    // Disabling the focused button returns focus to the page in Chromium.
    // Keep the next arrow press inside the puzzle without triggering the
    // opposite action when someone holds Enter.
    if(!lock&&focused&&el('st-wind').contains(focused)){
      const group=control(r.handle?'st-right-up':'st-left-up').parentElement
      if(group&&(focused.matches(':disabled')||focused.closest('.st-wave')&&!group.contains(focused))){
        group.tabIndex=-1
        group.focus({preventScroll:true})
      }
    }
  }
}

// On taller phones the spare room above and below the flight holds a
// receiver and four gradually stamped letters. All readings are on the card.
export function signal(index,card,addressed=false) {
  const {title}=details(index,card)
  say('st-reading',title)
  const channel=el('st-channel')
  channel.replaceChildren(symbol(card.kind),(addressed?'Departure · ':'')+channels[card.kind].label)
}

export function instruments(r,book,still,old) {
  const panel=panelFor(r)
  const {i,cards}=book
  const [heading,words]=describe(r,book,still)
  same('st-station',heading)
  same('st-note',words)
  same('st-next',book.from&&r.stage==='arrival'?'Stamp my letter':book.delivered.size===cards.length?'Your ticket':i<cards.length-1?'Next stop':'Flight log')
  const bag=el('st-bag')
  for(const [i,seal] of Array.from(bag.children).entries()){
    const mail=r.mail[i]
    const style=!mail?'':mail.winch?'st-blue':'st-gold'
    if(seal.className!==style)seal.className=style
  }
  const moved=old!==panel
  const cover=r.stage==='cover'
  const list=el('st-levels')
  if(moved)for(const id of parts)el('st-'+id).hidden=panel!==id
  el('st-title').hidden=!cover
  el('st-page').classList.toggle('st-front',cover)
  const scene=el('st-air')
  const wind=r.stage==='wind'
  scene.classList.toggle('st-pull',!r.auto&&wind)
  scene.classList.toggle('st-aim',!r.auto&&r.stage==='approach')
  const count=wind?stars.map((u,k)=>lit(r)[k]?'lit':thread(u,r.gust)>thread(u,r.letter.goal)?'above':'below').join(', '):''
  const location=book.from&&r.stage!=='arrival'?'bound for ':'above '
  scene.setAttribute('aria-label','The Starling '+location+book.places[i].label+'. '+(wind?'Stars from left to right, '+count+'.':r.stage==='arrival'?answer(r)+'.':words))
  pressed(control('st-motion'),still)
  control('st-motion').title=still?'Let the picture move':'Pause the picture and play a turn at a time'
  el('st-ride').hidden=still
  list.setAttribute('aria-busy',String(r.stage==='exchange'))
  if(!r.auto)deck(r,still)
  if(moved&&old){
    const id=panel==='jib'?'h0':panel==='finish'?'reply':panel==='crew'?'helm':panel==='wind'?'left-up':'begin'
    control('st-'+id).focus({preventScroll:true})
  }
  return panel
}
