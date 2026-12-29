import { clamp, paper, smooth } from '../ink.js'
import { control, drawing, el, on, saveImage, say, symbol } from '../post/controls.js'
import { height, parcelArt, width } from './parcel-art.js'

// Nothing in this panel reads or changes the travel book. Opening a parcel
// from a link and opening one after a long trip have the same first frame.
export function openParcel(panel, moving) {
  const current = panel.open('A parcel from home','parcel-page',true)
  const reduced = matchMedia('(prefers-reduced-motion: reduce)')
  let frame = 0
  panel.dispose(() => {
    cancelAnimationFrame(frame)
    document.removeEventListener('visibilitychange',animate)
    reduced.removeEventListener('change',preference)
  })

  const picture = control('parcel-picture')
  const pause = control('parcel-motion')
  let open = false, leaning = false, left = false
  let elapsed = 0, last = 0, unwrapped = 0, pet = 1, aim = 0
  let lean = 0, roll = 0, gaze = 0
  let paused = !moving || reduced.matches
  let paint, ctx

  function pose() {
    return { open: unwrapped, lean: smooth(lean), time: elapsed, pet,
      roll: smooth(roll), gaze }
  }

  function failed() {
    cancelAnimationFrame(frame)
    if(!current())return
    picture.hidden = el('parcel-actions').hidden = true
    say('notice','The picture couldn’t open. Close the parcel to return to your map.')
  }

  function draw() {
    try { paint(ctx,pose()) }
    catch { failed() }
  }

  // Keep the roll reversible. Looking, blinking and reaching need no timers.
  function step(ms) {
    if(!current() || paused || document.hidden || picture.hidden)return
    if(!last || ms-last>=1000/30-1) {
      const dt = last ? clamp((ms-last)/1000,0,.12) : 0
      last = ms
      elapsed += dt
      unwrapped = open ? clamp(unwrapped+dt/1.68) : 0
      pet = clamp(pet+dt/1.25)
      lean = clamp(lean+(leaning?1:-1)*dt/.85)
      roll = clamp(roll+(left?1:-1)*dt/1.12)
      const follow = roll>0 && roll<1 ? 1-2*smooth(roll) : aim
      gaze += (follow-gaze)*Math.min(dt*12,1)
      draw()
    }
    if(!picture.hidden)frame = requestAnimationFrame(step)
  }

  function settle() {
    unwrapped = Number(open)
    lean = Number(leaning)
    roll = Number(left)
    pet = 1
    gaze = aim = 0
  }

  function animate() {
    cancelAnimationFrame(frame)
    last = 0
    if(current() && !paused && !document.hidden && !picture.hidden)
      frame = requestAnimationFrame(step)
  }

  function motion() {
    const title = paused ? 'Play animation' : 'Pause animation'
    pause.title = title
    pause.setAttribute('aria-label',title)
    pause.replaceChildren(symbol(paused?'play':'pause'))
    if(paused)settle()
    draw()
    animate()
  }
  function preference() {
    if(reduced.matches) {
      paused = true
      motion()
    }
  }

  function update(description) {
    if(paused)settle()
    const action = open ? 'Pet Fig' : 'Untie the ribbon'
    say('parcel-action',action)
    picture.setAttribute('aria-label',action)
    for(const id of ['parcel-yarn','parcel-print','parcel-wrap'])el(id).hidden=!open
    say('parcel-story',description)
    draw()
  }

  function unwrap() {
    if(!open) {
      open = true
      update('Fig, a gray tabby, peers over the edge. Pet him to read his note.')
    } else {
      unwrapped = 1
      pet = 0
      leaning = !leaning
      update(leaning?'Fig tilts his head. “You take the trip. I’ll take the box.”':
        'Fig sits up and rests both paws on the edge.')
    }
  }
  function bat() {
    unwrapped = 1
    left = !left
    update(left?'Fig nudges the yarn to the left.':'Fig bats the yarn back to the right.')
  }

  try {
    ctx = drawing('parcel-scene',{alpha:false})
    const size = Math.max(1,Math.min(1.5,(ctx.canvas.clientWidth||width)*devicePixelRatio/width))
    ctx.canvas.width = Math.round(width*size)
    ctx.canvas.height = Math.round(height*size)
    ctx.scale(ctx.canvas.width/width,ctx.canvas.height/height)
    paint = parcelArt(size)
  } catch { failed(); return }

  on('parcel-action',unwrap)
  on('parcel-yarn',bat)
  on('parcel-wrap',()=>{
    open = leaning = left = false
    settle()
    update('The ribbon is tied again.')
    control('parcel-action').focus({preventScroll:true})
  })
  on('parcel-motion',()=>{ paused=!paused; motion() })
  on('parcel-print',()=>{
    // A settled portrait, even if the shutter catches him mid-blink.
    try {
      const print = paper(width,height,2)
      paint(print,{open:1,lean:Number(leaning),roll:Number(left)})
      saveImage(print.canvas,'Night Mail - A parcel from home')
    } catch { say('notice','Couldn’t make the print. Try again with a fresh copy.') }
  })
  const point = e=>{
    const b = ctx.canvas.getBoundingClientRect()
    return [(e.clientX-b.left)/b.width*width-width/2,(e.clientY-b.top)/b.height*height]
  }
  picture.onclick = e=>{
    if(open && e.detail) {
      const [x,y] = point(e)
      const u = smooth(roll)
      if(Math.hypot(x-314*(1-2*u),y-594-39*Math.sin(u*Math.PI))<82){
        bat()
        return
      }
    }
    unwrap()
  }
  picture.onpointermove = e=>{
    if(!paused && open)aim=clamp(point(e)[0]/260,-1,1)
  }
  picture.onpointerleave = ()=>{aim=0}
  document.addEventListener('visibilitychange',animate)
  reduced.addEventListener('change',preference)
  motion()
}
