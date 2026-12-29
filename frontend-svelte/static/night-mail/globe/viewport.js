import { clamp, paper, smooth } from '../ink.js'
import { texture, marble } from './enamel.js'
import { frame, dial } from './instrument.js'
import { flight, pick, wrap } from './route.js'

// Project just the visible hemisphere while the instrument is open.
// The clock rests between gestures. Tuning a minute can reuse the same
// chart. Landing on a place gets one sharper render than the flight.
export function viewport(index,canvas,ui){
  const c=canvas.getContext('2d',{alpha:false})
  if(!c)throw new Error('Canvas unavailable')
  const base=paper(960,920)
  frame(base)
  const skin=texture(index)
  const preview=marble(skin,404),still=marble(skin,838)
  let chart,focus=0,play,view,aim,track,initial=0,shine=0,last=0
  let key=0,points=[],drag,map,cache

  function end(){
    cancelAnimationFrame(key)
    key=last=initial=0
    track=drag=null
    shine=0
    if(play)play.progress=1
  }
  function draw(light=false){
    if(!chart||!ui.active())return
    if(map!==view || !cache || light!==cache.light){
      cache={light,img:(light?preview:still)(view)}
      map=view
    }
    c.lineCap=c.lineJoin='round'
    c.drawImage(base.canvas,0,0)
    points=dial(c,cache.img,chart,view,focus,play)
    ui.zoom(view.zoom)
  }
  function run(ms){
    key=0
    if(!ui.active())return
    if(last&&ms-last<30){request();return}
    last=ms
    try{
      if(track){
        if(!initial)initial=ms
        const t=clamp((ms-initial)/770)
        view=track(smooth(t))
        if(t>=1)track=null
      }
      if(play?.caught&&play.progress<1){
        if(!shine)shine=ms
        play.progress=clamp((ms-shine)/1420)
      }
      draw(!!(track||drag?.moved))
      if(track||play?.progress<1)request()
    }catch{ui.fail()}
  }
  function request(){
    if(!key&&ui.active())key=requestAnimationFrame(run)
  }
  function land(target,tween=false) {
    end()
    aim=target
    if(tween&&view&&ui.moves()&&ui.active()){
      track=flight(view,aim)
      request()
    }else{
      view=aim
      draw()
    }
  }
  function open(trip,stop,target,sky,tween){
    chart=trip;focus=stop;play=sky
    canvas.toggleAttribute('data-sky',!!play)
    canvas.tabIndex=play?-1:0
    land(target,tween)
  }
  function pulse(){
    if(!play)return
    end()
    view=aim
    play.progress=ui.moves()?0:1
    draw()
    if(!play.progress)request()
  }
  function change(dx,dy,z=1){
    if(!chart||play||!ui.active())return
    ui.stop()
    land({lon:wrap(view.lon+dx),lat:clamp(view.lat+dy,-90,90),zoom:clamp(view.zoom*z,1,4)})
  }
  function reset(){
    end()
    if(aim)view=aim
    draw()
  }
  function local(e){
    const box=canvas.getBoundingClientRect()
    return [(e.clientX-box.left)*960/box.width,(e.clientY-box.top)*920/box.height]
  }

  ui.on(canvas,'keydown',e=>{
    if(e.altKey||e.ctrlKey||e.metaKey||play)return
    const step=12/view.zoom
    switch(e.key){
      case 'ArrowUp':change(0,step);break
      case 'ArrowDown':change(0,-step);break
      case 'ArrowRight':change(step,0);break
      case 'ArrowLeft':change(-step,0);break
      case '+':case '=':change(0,0,1.32);break
      case '-':change(0,0,1/1.32);break
      case 'Home':ui.fit();break
      default:return
    }
    e.preventDefault()
  })
  ui.on(canvas,'pointerdown',e=>{
    if(play||drag||e.button!==0||e.isPrimary===false||!ui.active())return
    ui.stop()
    end()
    const [x,y]=local(e)
    canvas.setPointerCapture(e.pointerId)
    drag={view,x,y,id:e.pointerId,moved:false}
    aim=view
  })
  ui.on(canvas,'pointermove',e=>{
    if(!drag||drag.id!==e.pointerId||!ui.active())return
    const [x,y]=local(e)
    const dx=x-drag.x,dy=y-drag.y
    if(!drag.moved&&Math.hypot(dx,dy)<10)return
    drag.moved=true
    const a=drag.view
    const rate=.172/a.zoom
    aim=view={lat:clamp(a.lat+dy*rate,-90,90),lon:wrap(a.lon-dx*rate),zoom:a.zoom}
    request()
  })
  function finish(e){
    if(!drag||drag.id!==e.pointerId)return
    const {x,y,moved}=drag
    end()
    if(!moved&&e.type==='pointerup'&&ui.active()){
      const at=pick(points,x,y,focus,clamp(14400/canvas.getBoundingClientRect().width,18,47))
      if(at>=0){ui.go(at);return}
    }
    draw()
  }
  for(const type of ['pointerup','pointercancel','lostpointercapture'])ui.on(canvas,type,finish)
  return {
    open,pulse,reset,end,change,
    still(target){cache=null;return still(target)},
    dispose(){
      end()
      base.canvas.width=1
      canvas.width=960
    }
  }
}
