import { button, control, el, node, on, save, say } from './controls.js'
import { calendar, channels, details, saveBook } from './directory.js'
import { blocks, flat, floors, square } from './windows.js'
import { openPicture } from './book-png.js'

function align(item,x,y,width,height) {
  const pct=n=>n*100/square+'%'
  Object.assign(item.style,{left:pct(x),top:pct(y),width:pct(width),height:pct(height)})
}

// Sail only the data recovered from the exported PNG. The outlined flat
// is at the same address in the saved city as in the game.
function visit(index,records,pos,depart,board) {
  const picker=el('flat-number',HTMLSelectElement)
  const n=floors(records.length)
  function select(i) {
    pos=i
    picker.selectedIndex=i
    const r=records[i]
    const room=el('choose-flat')
    const {x,y,pitch}=flat(i,n)
    align(room,x-2,y-2,10*pitch+4,16*pitch+4)
    room.hidden=false
    const channel=channels[r.kind]
    const info=details(index,r)
    say('stamp-number',index.get(r.site).label)
    say('stamp-trip',r.date?'Trip · '+calendar(r.date):'Undated trip')
    const when=r.time!=null?'Reading · '+info.line:info.line
    say('stamp-detail',channel.label+' · '+info.title+'\n'+when)
  }

  for(const [i,r] of records.entries()){
    const option=node('option')
    option.textContent=(i+1)+' · '+index.get(r.site).label+' · '+channels[r.kind].title
    picker.append(option)
  }
  picker.onchange=()=>select(picker.selectedIndex)
  for(const [i,{x,y}] of blocks.entries()) {
    if(i>=records.length)break
    const b=button('',()=>{
      // Repeated taps on a busy building visit its remaining cards in order.
      const next=pos%8===i && pos+8<records.length ? pos+8 : i
      select(next)
    },'visit-house')
    const count=1+Math.floor((records.length-1-i)/8)
    const description=count===1?index.get(records[i].site).label:count+' cards'
    b.setAttribute('aria-label','Building '+(i+1)+' · '+description)
    align(b,x-17,y-27,274,431)
    el('city').append(b)
  }
  on('sail-window',()=>depart(records[pos],pos))
  const ride=()=>board(records[pos])
  const train=button('',ride,'visit-house take-train')
  train.tabIndex=-1
  train.setAttribute('aria-hidden','true')
  train.title='Ride the Midnight Local'
  el('city').append(train)
  on('ride-window',ride)
  select(pos)
  el('try-window').hidden=false
}

export function printShop(index,panel,desk,back,confirm,position=0,rideNow=false) {
  const demo=!desk.cards.length
  const records=[...(demo?desk.samples:desk.cards)]
  const source=saveBook(records)
  const active=panel.open(demo?'A sample picture book':'Your picture book','picture-proof',true)
  const collect=control('collect-print')
  on('to-book',back)
  say('collect-print',demo?'Save example PNG':'Save private PNG')
  say('ink-warning',demo?'A sample trip. Your travel book stays separate. To add these cards, open the original PNG in Receive.':
    'Keep this PNG private. Its windows hold every place, date and reading. Reopen the original file in Receive.')
  async function prepare(){
    try {
      const {pictureBook}=await import('./picture-book.js')
      if(!active())return
      const canvas=pictureBook(index,records)
      canvas.setAttribute('role','img')
      canvas.setAttribute('aria-label','The lights we kept. Map and train above the water. The buildings carry your postcards.')
      el('city').prepend(canvas)
      panel.dispose(()=>{ canvas.width=1 })
      say('press-state','Reading back the painted windows…')
      const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'))
      if(!active())return
      if(!blob)throw new Error()
      const cards=await openPicture(index,blob)
      if(!active())return
      if(saveBook(cards)!==source)throw new Error()
      say('press-state',cards.length+(cards.length===1?' card':' cards')+' read back from the windows')
      async function board(first){
        const restore=i=>printShop(index,panel,desk,back,confirm,i)
        let boarding=false
        try{
          const {midnightLocal}=await import('./local.js')
          if(!active())return
          boarding=true
          midnightLocal(index,panel,desk,cards,first,restore)
        }catch{
          // A failed canvas allocation can happen after the dialog changed.
          // A late import, on the other hand, must never reopen a closed book.
          if(!active()){
            if(!boarding)return
            restore(cards.indexOf(first))
          }
          say('notice','The train couldn’t open. Your picture book is still here.')
        }
      }
      const pos=Math.min(position,cards.length-1)
      visit(index,cards,pos,(card,i)=>{
        desk.sail([card],()=>printShop(index,panel,desk,back,confirm,i))
      },board)
      if(rideNow)void board(cards[pos])
      collect.disabled=false
      collect.onclick=()=>{
        if(!active()||(!demo && saveBook(desk.cards)!==source))return
        try {
          save(blob,demo?'Night Mail - Sample picture book.png':'Night Mail - Private picture book.png')
          if(demo)say('notice','Check Downloads for your sample picture book.')
          else confirm(source,'picture book')
        }catch{
          say('notice',demo?'The sample couldn’t be saved. Your travel book is unchanged.':
            'The picture could not be saved. Try Save book for a JSON copy.')
        }
      }
    }catch{
      if(active()){
        say('press-state',demo?'The sample couldn’t be checked here. You can still go back and choose a place.':
          'The windows couldn’t be checked here. Go back to use Save book for a JSON copy.')
        el('ink-warning').hidden=true
        collect.hidden=true
      }
    }
  }
  const frame=requestAnimationFrame(prepare)
  panel.dispose(()=>cancelAnimationFrame(frame))
}
