import { clamp, lerp, mod, smooth } from '../../ink.js'
import { paperLight } from './folds.js'
import { height, width, workshop } from './workshop.js'

export function turntable(canvas,ui){
  const c=canvas.getContext('2d',{alpha:false})
  if(!c)throw new Error('No drawing surface')
  const studio=workshop()
  let strip=[],angle=0,front=0,fold=1,flat=false
  let inside=0,looking=false,insert
  let drag,flight,spin,frame=0,last=0

  function draw(){
    if(!ui.active()||!strip.length)return
    // Use a smaller surface in motion. Restore every printed detail
    // when the turn ends. Both surfaces have the same aspect ratio.
    const scale=flight||spin||drag?.moved ? .6 : 1
    const w=Math.round(width*scale),h=Math.round(height*scale)
    if(canvas.width!==w||canvas.height!==h){
      canvas.width=w
      canvas.height=h
    }
    c.setTransform(scale,0,0,scale,0,0)
    c.drawImage(studio,0,0,width,height)
    c.lineJoin=c.lineCap='round'
    if(inside>0){
      c.save()
      c.globalAlpha=smooth(inside*1.6)
      c.drawImage(studio,0,624,width,315,0,0,width,height)
      c.restore()
    }
    paperLight(c,strip,angle,fold,1,inside,insert)
  }

  function caption(){
    ui.present(mod(front,6),flat,!!spin,looking)
  }

  function cancel(){
    cancelAnimationFrame(frame)
    frame=last=0
    const id=drag?.id
    drag=spin=flight=null
    if(id!=null&&canvas.hasPointerCapture?.(id))canvas.releasePointerCapture(id)
  }

  function settle(){
    cancel()
    angle=front=mod(front,6)
    fold=flat?0:1
    inside=looking?1:0
    draw()
    caption()
  }

  function next(){
    if(!frame)frame=requestAnimationFrame(tick)
  }

  function tick(ms){
    frame=0
    if(!ui.active())return
    if(last&&ms-last<31){next();return}
    last=ms
    try{
      if(spin){
        spin.start??=ms
        const t=clamp((ms-spin.start)/15600)
        // Advance through exactly six adjacent sides, then stop.
        angle=spin.from+6*t
        if(front!==Math.round(angle)){front=Math.round(angle);caption()}
        if(t===1){settle();return}
      }else if(flight){
        flight.start??=ms
        const t=clamp((ms-flight.start)/flight.duration)
        if(t===1){settle();return}
        angle=lerp(flight.from,front,smooth(t))
        fold=lerp(flight.fold,flat?0:1,smooth(t))
        inside=lerp(flight.inside,looking?1:0,smooth(t))
      }
      draw()
      if(spin||flight)next()
    }catch{ui.fail()}
  }

  function move(to,open=false,look=false){
    cancel()
    if(open&&inside>0)inside=0
    const swing=mod(to-angle+3,6)-3
    front=Math.round(angle+swing)
    flat=open
    looking=look
    if(!ui.moves()){settle();return}
    if(!fold)angle=front
    const lifting=inside!==(look?1:0)
    const duration=lifting?1460:fold!==(flat?0:1)?1190:390+210*Math.abs(swing)
    flight={from:angle,fold,inside,duration}
    caption()
    next()
  }

  function play(){
    if(spin){move(Math.round(angle));return}
    if(!ui.moves()){move(front+3);return}
    if(flat){move(front);return}
    settle()
    spin={from:angle}
    caption()
    next()
  }

  function peek(){
    if(!insert||flat)return
    if(!looking&&!inside)settle()
    move(front,false,!looking)
  }

  function load(faces,start,note){
    cancel()
    strip=faces
    looking=false
    insert=note
    front=start
    flat=false
    settle()
  }
  function dispose(){
    cancel()
    strip=[]
    insert=null
    studio.width=studio.height=1
    canvas.width=width
    canvas.height=height
  }
  const step=delta=>move(front+delta)
  const open=()=>move(front,!flat)

  ui.on(canvas,'keydown',e=>{
    if(!ui.active()||e.altKey||e.ctrlKey||e.metaKey)return
    if(looking&&(e.key==='Enter'||e.key===' ')){e.preventDefault();peek();return}
    if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
      e.preventDefault()
      step(e.key==='ArrowLeft'?-1:1)
    }
  })
  ui.on(canvas,'pointerdown',e=>{
    if(!ui.active()||!e.isPrimary||e.button!==0)return
    settle()
    const box=canvas.getBoundingClientRect()
    if(!box.width)return
    try{canvas.setPointerCapture(e.pointerId)}catch{return}
    drag={id:e.pointerId,at:front,x:e.clientX,y:e.clientY,left:box.left,w:box.width,moved:false}
  })
  ui.on(canvas,'pointermove',e=>{
    if(!ui.active()||!drag||drag.id!==e.pointerId||flat||looking)return
    const d=drag.x-e.clientX
    if(!drag.moved&&Math.abs(d)<6)return
    drag.moved=true
    angle=drag.at+clamp(d/drag.w*4,-6,6)
    if(ui.moves())next()
  })
  ui.on(canvas,'pointerup',e=>{
    if(!ui.active()||!drag||drag.id!==e.pointerId)return
    const x=(e.clientX-drag.left)/drag.w
    if(looking){peek();return}
    if(flat){
      if(Math.hypot(drag.x-e.clientX,drag.y-e.clientY)<12)
        move(clamp(Math.floor((x-.036)*6/.928),0,5))
      else settle()
    }else if(drag.moved)move(Math.round(angle))
    else step(x<.5?-1:1)
  })
  for(const type of ['pointercancel','lostpointercapture'])ui.on(canvas,type,e=>{
    if(drag?.id===e.pointerId)settle()
  })
  return {step,open,play,peek,load,settle,dispose}
}
