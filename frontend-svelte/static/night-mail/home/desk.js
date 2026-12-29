import { encode } from '../post/code.js'
import { button, node } from '../post/controls.js'
import { byJourney, calendar, channels, details, timestamp } from '../post/directory.js'
import { town } from '../same-sky/picker.js'
import { download } from '../album/drawer.js'
import { address } from './postbag.js'
import { radioDesk } from './airmail.js'
import { keepsake } from './press.js'

function item(title,sub,enter) {
  const b=button('',enter,'lh-item')
  b.append(node('strong',title),node('small',sub))
  return b
}

const help=text=>node('p',text)
const tools=(...items)=>{
  const place=node('div','','lh-actions')
  place.append(...items)
  return place
}

export function timetable(show,visit) {
  const list=node('div','','lh-choices')
  for(const [id,name,copy] of [
    ['post','Listening Post','Make a postcard from a signal.'],
    ['receive','Receive mail','Read a letter code or open a radio picture.'],
    ['book','Travel book','Save your progress or open a travel bag.'],
    ['port','Gannet Harbour','Balance the mail on the deck.'],
    ['sail','Two Knocks','Exchange letters across the water.'],
    ['sort','The Sorting Car','Find the towns on six rain-smudged letters.'],
    ['rail','Midnight Local','Send a train through the hills.'],
    ['air','The Starling','Guide an airship through the night.'],
    ['sky','Same Sky','Turn two skies on one clock.'],
    ['watch','Night Watch','Rest at the lighthouse with Fig.'],
    ['album','Stamp album','Find a cat in every state.'],
    ['isles','Lantern Isles','Sail to five sleepy harbours.'],
    ['globe','The Night Globe','Trace a trip. Catch the space station at each stop.']
  ])list.append(item(name,copy,()=>visit(id)))
  show('All journeys',help('Play on your own. Return to A Letter Home from the map in this tab.'),list)
}

