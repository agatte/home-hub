import { calendar, timestamp, field } from './directory.js'
import { readReports } from './sheets.js'
import { button, chooseFile, control, el, node, on, say } from './controls.js'

export function logbook(index,panel,desk,skyReader) {
  const {open,hide,dispose}=panel
  function choose(ab=''){
    open('Choose a place','places')
    const search=el('lookup', HTMLInputElement)
    const area=el('area', HTMLSelectElement)
    for(const s of index.states)area.append(new Option(s.name,s.ab))
    area.value=ab
    const wrap=el('results')
    function pick(p){
      desk.locate(p)
      hide()
    }
    function results(){
      const found=index.search(search.value,area.value)
      wrap.replaceChildren()
      wrap.scrollTop=0
      const count=found.length
      say('results-note',count>60?'Showing 60 of '+count+' matches. Type to narrow them down.':
        count===0?'No match. Try a shorter name or choose a state.':count+' result'+(count===1?'':'s'))
      for(const p of found.slice(0,60)){
        const row=button(p.label,()=>pick(p))
        if(p.region)row.append(node('span',p.state.ab==='DC'?'District only':'State only','area'))
        wrap.append(row)
      }
      search.onkeydown=e=>{
        if(e.key==='Enter'&&!e.isComposing&&found.length===1)pick(found[0])
        if(e.key==='ArrowDown'&&count){e.preventDefault();wrap.querySelector('button')?.focus()}
      }
    }
    results()
    area.onchange=results
    search.oninput=results
    search.focus()
  }

  function day(){
    open('Date the card','visit')
    const field=el('calendar', HTMLInputElement)
    field.value=desk.date
    const select=value=>{
      desk.dated(value)
      hide()
    }
    on('apply-date',()=>{
      if(!field.value || !field.validity.valid || !calendar(field.value)){
        say('notice','Choose a real date from 1970 through 2099 or use Undated.')
        return
      }
      select(field.value)
    })
    on('today',()=>{
      const d=new Date()
      select([d.getFullYear(),d.getMonth()+1,d.getDate()].map(n=>String(n).padStart(2,'0')).join('-'))
    })
    on('no-date',()=>select(''))
  }

  const source={
    air:'Archive',water:'Archive',station:'Directory',sun:'Archive',orbit:'Archive',rail:'Key'
  }

  function library() {
    const current=open('Signal library','library')
    const {db}=index
    const controller=new AbortController()
    const inventory=el('inventory')
    function entries(){
      inventory.replaceChildren()
      const add=(who,when)=>inventory.append(node('dt',who),node('dd',when))
      add('Orbit',source.orbit+' · 24h from '+timestamp(db.orbit.start))
      const reading=field(db.sky)
      add('Sky',reading ? source.sun+' · ending '+timestamp(reading.time) : 'No complete series')
      for(const k of ['air','water']){
        const maxTime=db[k].reduce((max,r)=>Math.max(max,r.time),0)
        add(k==='air'?'Air':'Sea',source[k]+' · '+db[k].length+' reports through '+timestamp(maxTime))
      }
      add('Radio','Directory · '+db.radio.length+' weather transmitters')
    }
    entries()
    let timer
    dispose(()=>{
      controller.abort()
      clearTimeout(timer)
    })
    if(skyReader){
      el('sky-refresh').hidden=false
      on('pull',async()=>{
        const pull=control('pull')
        pull.disabled=true
        timer=setTimeout(()=>controller.abort(),18000)
        say('pull','Tuning the sky…')
        const result=await skyReader(controller.signal).catch(()=>({}))
        clearTimeout(timer)
        if(!current())return
        const changed=[]
        if(result.orbit){ db.orbit=result.orbit; source.orbit='Updated'; changed.push('Orbit') }
        if(result.sky){ db.sky=result.sky; source.sun='Updated'; changed.push('Sky') }
        entries()
        desk.retune()
        const message=['No update available. Your previous readings are intact.',
          changed[0]+' updated. The other channel kept its previous reading.',
          'Orbit and Sky updated for this visit.'][changed.length]
        say('pull',changed.length?'Readings checked':'No new readings')
        say('notice',message)
        el('notice').scrollIntoView({block:'nearest'})
      })
    }
    on('charts',()=>chooseFile('.csv,.gz,.txt',async file=>{
      let result
      try { result=await readReports(file) }
      catch { if(current())say('notice','Choose a complete NOAA CSV, CSV.GZ or TXT file under 4 MiB.');return }
      if(!current())return
      db[result.kind]=result.rows
      source[result.kind]='From file'
      entries()
      desk.retune()
      say('notice',result.rows.length+' readings loaded for this tab. Check the timestamp at your stop.')
      el('notice').scrollIntoView({block:'nearest'})
    },current))
  }
  return { choose, day, library, source }
}
