import { mod } from '../ink.js'
import { encode } from '../post/code.js'
import { control, el, node, save, say, symbol } from '../post/controls.js'
import { byJourney, calendar, channels, direction, timestamp } from '../post/directory.js'
import { crossing } from '../post/orbit.js'
import { trackId } from '../post/satchel.js'
import { peakMatch, focused, receiving, route } from './route.js'
import { viewport } from './viewport.js'
import { stopList } from './list.js'
import { keepsake } from './print.js'
import { lantern } from './lantern/room.js'

const write=(id,s)=>say('ng-'+id,s)
const key=id=>control('ng-'+id)
const focus=id=>key(id).focus({preventScroll:true})

export function nightGlobe({index,desk,stars,paused,from,exit,foldFirst=false,sources={}}){
  const modal=el('night-globe',HTMLDialogElement)
  if(modal.open)return
  const saved=document.activeElement,title=document.title
  const canvas=el('ng-glass',HTMLCanvasElement)
  const menu=el('ng-site',HTMLSelectElement)
  const time=el('ng-time',HTMLInputElement)
  const sheet=el('ng-sheet',HTMLDialogElement)
  const studio=el('tl-room',HTMLDialogElement)
  const guide=el('ng-details',HTMLDetailsElement)
  const life=new AbortController(),{signal}=life
  const reduce=matchMedia('(prefers-reduced-motion: reduce)')
  const awake=()=>modal.open&&!signal.aborted&&!sheet.open&&!away&&!document.hidden
  const active=()=>awake()&&!studio.open
  const moves=()=>!paused&&!reduce.matches
  const sample=()=>!desk.cards.length
  const track=trackId(index.db.orbit)
  const proofs=()=>sample()?stars.samples:stars.visits
  const litHere=id=>proofs().get(id)===track
  const site=()=>sites[pos]
  const card=()=>list[pos]
  const orbitCard=()=>index.tune(card().site,'orbit',card().date)
  const news=text=>write('news',text)
  const post=r=>leave('post',r)
  const fail=()=>leave('failed')
  let chart,sites=[],list=[],pos=0,sky,table,tour,visitor,model,printID=0,away=false
  const once=(id,fn)=>on(key(id),'click',()=>{
    if(active())fn()
  })
  function on(target,type,fn){
    target.addEventListener(type,e=>{
      if(signal.aborted)return
      try{fn(e)}catch{fail()}
    },{signal})
  }
  function leave(to,letter=undefined){
    if(signal.aborted)return
    life.abort()
    cancelTour()
    model?.dispose()
    visitor?.wipe()
    table?.dispose()
    if(modal.open)modal.close()
    guide.open=false
    menu.replaceChildren()
    menu.removeAttribute('title')
    for(const id of ['clock','angle','range','tip','score','place','journey','date','summary','story','news'])write(id,'')
    time.value='0'
    time.removeAttribute('aria-valuetext')
    canvas.setAttribute('aria-label','The Night Globe')
    document.title=title
    if(saved instanceof HTMLElement&&saved.isConnected)saved.focus({preventScroll:true})
    exit(to,letter,sample())
  }
  function cancelTour(){
    clearTimeout(tour)
    tour=null
    write('tour','Play trip')
  }
  function advance(){
    if(!active()||guide.open){cancelTour();return}
    if(pos===list.length-1){
      cancelTour()
      fit()
      news('The last light. Your whole journey is in view.')
      return
    }
    go(pos+1,true)
    tour=setTimeout(advance,3200)
  }
  function changeTour(){
    if(tour){cancelTour();table.reset();return}
    guide.open=false
    go(pos===list.length-1?0:pos,true)
    write('tour','Pause trip')
    tour=setTimeout(advance,3200)
  }
  function fit(){
    cancelTour()
    table.open(chart,pos,chart.home,null,true)
  }
  function score(){
    const pins=new Set(sites.map(p=>p.site))
    const lit=new Set()
    for(const id of pins)if(litHere(id))lit.add(id)
    chart.lit=sites.map(p=>lit.has(p.site))
    write('score','✦ '+lit.size+' / '+pins.size+' lit')
    return lit.size===pins.size
  }
  function ready(){
    const name=site().label
    const here=site().region?'State pin at '+site().reference:''
    const date=calendar(card().date)
    const data=[sample()?'Sample trip':'My trip',(pos+1)+' / '+list.length]
    stars.last=encode(card())
    write('journey',data.join('   ·   '))
    write('place',name)
    write('date',[here,date?'Trip '+date:'Undated',channels[card().kind].label].filter(Boolean).join('   ·   '))
    menu.selectedIndex=pos
    menu.title=name
    key('prev').disabled=key('next').disabled=list.length===1
    menu.disabled=list.length===1
    key('tour').disabled=list.length===1
    el('ng-turn').hidden=el('ng-route').hidden=!!sky
    el('ng-lens').hidden=el('ng-sky').hidden=!sky
    key('lantern').hidden=key('save').hidden=!!sky&&!sky.caught
    write('lantern',sky?'See lantern':'Fold a lantern')
    key('save').disabled=false
    canvas.setAttribute('aria-label',sky?'One minute per dot on the ISS ground track over '+name:
      'Globe with '+sites.length+' stops. Star at '+name+'. Drag or use the arrow keys to turn. Tap a pin to visit.')
    const all=score()
    if(sky){
      showMinute()
      el('ng-tune').hidden=el('ng-find').hidden=sky.caught
      el('ng-got').hidden=!sky.caught
      write('another',all?'See full route':'Next pass')
      key('back').hidden=sky.caught&&all
      if(sky.caught)write('tip',all?'All stops lit. Your route print is ready.':
        'Postmark caught. Visit the next unlit stop or keep the print.')
      else write('tip','Slide along the pass. Find the highest angle above the horizon, then catch the signal.')
    }else{
      const n=chart.miles
      write('summary',n?n.toLocaleString('en-US')+' mi between pins':list.length>1?'Less than 1 mi between pins':'The first light on the route')
      write('story',all?'You caught the station at every stop. Save the print to keep it.':
        proofs().has(site().site)&&!litHere(site().site)?'You earned a star here on another sky. Catch this pass to light the stop again.':
        sample()?'Try six stops or add your own. Catch the space station above each place to light your route.':
          'Catch the station at each stop to light the route. Use Travel book to save your cards before you leave.')
      key('pass').replaceChildren(symbol('orbit'),litHere(site().site)?'View ISS pass':'Catch the ISS')
      key('pass').disabled=!index.db.orbit
    }
  }
  function go(next,auto=false,fitAll=false,withPass=!!sky){
    if(!auto)cancelTour()
    printID++
    pos=mod(next,list.length)
    news('')
    if(withPass){
      const pass=crossing(index.db.orbit,site().lat,site().lon)
      if(pass){
        const caught=litHere(site().site)
        sky={pass,minute:caught?pass.peak:0,caught,progress:1}
      }else{
        sky=null
        news('There’s no sampled pass here in this edition. Your route and cards are still available.')
      }
    }
    ready()
    const target=sky?receiving(site(),sky.pass):fitAll?chart.home:focused(site())
    table.open(chart,pos,target,sky,!fitAll)
  }
  function display(start=''){
    list=byJourney(sample()?desk.samples:desk.cards)
    sites=list.map(r=>index.get(r.site))
    chart=route(sites)
    menu.replaceChildren()
    for(const [i,p] of sites.entries()){
      const option=node('option',(i+1)+'   /   '+p.label+'   ·   '+channels[list[i].kind].title)
      option.value=String(i)
      menu.append(option)
    }
    const match=list.findIndex(r=>encode(r)===start)
    go(Math.max(match,0),false,true)
  }
  function showMinute(){
    const frame=sky.pass.samples[sky.minute]
    const angle=frame.elevation.toFixed(1)+'°'
    const range=Math.round(frame.range).toLocaleString('en-US')+' km '+direction(frame.azimuth)
    time.max=String(sky.pass.samples.length-1)
    time.value=String(sky.minute)
    time.setAttribute('aria-valuetext',timestamp(frame.time)+'  '+angle+'  '+range)
    write('clock',timestamp(frame.time))
    write('angle',angle)
    write('range',range)
    key('less').disabled=sky.minute===0
    key('more').disabled=sky.minute===sky.pass.samples.length-1
  }
  function tune(at){
    if(!sky||sky.caught||at<0||at>=sky.pass.samples.length)return
    sky.minute=at
    showMinute()
    write('tip','Catch the signal at the highest angle you can find.')
    table.reset()
  }
  function receive(help){
    if(!sky||sky.caught)return
    const pass=sky.pass
    if(!help&&!peakMatch(pass,sky.minute)){
      write('tip',sky.minute<pass.peak?'The station will climb higher. Try a later minute.':
        'The station has started down. Try an earlier minute.')
      return
    }
    sky.minute=pass.peak
    sky.caught=true
    proofs().set(site().site,track)
    desk.checkpoint?.()
    ready()
    table.pulse()
    focus('letter')
  }
  function routeBack(){
    sky=null
    go(pos,false,true)
    focus('pass')
  }
  function nextPass(){
    for(let i=1;i<list.length;i++){
      const next=(pos+i)%list.length
      if(!litHere(list[next].site)){
        go(next)
        if(sky)time.focus({preventScroll:true})
        return
      }
    }
    routeBack()
  }
  function print(){
    cancelTour()
    if(sky&&!sky.caught)return
    const id=++printID
    key('save').disabled=true
    news('Setting the type…')
    const failed=()=>{
      key('save').disabled=false
      news('The press couldn’t finish the picture. The postcard is still here.')
    }
    try{
      const image=keepsake(index,table.still,chart,pos,sky?orbitCard():card(),sample(),sky)
      image.toBlob(blob=>{
        if(!active()||id!==printID)return
        key('save').disabled=false
        if(!blob){failed();return}
        try{
          save(blob,sky?'Night Mail - Orbital post.png':'Night Mail - Night Globe.png')
          news('Check Downloads for the print. This picture can reveal places and dates.')
        }catch{failed()}
      },'image/png')
      table.reset()
    }catch{failed()}
  }
  function retire(){
    cancelTour()
    printID++
    table?.end()
    if(key('save').disabled){key('save').disabled=false;news('')}
  }
  function hitPass(i){
    go(i,false,false,true)
    if(sky&&!sky.caught)time.focus({preventScroll:true})
    else focus(sky?'letter':'pass')
  }
  function closeModel(chosen){
    model?.dispose()
    model=null
    if(chosen!=null){
      hitPass(chosen)
      modal.scrollTop=0
    }else{
      table.reset()
      focus('lantern')
    }
  }
  function failedModel(){
    closeModel(null)
    news('The lantern couldn’t open. The globe and your book are still here.')
  }
  function openModel(){
    foldFirst=false
    retire()
    news('')
    try{
      model=lantern(index,sites,chart,pos,{awake,moves,sample:sample(),close:closeModel,fail:failedModel})
    }catch{failedModel()}
  }
  function toggle(){
    if(active()){
      if(foldFirst)openModel()
      else table.reset()
    }else{
      retire()
      model?.rest()
    }
  }
  function zoom(z){
    key('out').disabled=z<=1
    key('in').disabled=z>=4
  }

  try{
    const adding=from==='travels'
    write('return',adding?'My travels':from==='book'?'Book':from==='letter'?'Letter':'Map')
    visitor=stopList(index,desk,{...sources,on,refresh:adding?()=>leave(from):toggle,added:added=>{
      if(adding){leave(from,added.find(r=>r.date)||added[0]);return}
      display(encode(added[0]))
      news(desk.home?.active()?'Added '+added.length+'. Check save status in Travel book.':
        'Added '+added.length+' to this tab. Choose Travel book → Save bag to keep your trip and stars.')
      focus('book')
    }})
    once('book',()=>leave('book'))
    once('exit',()=>leave(from))
    once('add',()=>{retire();visitor.open()})
    once('post',()=>post(card()))
    once('letter',()=>post(orbitCard()))
    once('tour',changeTour)
    once('fit',fit)
    once('in',()=>table.change(0,0,1.32))
    once('out',()=>table.change(0,0,1/1.32))
    once('prev',()=>go(pos-1))
    once('next',()=>go(pos+1))
    once('pass',()=>hitPass(pos))
    once('lantern',openModel)
    once('catch',()=>receive(false))
    once('help',()=>receive(true))
    once('less',()=>tune(sky.minute-1))
    once('more',()=>tune(sky.minute+1))
    once('back',routeBack)
    once('another',nextPass)
    once('save',print)
    on(menu,'change',()=>{if(active())go(menu.selectedIndex)})
    on(time,'input',()=>{if(active())tune(time.valueAsNumber)})
    on(guide,'toggle',()=>{if(guide.open)cancelTour()})
    on(modal,'cancel',e=>{e.preventDefault();if(!sheet.open&&!studio.open)leave(from)})
    on(document,'visibilitychange',toggle)
    on(window,'pagehide',()=>{away=true;retire();model?.rest();visitor.wipe()})
    on(window,'pageshow',()=>{away=false;toggle()})
    on(reduce,'change',()=>{retire();toggle()})
    modal.showModal()
    document.title='The Night Globe · Night Mail'
    modal.scrollTop=0
    table=viewport(index,canvas,{on,active,moves,fail,fit,zoom,stop:cancelTour,go})
    display(stars.last)
    if(adding&&active()){retire();visitor.open()}
    else if(foldFirst&&active())openModel()
  }catch{fail()}
}
