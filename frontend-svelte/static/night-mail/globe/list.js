import { calendar, details } from '../post/directory.js'
import { control, el, node, say } from '../post/controls.js'
import { stationList, itinerary } from './stops.js'

export function stopList(index,desk,ui){
  const paper=el('ng-sheet',HTMLDialogElement)
  const lines=el('ng-lines',HTMLTextAreaElement)
  const wrap=el('ng-rows')
  const commit=control('ng-commit')
  let resolve,preview
  function invalidate(){
    preview=null
    commit.disabled=true
    wrap.hidden=true
    wrap.replaceChildren()
    say('ng-count','')
    say('ng-commit','Add to book')
  }
  function reset(){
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
    invalidate()
    if(!resolve)resolve=stationList(index)
    const input=lines.value
    const book=desk.cards
    const plan=itinerary(index,resolve,book,input)
    preview={book,input,plan}
    const contents=document.createDocumentFragment()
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
    const row=preview.plan.rows.find(r=>r.n===Number(choice.dataset.line))
    if(!row?.options?.includes(choice.textContent))return
    const entries=lines.value.split('\n')
    entries[row.n-1]=[row.date,choice.textContent].filter(Boolean).join(' ')
    lines.value=entries.join('\n')
    check()
    control('ng-check').focus({preventScroll:true})
  })
  ui.on(lines,'input',invalidate)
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
      lines.focus({preventScroll:true})
    }
  }
}
