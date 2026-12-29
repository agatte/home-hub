import { button, node, say, save, symbol } from '../post/controls.js'
import { calendar, channels, details, miles } from '../post/directory.js'
import { route } from './country.js'
import { homeTicket } from './ticket.js'

// The samples tell a short story. A personal letter never pretends its
// sender was on the player's actual trip. No story text enters the card.
const home = [
  ['Bea', 'Found a letter in the lining of the pilot’s cap. No name. Just “To the one who keeps my place.” Would you try the coast?'],
  ['A bridge painter', 'We asked all the way to the top of the north tower. One gull recognized the handwriting. He pointed east.'],
  ['The night porter', 'The day you came through here I kept a place for you by the stove. But this envelope has whiskers stuck in the gum. Try the train.'],
  ['The conductor', 'That cat’s been up and down my train all winter. Whenever I ask for his ticket he shows me a picture of a lighthouse.'],
  ['June', 'I held the envelope up to the lamp. There’s a little red chair inside. Nell has one exactly like it.'],
  ['Nell', 'It’s for you, Captain. Fig put his ticket home in the envelope so you could have the window seat. He’s quite happy on your lap.']
]
const replies = {
  air:'They put a red scarf on the windsock so you’d know which end of the field to land at.',
  station:'Arthur read the weather twice. The second time round he remembered to wish you a good flight.',
  water:'The dockmaster has filled your canteen. There’s a tiny one for Fig in the side pocket.',
  orbit:'The station went by with all the windows dark. Fig waved to the crew anyway.',
  rail:'The spoons at the station café began tapping in their saucers just before your letter arrived.',
  sun:'I put your letter in the drawer with the buttons. Now the cracks in the wood are full of green light.'
}

export const answer=r=>(r.choices[0]?'Owl':'Whale')+' & '+(r.choices[1]?'meteors':'lanterns')

export function letterFrom(card,r,i,sample,addressed=false) {
  if(addressed){
    const gift=r.choices[0]?'The owl gave us a feather.':'The whale sent up a little salt spray.'
    const sky=r.choices[1]?'A shooting star lit the address just long enough to read it.':
      'Three lanterns came on in your street. We followed them in.'
    return ['Bea, aboard the Starling',gift+' '+sky]
  }
  if(sample)return home[i]
  const line=r.choices[0]?'The librarian has pressed a feather between the pages.':'There is a little salt on the paper.'
  const sight=r.choices[1]?'We counted shooting stars till we ran out of fingers.':'I hung the last lantern over your chair.'
  return ['Nell at Gannet Light',replies[card.kind]+' '+(r.letter.seed%2?line:sight)]
}

const lesson=[
  ['1. Pick up four letters', 'Tap a sun or moon as it comes by, or choose the matching height below. On two of the pickups, both heights work. The first choice calls a visitor and the second lights the sky. Fig waits if you need time.'],
  ['2. Work the hook', 'With Line on Auto, Fig chooses a short line for the sun and a long one for the moon. For a challenge, take over the line. Tap Line to cycle through Short, Long and Auto.'],
  ['3. Bend the wind', 'Drag the two brass knots up or down. Thread the line through all three stars, then press Send. Ask Fig for a hand any time.'],
  ['At your own pace', 'Still turns lets you play with the picture paused. Tap the lit height to take the letter. Ride with Fig flies from your chosen stop to the end. Take back the controls whenever you like.'],
  ['Keyboard', 'Press 1, 2 or 3 to steer, L to change line, or use Tab and Enter. With the wind, select the left or right knot with the arrow keys, then press Up or Down. Hold Shift for smaller steps. Press Enter on Send when ready.'],
  ['Your own route', 'Back at the Listening Post, make a postcard and choose Fly this card. Pin more postcards and choose Fly route in your book. Your signals shape the wind and choose the order of the letters. Flights last until you leave the airship. Your book stays as it was.']
]
export function lessons(insert) {
  for(const [topic,copy] of lesson)insert.append(node('h3',topic),node('p',copy))
}

function reading(index,card,insert) {
  const {title,line,note}=details(index,card)
  insert.append(node('h3',channels[card.kind].label+' · '+title),
    node('p',line),node('p',note,'st-small'))
}

