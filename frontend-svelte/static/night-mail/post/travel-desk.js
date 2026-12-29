import { button, control, drawing, el, node, on, saveImage, say } from './controls.js'
import { calendar, channels } from './directory.js'
import { exampleYear, months, nearestStop, plural, postmarks, volume } from './journeys.js'
import { skyLetter } from './sky-letter.js'
import { caption, perSheet, seal, summary, yearPrint } from './year-print.js'

function proof(panel, map, v, year, sample, back, letter) {
  const title=letter?'Letter & stars':caption(year)
  const current=panel.open(title,'travel-proof',true)
  on('travel-again',back)
  const sheets=letter?1:Math.ceil(v.stops.length/perSheet)
  const folio=el('folio')
  const prev=button('Previous sheet',()=>print(page-1))
  const next=button('Next sheet',()=>print(page+1))
  if(sheets>1) {
    folio.before(prev)
    folio.after(next)
  }
  let page=0, printID=0
  const retire=()=>{printID++}
  document.addEventListener('visibilitychange',retire)
  window.addEventListener('pagehide',retire)
  panel.dispose(()=>{
    retire()
    document.removeEventListener('visibilitychange',retire)
    window.removeEventListener('pagehide',retire)
  })
  function print(n) {
    if(!current())return
    retire()
    const image=el('travel-picture')
    image.replaceChildren()
    control('travel-save').disabled=true
    say('notice','')
    page=n
    prev.disabled=!page
    next.disabled=page===sheets-1
    const label=sheets>1?'Sheet '+(page+1)+' of '+sheets:''
    folio.textContent=label
    try {
      const canvas=letter?skyLetter(letter,sample):yearPrint(map,v,year,page,sample)
      const about=letter?letter.place.label+' · '+calendar(letter.date)+' · '+letter.note:summary(v)+' '+label
      canvas.setAttribute('aria-label',title+' · '+about)
      canvas.setAttribute('role','img')
      image.append(canvas)
      on('travel-save',()=>{
        if(!current()||document.hidden||n!==page)return
        const id=++printID
        saveImage(canvas,'Night Mail - '+title+(label?' - '+label:''),
          ()=>current()&&!document.hidden&&id===printID)
      })
      control('travel-save').disabled=false
    } catch {
      say('notice','The print couldn’t open. Your travel book is still here.')
    }
  }
  print(0)
}

function register(stops, choose) {
  const list=el('travel-register')
  list.replaceChildren()
  const buttons=[]
  let group=node('section'), heading
  for(const [i,stop] of stops.entries()) {
    const month=stop.date.slice(0,7)
    if(heading!==month){
      heading=month
      group=node('section')
      const name=month?months[Number(month.slice(-2))-1]+' '+month.slice(0,4):'Undated'
      group.append(node('h4',name))
      list.append(group)
    }
    const b=button('',()=>choose(i))
    b.append(node('span',stop.date.slice(-2)||'–'),node('b',stop.place.label))
    b.setAttribute('aria-label',stop.place.label+' · '+(calendar(stop.date)||'Undated'))
    group.append(b)
    buttons.push(b)
  }
  return buttons
}

function postcards(stop, read) {
  const picker=el('travel-more')
  if(stop.cards.length===1){
    picker.append(button('Open postcard',()=>read(stop.cards[0]),'raised'))
    return
  }
  const menu=node('select')
  menu.setAttribute('aria-label','Postcards at this stop')
  for(const [i,r] of stop.cards.entries())menu.append(node('option',(i+1)+' · '+channels[r.kind].title))
  picker.append(menu,button('Open card',()=>read(stop.cards[menu.selectedIndex]),'raised'))
}

