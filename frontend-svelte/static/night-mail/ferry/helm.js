import { button, control, el, say } from '../post/controls.js'
import { height, reachable } from './crossing.js'

const berths = ['top','middle','bottom']
const levels = ['top','upper middle','middle','lower middle','bottom']
const crews = ['Fig’s boat','Paper boat']
export const positions = ([a,b])=>'Fig '+berths[a]+', paper boat '+berths[b]

export function direction(play) {
  const distance=Number(play.pattern[play.step])-height(play.boats)
  const lead=distance<0
  const higher=lead?'higher':'lower'
  const shift=lead?-1:1
  const can=play.boats.map((n,id)=>reachable(play.course.at(-1),id,n+shift))
  if(!play.step && play.pattern[0]==='1' && play.boats.every(n=>n===1)){
    return 'Tap either top light to lift the letter into the ring.'
  }
  if(play.blocked || (distance!==0 && play.pattern[play.step]==='2' && ['0','4'].includes(play.pattern[play.step+1]))){
    return 'A tight turn ahead. Bring both boats to the middle.'
  }
  if(!distance)return 'The letter’s in the ring. Send it!'
  if(can[0] && can[1] && Math.abs(distance)===1)return 'Tap either side one light '+higher+'.'
  if(can[0]!==can[1])return 'Move '+(can[0]?'Fig’s boat':'the paper boat')+' one light '+higher+'.'
  return 'Move the letter '+higher+'. It hangs halfway between the boats.'
}

export function helm(move,send){
  const quays=el('quays')
  let box
  const drag=new Map()
  const lights=['quay-left','quay-right'].map((side,i)=>{
    const group=el(side)
    const marks=berths.map((level,k)=>{
      const b=button('',()=>move(i,k),'hit')
      b.setAttribute('aria-label',crews[i]+', '+level)
      group.append(b)
      return b
    })
    group.onpointerdown=e=>{
      if(!box || e.button!==0 || !(e.target instanceof HTMLButtonElement))return
      const k=marks.indexOf(e.target)
      if(k<0 || e.target.disabled)return
      e.target.setPointerCapture(e.pointerId)
      drag.set(e.pointerId,{k,at:k,start:e.clientY,target:e.target})
    }
    group.onpointermove=e=>{
      const hand=drag.get(e.pointerId)
      if(!hand)return
      const unit=quays.getBoundingClientRect().height*box.gap/900
      if(!unit)return
      const step=Math.max(0,Math.min(2,hand.k+Math.round((e.clientY-hand.start)/unit)))
      if(step!==hand.at && !marks[step].disabled){
        hand.at=step
        hand.moved=true
        move(i,step)
      }
    }
    function forget(e) {
      const hand=drag.get(e.pointerId)
      drag.delete(e.pointerId)
      if(e.type==='pointerup' && hand?.moved){
        // Ignore the synthetic click at the drag origin, even with two fingers.
        const skip=event=>{event.stopImmediatePropagation();event.preventDefault()}
        hand.target.addEventListener('click',skip,{capture:true,once:true})
        setTimeout(()=>hand.target.removeEventListener('click',skip,true),0)
      }
    }
    group.onpointerup=group.onpointercancel=group.onlostpointercapture=forget
    return marks
  })
  const ring=control('gold-ring')
  ring.onclick=send

  const pc = n=>n*100+'%'
  function place(frame,w,rooms) {
    if(rooms) {
      el('tap-wall').style.left=pc(frame.x/w)
      el('tap-wall').style.top=pc(frame.y/900)
      return
    }
    box=frame
    const {xs,pins,ys,gap}=box
    for(const [i,markers] of lights.entries()) {
      for(const [k,b] of markers.entries()) {
        b.style.left=pc((xs[i]+pins[i])/(2*w))
        b.style.top=pc(ys[k]/900)
        b.style.height=pc(gap/900)
        b.style.width=pc(Math.min(.31,(Math.abs(pins[i]-xs[i])+151)/w))
      }
    }
    align()
  }
  let current
  function align(){
    if(!box || !current || current.finished)return
    ring.style.top=pc((box.ys[0]+Number(current.pattern[current.step])*box.gap*.5)/900)
  }
  function adjust(play,goal='') {
    current=play
    align()
    for(const [i,markers] of lights.entries()) {
      for(const [k,b] of markers.entries()) {
        b.setAttribute('aria-pressed',String(play.boats[i]===k))
        b.disabled=!reachable(play.course.at(-1),i,k)
      }
    }
    const ok=play.aligned && !play.blocked
    ring.disabled=!ok
    control('cast').setAttribute('aria-disabled',String(!ok))
    control('undo-light').disabled=!play.step
    say('cast','Send  ·  '+(play.step+1)+' / 5')
    const message=goal || direction(play)
    say('steering',message)
    say('depth','Light '+(play.step+1)+' of 5. '+positions(play.boats)+'. Letter '+levels[height(play.boats)]+
      '. Ring '+levels[Number(play.pattern[play.step])]+'. '+message)
  }
  function keys(e) {
    if(e.metaKey || e.altKey || e.ctrlKey || !current || current.finished)return
    const key=e.key.toLowerCase()
    if(['w','s','arrowup','arrowdown'].includes(key)){
      const id=key.length===1?0:1
      const up=key==='w'||key==='arrowup'
      e.preventDefault()
      if(!e.repeat)move(id,current.boats[id]+(up?-1:1),true)
    }else if((key==='enter'||key===' ') && (e.target===control('cast') || e.target===quays)){
      e.preventDefault()
      if(!e.repeat)send()
    }
  }
  return {place,adjust,keys,clear:()=>{current=null;drag.clear()}}
}
