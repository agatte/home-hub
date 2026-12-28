import { paper } from '../ink.js'
import { chooseFile, control, el, say } from '../post/controls.js'
import { pass } from './pass.js'
import { height, readCard, station, width } from './punch.js'

// Keep one full-size original for export. The two small halves can stack on a
// phone without shrinking the lettering. Only our own drawing goes on screen.
function preview(root, image) {
  const halves=[0,1].map(i=>{
    const c=paper(width/2,height)
    c.drawImage(image,-i*width/2,0)
    return c.canvas
  })
  root.replaceChildren(...halves)
}

export function counter({ signal, finds, more, changed }) {
  const card=el('punch-card'), open=control('pass-open'), play=control('pass-play')
  let image=null, actor=0
  function draw() {
    const { title,next }=station(finds.size)
    const count=finds.size+' of 51'
    const report=title+' · '+count+' found.'
    say('pass-progress',next?report+(finds.size?' Next portrait at '+next+'.':' Find Fig to earn your first star.'):
      '“I looked for you in fifty-one places, too. You were always just on the other side of the paper.” — Fig')
    play.textContent=next?'Find Fig':'See all 51'
    card.setAttribute('aria-label','Fig’s pilot portrait. '+report+' '+Array.from(finds).sort().join(', '))
    image=pass(finds)
    preview(card,image)
  }

  function dismiss() {
    actor++
    image=null
    card.replaceChildren()
    say('pass-progress','')
  }
  function show() {
    const supported=typeof createImageBitmap==='function'
    open.disabled=!supported
    try{
      draw()
      if(!supported)say('drawer-outcome','This browser can’t open or save a pass. You can still play.')
    }catch{
      image=null
      card.replaceChildren()
      card.removeAttribute('aria-label')
      say('drawer-outcome','The portrait couldn’t be printed here. You can still play.')
    }
    return !!image && supported
  }
  function receive(){
    const id=++actor
    const current=()=>!signal.aborted && actor===id
    chooseFile('image/png,.png',async file=>{
      open.disabled=true
      say('drawer-outcome','Checking the stars on your pass…')
      try{
        const codes=await readCard(file)
        if(!current())return
        const before=finds.size
        for(const ab of codes)finds.add(ab)
        const added=finds.size-before
        if(added){
          const ready=show()
          changed(ready)
          if(!ready)return
        }
        say('drawer-outcome',added?'Added '+added+(added===1?' find.':' finds.'):'You have every find on this pass.')
      }catch{
        if(current())say('drawer-outcome','Choose the original collector’s pass PNG from Save pass.')
      }finally{
        if(current())open.disabled=false
      }
    },current)
  }
  open.addEventListener('click',receive,{signal})
  play.addEventListener('click',more,{signal})
  return { show, dismiss, canvas:()=>image }
}

// Read the actual PNG before offering it as a way to keep progress.
export async function checkPass(blob, finds) {
  const codes=await readCard(blob)
  if(codes.length!==finds.size || codes.some(k=>!finds.has(k)))throw new Error('Incomplete pass.')
}