// Nothing changes until the final button. Incoming LP1s keep their exact
// source and date. Hand-selected atlas towns send a new, local radio card.
export function chooseAddress(index,cards,letter,show,note,commit) {
  let sender=letter.record, target=letter.plan.pair[1], source=letter.source
  const recorded=byJourney(cards)
  const name=r=>index.get(r.site).label
  function description(r) {
    const {title,line}=details(index,r)
    return [channels[r.kind].title,calendar(r.date),title,line].filter(Boolean).join(' · ')
  }
  const city=p=>town(index,p)
  const book=p=>{
    sender=p
    source='book'
    setup()
  }
  function list() {
    const label=node('label','Postcard to carry')
    const select=node('select')
    for(const [i,r] of recorded.entries()){
      select.append(node('option',(i+1)+'. '+name(r)+' · '+description(r)))
    }
    label.append(select)
    // A native select may clip the distinguishing part of long labels on a phone.
    const reading=help('')
    reading.setAttribute('role','status')
    const describe=()=>{reading.textContent=select.options[select.selectedIndex]?.textContent??''}
    const key=source==='book'?encode(sender):null
    const current=key?recorded.findIndex(r=>encode(r)===key):-1
    if(current>=0)select.selectedIndex=current
    select.onchange=describe
    describe()
    show('Carry a postcard',label,reading,tools(button('Back',setup),
      button('Use card',()=>book(recorded[select.selectedIndex]),'main-btn')))
    select.focus()
  }
  function browse(from) {
    const label=node('label',from?'Start in':'Send to')
    const input=node('input')
    input.type='search'
    input.autocomplete='off'
    input.spellcheck=false
    input.placeholder='Town, state'
    input.maxLength=96
    label.append(input)
    const places=node('div','','lh-results')
    const select=p=>{
      if(from){
        sender=index.tune(city(p).site,'station',source==='book'?'':sender.date)
        source='atlas'
      }else target=city(p)
      setup()
    }
    function find() {
      const results=index.search(input.value)
      places.replaceChildren()
      for(const p of results.slice(0,32)){
        const n=p.region?p.label+' · '+city(p).label:p.label
        places.append(button(n,()=>select(p)))
      }
      if(!results.length)places.append(help('No match. Try just the town or state.'))
      places.scrollTop=0
    }
    input.oninput=find
    input.onkeydown=e=>{
      if(e.key==='ArrowDown'||e.key==='Enter'){
        e.preventDefault()
        places.querySelector('button')?.focus()
      }
    }
    find()
    show(from?'From':'To',label,help('Choose a US town. A state uses its capital.'),places,button('Back',setup))
    input.focus()
  }
  function setup() {
    const from=city(index.get(sender.site))
    const day=node('input')
    day.type='date'
    day.min='1970-01-01'
    day.max='2099-12-31'
    day.autocomplete='off'
    day.value=sender.date
    // Validate before swapping the form for a town picker, too. An unfinished
    // or out-of-range date must never silently become an undated journey.
    const checked=fn=>()=>{
      if(source!=='book'){
        if(!day.validity.valid){
          note('Choose a date from 1970 to 2099 or leave it blank.')
          day.focus()
          return
        }
        sender=index.tune(sender.site,'station',day.value)
        source='atlas'
      }
      fn()
    }
    function finish() {
      try{
        const next=address(index,sender,target,source==='sample'?'atlas':source)
        commit(next)
      }catch(e){note(e instanceof Error?e.message:'Try a different pair.')}
    }
    const label=node('label','Trip date · optional')
    label.append(day)
    const info=source==='book'?'My book · '+description(sender):'New radio postcard'
    const extra=recorded.length?[button('Choose from my book',checked(list))]:[]
    const upper=item(from.label,'From · '+info,checked(()=>browse(true)))
    const lower=item(target.label,'To · Find a station near here',checked(()=>browse(false)))
    const caution=letter.progress||letter.session.last?'Starting over replaces your letter and its stamps. ':''
    show('Address a letter',upper,lower,...extra,
      ...(source==='book'?[]:[label]),
      help('Sky at 03:15 UTC on the trip date or Dec 27, 2026 if undated.'),
      help(caution+'Your travel book stays unchanged.'),
      tools(button('Cancel',()=>commit(null)),button('Start new letter',checked(finish),'main-btn')))
  }
  setup()
}

export function proof(letter,show,note,index,paused) {
  const image=keepsake(letter)
  const label=letter.plan.pair.map(p=>p.label).join(' and ')+' · '+timestamp(letter.plan.time)
  image.setAttribute('role','img')
  image.setAttribute('aria-label','Fig on the radio and his letter. '+label)
  const save=button('Save PNG',()=>{
    if(!current()||save.disabled)return
    pocket.disabled=radio.disabled=save.disabled=true
    try{
      download(image,'A Letter Home',current,message=>{
        note(message)
        pocket.disabled=radio.disabled=save.disabled=false
      })
    }catch{
      note('The print could not be saved here.')
      pocket.disabled=radio.disabled=save.disabled=false
    }
  },'main-btn')
  const radio=button('Radio letter',()=>{
    if(!current()||save.disabled||pocket.disabled)return
    try{radioDesk(letter,index,show,note,()=>proof(letter,show,note,index,paused))}
    catch{note('Couldn’t set up the radio. You can still save the print.')}
  })
  const pocket=button('Read pocket book',async()=>{
    if(!current()||pocket.disabled||save.disabled)return
    radio.disabled=pocket.disabled=save.disabled=true
    note('Binding eight pages…')
    try {
      const {read}=await import('./pocket.js')
      if(current())read(index,letter,show,note,paused)
    }catch {
      if(current())note('The book couldn’t open. You can still save the picture.')
    }finally{
      if(current())radio.disabled=pocket.disabled=save.disabled=false
    }
  })
  const current=show('Return post',image,help('The print and pocket book show '+label+
    ', the three stars and the station. To reopen the letter elsewhere, choose Radio letter.'),tools(save,pocket,radio))
}
