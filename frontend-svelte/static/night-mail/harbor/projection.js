import { clamp } from '../ink.js'
import { control, drawing, el } from '../post/controls.js'
import { basePose, stack } from './cargo.js'
import { panorama } from './panorama.js'
import { nameOf, stops, weigh } from './shipment.js'

// Match the picture to the available aperture without stretching or
// cropping any of its six destinations. Cap the size of the ink plates.
export function aperture(w,h,ratio) {
  const width=Math.max(1,Math.round(Math.min(w,h*2.8)))
  const height=Math.max(1,Math.round(Math.min(h,w/.62)))
  const z=Math.min(2,Math.max(1.45,ratio),Math.sqrt(2050000/(width*height)))
  return {width,height,cols:Math.ceil(width*z),rows:Math.ceil(height*z)}
}

// Use the same transform as the painted hull. Each move always has a
// button equivalent, even when a parcel is tiny or the launch is rolling.
export function parcelAt(L,t,bags,x,y) {
  const pose=basePose(L,t,bags,null,0)
  const c=Math.cos(pose.angle),s=Math.sin(pose.angle)
  const a=(x-pose.x)/pose.s, b=(y-pose.y)/pose.s
  const px=c*a+s*b, py=c*b-s*a
  let best=Infinity, hit=-1
  stack(bags).forEach(({x,y,z},i)=>{
    const dx=Math.abs(px-x)/z,dy=Math.abs(py-y+33*z)/z
    const d=dx*dx+dy*dy
    if(dx<54 && dy<39 && d<best){best=d;hit=i}
  })
  return hit
}

function position(frame,L) {
  const moon=control('wh-to-sky')
  moon.style.left=L.sunX/L.w*100+'%'
  moon.style.top=L.sunY/L.h*100+'%'
  moon.style.width=moon.style.height=2*L.r/L.w*frame.clientWidth+'px'
  moon.style.borderRadius='50%'
  for(const key of stops){
    const target=control('wh-to-'+key)
    const [x,y]=L.anchors[key]
    const [w,h]={
      air:[.181,.165], rail:[.29,.104], post:[.113,.148],
      watch:[.098,.206], ferry:[.136,.139], album:[.121,.139]
    }[key]
    const px=n=>Math.round(n)+'px'
    target.style.left=px(x/L.w*frame.clientWidth)
    target.style.top=px(y/L.h*frame.clientHeight)
    target.style.width=px(frame.clientWidth*w)
    target.style.height=px(frame.clientHeight*h)
  }
}

export function projection(options) {
  const {session,shift,charts,active,signal,move,fail,cue}=options
  const frame=el('wh-frame'),view=el('wh-view'),tip=el('wh-tip')
  const c=drawing('wh-picture',{alpha:false}), canvas=c.canvas
  let scene=null, hour='', ticket=null
  let request=0,last=0,time=1.96,elapsed=Infinity
  let hover='',transition=null,chosen=-1

  function stop() {
    cancelAnimationFrame(request)
    last=request=0
  }

  function paint(){
    if(!scene || !active())return
    const {bags,seals,sent}=shift
    scene.draw(c,time,{bags,seals,sent},{
      chosen,transition,elapsed,hover,still:session.paused,signal:ticket.lights
    })
  }

  function run(ms){
    if(!active() || session.paused)return
    try{
      if(!last||ms-last>=40){
        const dt=last?Math.min(.09,(ms-last)/1000):0
        last=ms
        time+=dt
        if(transition) {
          transition.progress+=dt/.39
          if(transition.progress>=1)transition=null
        }
        const before=elapsed
        elapsed+=dt
        if(before<2.27 && elapsed>=2.27)cue('reply')
        paint()
      }
      request=requestAnimationFrame(run)
    }catch{fail()}
  }

  function placeTip(){
    const key=hover
    tip.hidden=!key
    if(!key || !scene)return
    const [x,y]=scene.L.anchors[key]
    const w=frame.clientWidth,h=frame.clientHeight
    const half=tip.offsetWidth/2+4
    tip.style.left=clamp(x/scene.L.w*w,half,w-half)+'px'
    const top=y/scene.L.h*h
    tip.style.top=clamp(top+(top>h*.6?-1:1)*Math.max(h*.085,30),22,h-22)+'px'
  }

  function sync(){
    stop()
    if(session.paused)transition=null
    if(!ticket || !active())return
    try{
      if(!view.clientWidth||!view.clientHeight)return
      const size=aperture(view.clientWidth,view.clientHeight,window.devicePixelRatio||1)
      frame.style.width=size.width+'px'
      frame.style.height=size.height+'px'
      if(!scene || canvas.width!==size.cols || canvas.height!==size.rows || hour!==session.phase) {
        scene=null
        hour=session.phase
        canvas.width=size.cols
        canvas.height=size.rows
        scene=panorama(size.cols,size.rows,hour,charts,ticket.ab)
      }else scene.restamp(ticket.ab)
      position(frame,scene.L)
      placeTip()
      paint()
      if(!session.paused)request=requestAnimationFrame(run)
    }catch{fail()}
  }

  function focus(key) {
    hover=key
    tip.textContent=key?nameOf(key):''
    placeTip()
    if(session.paused && active())sync()
  }

  function at(event) {
    if(!scene || !active() || shift.sent || transition)return -1
    const {left,top,width,height}=canvas.getBoundingClientRect()
    const {L}=scene
    return parcelAt(L,time,shift.bags,(event.clientX-left)*L.w/width,(event.clientY-top)*L.h/height)
  }
  canvas.addEventListener('pointermove',event=>{
    if(event.pointerType==='mouse')canvas.style.cursor=at(event)<0?'':'pointer'
  },{signal})
  canvas.addEventListener('click',e=>{
    const i=at(e)
    if(i>=0)move(i)
  },{signal})
  canvas.addEventListener('contextlost',fail,{signal})
  const observer=new ResizeObserver(sync)
  observer.observe(view)
  signal.addEventListener('abort',()=>{
    observer.disconnect()
    stop()
    scene=ticket=null
    tip.hidden=true
    canvas.width=canvas.height=1
    canvas.style.cursor=''
  },{once:true})

  return {
    sync,stop,focus,
    show({ab,lights}) {
      ticket={ab,lights}
      sync()
    },
    slide(i,before){
      chosen=-1
      transition=session.paused ? null : {i,from:stack(before),diff:weigh(before).diff,progress:0}
      sync()
    },
    mark(i) {chosen=i;sync()},
    reset(sailing=false){
      chosen=-1
      transition=null
      elapsed=sailing && !session.paused ? 0 : Infinity
      sync()
    }
  }
}
