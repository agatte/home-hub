import { board } from '../flight/pilot.js'
import { midnightLocal } from '../post/local.js'
import { control, el } from '../post/controls.js'
import { openSky } from '../same-sky/game.js'

// The letter stays under the real game. A stamp is only issued by the
// completed stop's button. Closing any other way goes straight back to it.
export function journey(index,chart,panel,letter,paused,returned) {
  const trip=[letter.record]
  const samples=letter.source==='sample'
  let done=false
  function exit(stamp=false,failed=false) {
    if(done)return
    done=true
    returned(stamp,failed)
  }
  if(letter.progress===0) {
    let stamped=false
    const book={
      open:panel.open,
      dispose(clean){
        panel.dispose(()=>{
          clean()
          // Wait for the shared dialog to finish closing.
          queueMicrotask(()=>exit(stamped))
        })
      }
    }
    const railway={cards:samples?[]:trip,moving:()=>!paused}
    try{
      midnightLocal(index,book,railway,trip,trip[0],(_,sent=false)=>{
        stamped=sent
        panel.hide()
      },true)
    }catch{
      panel.hide()
      exit(false,true)
    }
  }else if(letter.progress===1) {
    const back=control('st-exit')
    back.title='Back to letter'
    back.setAttribute('aria-label',back.title)
    const caption=back.querySelector('span')
    if(caption)caption.textContent='Letter'
    board(index,chart,trip,samples?[]:trip,paused,(failed,stamp)=>{
      if(!el('starling',HTMLDialogElement).open)exit(stamp,failed)
    },letter.plan.pair)
  }else if(letter.progress===2) {
    // The two towns and the instant belong to this letter. Keep its three
    // stitches apart from the standalone clock, including on an early exit.
    const session=letter.session
    session.addressed=true
    session.last??={plan:letter.plan}
    openSky({
      index,samples:letter.plan.pair,session,cards:()=>[],paused,origin:'the letter',
      exit:failed=>exit(session.last?.clock===true,failed)
    })
  }else exit(false,true)
}
