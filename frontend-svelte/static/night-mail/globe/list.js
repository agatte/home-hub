import { bookLimit, calendar, details } from '../post/directory.js'
import { chooseFile, control, el, node, say } from '../post/controls.js'
import { stationList, itinerary } from './stops.js'
import { localStop, visitFile } from './visits.js'

export function stopList(index,desk,ui){
  const paper=el('ng-sheet',HTMLDialogElement)
  const lines=el('ng-lines',HTMLTextAreaElement)
  const wrap=el('ng-rows')
  const commit=control('ng-commit')
  let resolve,preview
  const undo=control('ng-undo')
  let prior=''
  const here=control('ng-here')
  const note=s=>say('ng-source-note',s)
  here.hidden=el('ng-device').hidden=typeof ui.locate!=='function'
  let version=0, timer, reading=false
  function stopReading(){
    ++version
    reading=false
    window.clearTimeout(timer)
    here.disabled=false
    note('')
  }
  function active(token){
    return token===version&&paper.open&&!document.hidden
  }
  function suggest(lat,lon,accuracy=0){
    if(!resolve)resolve=stationList(index)
    return localStop(index,ui.stateAt,resolve,lat,lon,accuracy)
  }
  function offer(report,fromFile=false){
    const present=new Set(lines.value.split('\n').map(s=>s.trim()).filter(Boolean))
    const fresh=report.lines.filter(line=>!present.has(line))
    const repeated=report.repeats+report.lines.length-fresh.length
    const combined=[lines.value.trimEnd(),...fresh].filter(Boolean).join('\n')
    if(combined.length>64000||combined.split('\n').filter(s=>s.trim()).length>bookLimit){
      note('Too many stops. Try a shorter date range or start another list.')
      return
    }
    if(fresh.length){
      lines.value=combined
      lines.scrollTop=lines.scrollHeight
      invalidate()
      // Leave a mixed draft in edit mode. A new diary can go straight to
      // a review with Add enabled, never directly into the saved book.
      if(fromFile&&!present.size)check()
    }
    note([
      fresh.length?'Check towns and dates. If you edit a line, preview again.':'No new stops.',
      report.regions?report.regions+(report.regions===1?' stop has only a state.':' stops have only a state.')+' Check nearby towns.':'',
      repeated?repeated+' repeated.':'',
      report.skipped?report.skipped+' couldn’t be placed or dated. Type those stops below.':''
    ].filter(Boolean).join(' '))
  }
  ui.on(control('ng-import'),'click',()=>{
    if(!paper.open||document.hidden)return
    stopReading()
    const token=version
    chooseFile('.csv,text/csv',async file=>{
      invalidate()
      reading=true
      note('Reading visits in this tab…')
      try{
        const report=await visitFile(file,suggest)
        if(active(token))offer(report,true)
      }catch(error){
        if(active(token))note(error instanceof RangeError?'Choose a shorter export with at most 500 stops.':
          'Choose only TripLibre’s visits.csv. Try a shorter date range, up to 2 MB and 2,000 visits.')
      }finally{
        if(token===version)reading=false
      }
    },()=>active(token))
  })
  ui.on(here,'click',e=>{
    if(here.hidden||here.disabled||!paper.open||document.hidden)return
    stopReading()
    invalidate()
    const token=version
    here.disabled=true
    note('Looking for one position…')
    const finish=position=>{
      if(!active(token))return
      stopReading()
      const fallback='No reliable U.S. stop. Type a town or state below.'
      if(!position?.coords||!Number.isFinite(position.coords.accuracy)){
        note('Location unavailable. Type a stop or import visits.csv.')
        return
      }
      const {latitude,longitude,accuracy}=position.coords
      const place=suggest(latitude,longitude,accuracy)
      const now=new Date(position.timestamp)
      if(!place||!Number.isFinite(now.valueOf())||Math.abs(Date.now()-now.valueOf())>60000){
        note(fallback)
        return
      }
      const two=n=>String(n).padStart(2,'0')
      const date=[now.getFullYear(),two(now.getMonth()+1),two(now.getDate())].join('-')
      offer({lines:[date+' '+place.label],regions:place.region?1:0,repeats:0,skipped:0})
    }
    timer=window.setTimeout(()=>finish(null),20000)
    ui.locate(e,finish)
  })
  ui.on(document,'visibilitychange',()=>{
    if(document.hidden&&(reading||here.disabled))stopReading()
  })
  function invalidate(){
    prior=''
    undo.hidden=true
    preview=null
    commit.disabled=true
    commit.classList.remove('ng-key')
    control('ng-check').classList.add('ng-key')
    wrap.hidden=true
    wrap.replaceChildren()
    say('ng-count','')
    say('ng-commit','Add to book')
  }
  function reset(){
    stopReading()
    el('ng-instructions',HTMLDetailsElement).open=false
    lines.value=''
    invalidate()
  }
  function close(){
    reset()
    if(paper.open)paper.close()
  }
  function cancel(){
    close()
    ui.refresh()
  }
  function check(){
    if(!paper.open||document.hidden)return
    stopReading()
    invalidate()
    if(!resolve)resolve=stationList(index)
    const input=lines.value
    const book=desk.cards
    const plan=itinerary(index,resolve,book,input)
    preview={book,input,plan}
    const contents=document.createDocumentFragment()
    const towns=new Set()
    for(const row of plan.rows){
      const note=node('p')
      if(row.error){
        note.className='ng-error'
        note.append('Line '+row.n+' · '+row.error)
        if(row.options?.length){
          const group=node('span','','ng-suggestions')
          for(const label of row.options){
            const offer=node('button',label)
            offer.type='button'
            offer.dataset.line=String(row.n)
            offer.setAttribute('aria-label','Use '+label+' on line '+row.n)
            group.append(offer)
          }
          note.append(group)
        }
      }else{
        const {place,card}=row
        const where=place.label+(place.region?' (state pin at '+place.reference+')':'')
        const station=details(index,card)
        note.append('Line '+row.n+' · '+where,node('b',[
          calendar(card.date)||'Undated',station.title,row.repeat?'Already counted':'New card'
        ].join('   /   ')))
        if(!place.region&&!towns.has(place.site)){
          towns.add(place.site)
          const skip=node('button','Skip town')
          skip.type='button'
          skip.dataset.skip=String(row.n)
          skip.setAttribute('aria-label','Skip all dates for '+place.label)
          note.prepend(skip)
        }
      }
      contents.append(note)
    }
    wrap.append(contents)
    wrap.hidden=!plan.rows.length
    const n=plan.additions
    const amount=n+' card'+(n===1?'':'s')
    const ready=n>0&&plan.records
    say('ng-count',plan.error||(n?'Check the list before adding '+amount+'.':'All these cards are already in the book.'))
    if(ready){
      commit.disabled=false
      commit.classList.add('ng-key')
      control('ng-check').classList.remove('ng-key')
      say('ng-commit','Add '+amount)
    }
    const first=wrap.querySelector('.ng-error')
    wrap.scrollTop=first instanceof HTMLElement?first.offsetTop:0
    const results=wrap.hidden?el('ng-count'):wrap
    results.scrollIntoView?.({block:'nearest'})
  }
  ui.on(wrap,'click',e=>{
    if(!paper.open||document.hidden||!preview||lines.value!==preview.input)return
    const choice=e.target.closest('button')
    if(!choice)return
    if(choice.dataset.skip){
      const rows=preview.plan.rows
      const town=rows.find(r=>r.n===Number(choice.dataset.skip))?.place
      if(!town||town.region)return
      const omit=new Set(rows.filter(r=>r.place?.site===town.site).map(r=>r.n))
      const all=lines.value
      lines.value=all.split('\n').filter((_,i)=>!omit.has(i+1)).join('\n')
      check()
      prior=all
      undo.hidden=false
      note('Skipped '+town.label+' for this import.')
      undo.focus({preventScroll:true})
      return
    }
    const row=preview.plan.rows.find(r=>r.n===Number(choice.dataset.line))
    if(!row?.options?.includes(choice.textContent))return
    const entries=lines.value.split('\n')
    entries[row.n-1]=[row.date,choice.textContent].filter(Boolean).join(' ')
    lines.value=entries.join('\n')
    check()
    control('ng-check').focus({preventScroll:true})
  })
  ui.on(undo,'click',()=>{
    if(!paper.open||document.hidden||!prior)return
    lines.value=prior
    prior=''
    undo.hidden=true
    check()
  })
  ui.on(lines,'input',()=>{stopReading();invalidate()})
  ui.on(control('ng-check'),'click',check)
  ui.on(control('ng-cancel'),'click',cancel)
  ui.on(paper,'cancel',e=>{e.preventDefault();e.stopPropagation();cancel()})
  ui.on(commit,'click',()=>{
    if(!paper.open||document.hidden||!preview)return
    if(lines.value!==preview.input||desk.cards!==preview.book){check();return}
    const {records,added}=preview.plan
    if(!records||!added.length)return
    close()
    desk.change(records,added[0])
    ui.added(added)
  })
  return {
    wipe:close,
    open(){
      if(paper.open)return
      reset()
      paper.showModal()
      paper.scrollTop=0
      el('ng-heading').focus({preventScroll:true})
    }
  }
}