export function travelDesk(index, panel, desk, book, card, start) {
  const sample=desk.cards.length===0
  const marks=postmarks(index,sample?exampleYear(index):desk.cards)
  const current=panel.open(sample?'Sample year':'My travels','travels-page',true)
  const years=[...new Set(marks.map(s=>s.date.slice(0,4)).filter(Boolean))].reverse()
  if(!marks.at(-1).date)years.push('undated')
  if(years.length>1)years.unshift('all')
  const select=el('travel-year',HTMLSelectElement)
  for(const year of years) {
    const option=node('option',year==='all'?'All years':year==='undated'?'Undated':year)
    option.value=year
    select.append(option)
  }
  select.disabled=years.length===1
  el('travel-demo').hidden=!sample&&!start?.fresh
  if(start?.fresh)say('travel-demo',desk.home?.active()?'Added to your book.':'Added to this tab. Choose Travel book → Save bag before closing.')
  desk.home?.refresh()
  on('travel-book',book)
  const badge=drawing('travel-seal')
  badge.translate(160,160)
  seal(badge)
  const map=drawing('travel-map')
  map.scale(.8,.8)

  function browse(year, first) {
    if(!current())return
    select.value=year
    const v=volume(index,marks,year)
    const {stops}=v
    say('travel-summary',summary(v))
    const key=v.repeats?'Gold rings mark repeat visits. Tap a star to cycle dates.':
      v.places?'Pick a star or a postmark below.':'State cards light the map without a town pin.'
    say('travel-key',key)
    const counts=[]
    if(v.dated)counts.push(plural(v.dated,'dated stop'))
    if(v.repeats)counts.push(plural(v.repeats,'town')+' on multiple dates')
    if(stops.length>v.dated)counts.push((stops.length-v.dated)+' undated')
    say('travel-count',counts.join('  ·  '))
    let pos=-1
    const buttons=register(stops,i=>{
      show(i)
      el('travel-note').focus({preventScroll:true})
      el('window').scrollTop=0
    })
    const selection=()=>({year,record:stops[pos].cards[0]})
    function resume() {
      travelDesk(index,panel,desk,book,card,selection())
    }
    on('travel-add',()=>{panel.hide();desk.globe(selection())})
    function show(i) {
      if(!current()||!stops[i])return
      buttons[pos]?.removeAttribute('aria-current')
      pos=i
      buttons[i].setAttribute('aria-current','true')
      const stop=stops[i]
      desk.map.lights(map,stops,stop)
      say('travel-date',calendar(stop.date)||'Undated')
      say('travel-place',stop.place.label)
      say('travel-body',stop.note||'An undated postmark. Open a postcard to read Nell’s note. A trip date brings a letter from Fig.')
      el('travel-foot').hidden=!stop.note
      on('travel-stars',()=>{if(stop.note)proof(panel,desk.map,v,year,sample,resume,stop)})
      say('travel-position',(i+1)+' of '+stops.length+' · List')
      control('travel-earlier').disabled=!i
      control('travel-later').disabled=i===stops.length-1
      const picker=el('travel-more')
      picker.replaceChildren()
      if(stop.previous){
        const prior=marks.find(s=>s.place.site===stop.place.site&&s.date===stop.previous)
        picker.append(button('Here on '+calendar(stop.previous),()=>{
          const target=stops.indexOf(prior)
          if(target<0)browse(prior.date.slice(0,4),prior)
          else show(target)
          el('travel-note').focus({preventScroll:true})
        },'link'))
      }
      if(!sample)postcards(stop,r=>card(r,'',resume))
    }
    on('travel-earlier',()=>show(pos-1))
    on('travel-later',()=>show(pos+1))
    on('travel-position',()=>buttons[pos].focus())
    on('travel-print',()=>proof(panel,desk.map,v,year,sample,resume,null))
    map.canvas.onclick=e=>{
      const box=map.canvas.getBoundingClientRect()
      const found=nearestStop(stops,stops[pos],(e.clientX-box.left)*2000/box.width,
        (e.clientY-box.top)*1200/box.height,20*2000/box.width)
      if(found)show(stops.indexOf(found))
    }
    show(first?stops.indexOf(first):(v.dated||stops.length)-1)
  }
  select.onchange=()=>browse(select.value,null)
  const initial=start&&marks.find(s=>s.place.site===start.record.site&&s.date===(start.record.date||''))
  const latest=years[0]==='all'?years[1]:years[0]
  browse(initial?(start.year||initial.date.slice(0,4)||'undated'):latest,initial)
}