export function flightPlan(insert,chart,book,go) {
  const {index,cards,places,i,sample,delivered}=book
  const map=node('canvas')
  map.width=1200
  map.height=720
  map.setAttribute('aria-label','Illustrated flight path. All stops listed below.')
  const c=map.getContext('2d')
  if(c){
    c.scale(.6,.6)
    chart.paint(c,book.from?[book.from,places[i]]:places,places[i],{pulseOn:false,small:true})
    insert.append(map)
  }
  const place=places[i]
  const distance=miles(route(book.from??places[Math.max(0,i-1)],place).km)
  if(book.from)insert.append(node('p',book.from.label+'  →  '+place.label))
  insert.append(node('p',(sample?'Sample mail':'Your mail')+' · '+delivered.size+' of '+places.length+' delivered'+(distance?' · '+distance.toLocaleString('en-US')+' mi on this leg':''),'st-small'))
  const list=node('div')
  list.id='st-stops'
  for(const [n,p] of places.entries()){
    const b=button((n+1)+'  '+p.label,()=>go(n))
    b.prepend(symbol(cards[n].kind))
    if(i===n)b.setAttribute('aria-current','step')
    const status=delivered.get(n)
    b.append(node('span',status?answer(status)+' ✓':calendar(cards[n].date)||channels[cards[n].kind].title))
    list.append(b)
  }
  insert.append(list)
  const at=list.children[i]
  if(at instanceof HTMLElement)list.scrollTop=at.offsetTop-list.clientHeight/2
  insert.append(node('p','Choose a stop to start or replay it. An unfinished pickup will start over. Your flight log lasts until you leave.','st-small'))
  if(book.from)insert.append(node('p','Postcard from '+book.from.label))
  reading(index,cards[i],insert)
  insert.append(node('p','The painted landscape borrows shapes from the places along the arc between stops. A postcard date sets the moon. Readings keep their own dates. This is a story flight.','st-small'))
}

// The save is an illustration without a name or embedded book. The landmarks
// themselves may be recognizable. Only an explicit button can save the PNG.
export function reply(insert,book,r,saveSky,replay) {
  const {index,cards,places,i,sample}=book
  const card=cards[i]
  const [author,note]=letterFrom(card,r,i,sample,!!book.from)
  insert.append(node('p',places[i].label+(card.date?' · '+calendar(card.date):'')+(sample?' · Sample trip':''),'st-small'))
  insert.append(node('blockquote',note),node('p','— '+author,'st-sender'))
  const bag=r.inStride===1?' letter':' letters'
  const score=r.inStride?r.inStride+bag+' caught in stride. ':''
  insert.append(node('h3',answer(r)),node('p',score+'Four delivered'+(r.assisted?' with Fig’s help.':'.')))
  if(book.from)insert.append(node('p','Postcard from '+book.from.label))
  reading(index,card,insert)
  insert.append(node('p','Save the illustration without place names, dates or a book code. Landmarks may still give a place away.','st-small'))
  const actions=node('div')
  actions.className='st-panel'
  actions.append(download('Save sky',saveSky,'The Starling','sky'),button('Fly again',replay))
  insert.append(actions)
}

function download(label,make,name,what) {
  const picture=button(label,()=>{
    if(picture.disabled)return
    picture.disabled=true
    function result(blob) {
      picture.disabled=false
      // The log rebuilds its controls whenever its contents change. A
      // dismissed or replaced panel can't deliver a late download.
      if(!picture.isConnected||!picture.closest('dialog[open]'))return
      if(!blob){say('st-message','Couldn’t make the picture. Try another browser.');return}
      try{
        save(blob,'Night Mail - '+name+'.png')
        say('st-message','Check Downloads for your '+what+'.')
      }catch{say('st-message','Couldn’t save the picture here.')}
    }
    try{make().toBlob(result,'image/png')}
    catch{result(null)}
  },'st-brass')
  return picture
}

export function returnTicket(insert,book,log) {
  const {cards,places,sample}=book
  const n=cards.length
  const note=sample?home[home.length-1][1]:
    'Your letters are safe. I’ve left a ticket in the pocket of your coat. You and Fig can share the window seat.'
  const art=node('canvas')
  art.width=2400
  art.height=1000
  art.setAttribute('role','img')
  art.setAttribute('aria-label','Fig in his brass goggles on a ticket for The Starling. Window seat to Home.')
  const c=art.getContext('2d')
  if(c){
    c.scale(2,2)
    homeTicket(c)
    insert.append(art)
  }
  insert.append(node('blockquote',note),node('p','— Nell','st-sender'))
  const bar=node('div',undefined,'st-panel')
  if(c)bar.append(download('Save ticket',()=>art,'Window seat','ticket'))
  bar.append(button('Flight log',log))
  insert.append(bar,node('p',n+' of '+n+' delivered · '+(n*4).toLocaleString('en-US')+' letters · '+places[n-1].label,'st-small'))
}

export function logBook(insert,book) {
  const {cards,places,sample,delivered}=book
  const log=node('div',undefined,'st-letters')
  log.append(node('h3','Letters received'))
  for(const [i,p] of places.entries()) {
    const r=delivered.get(i)
    if(!r)continue
    const [author,note]=letterFrom(cards[i],r,i,sample,!!book.from)
    const row=node('details')
    row.append(node('summary',p.label+' · '+author),node('p',note))
    log.append(row)
  }
  insert.append(log)
}
