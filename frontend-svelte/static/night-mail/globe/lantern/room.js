import { control, el, node, save, say } from '../../post/controls.js'
import { windows, panels } from './set.js'
import { turntable } from './stage.js'
import { message, note } from './gift.js'
import { modelPDF } from './paper.js'

const key=k=>control('tl-'+k)
const write=(id,text)=>say('tl-'+id,text)

// This room is a view of the current globe, without its own book,
// location state or permission to change the caught passes.
export function lantern(index,sites,chart,start,ui){
  const room=el('tl-room',HTMLDialogElement)
  const canvas=el('tl-print',HTMLCanvasElement)
  const groups=el('tl-select',HTMLSelectElement)
  const life=new AbortController(),{signal}=life
  const alive=()=>room.open&&!signal.aborted&&ui.awake()
  let stage,page,faces,chosen,insert,printID=0
  const titles=el('tl-titles')
  function dispose(){
    if(signal.aborted)return
    life.abort()
    printID++
    stage?.dispose()
    if(room.open)room.close()
    groups.replaceChildren()
    titles.replaceChildren(el('tl-place'))
    for(const name of ['place','note','part','kind','hint','news'])write(name,'')
    canvas.setAttribute('aria-label','Paper lantern')
    faces=page=chosen=stage=insert=null
  }
  function fail(){
    dispose()
    ui.fail()
  }
  function on(target,kind,fn){
    target.addEventListener(kind,e=>{
      if(signal.aborted)return
      try{fn(e)}catch{fail()}
    },{signal})
  }
  const listen=(id,fn)=>on(key(id),'click',()=>{if(alive())fn()})
  function present(slot,flat,playing,looking){
    const p=page.pieces[slot]
    chosen=p.pos
    const scene=p.pos==null
    const title=scene?'Fig at the lake':sites[p.pos].label
    const badge=scene?'Moonlit panel':p.lit?'Star caught':'Crescent moon'
    write('place',looking?'A note from Fig':flat?'On the sheet':title)
    write('note',looking?message(1+page.base/6).join(' '):flat?'Tap any panel to fold it to the front.':
      'Window '+(slot+1)+' of 6   ·   '+badge)
    write('fold',flat?'Fold up':'Unfold')
    write('play',playing?'Stop turning':ui.moves()?'Turn once':'Other side')
    write('pass',p.lit?'View pass':'Catch a star')
    const noPass=scene||flat||!index.db.orbit
    key('pass').hidden=noPass
    key('peek').hidden=flat||!insert
    write('peek',looking?'Back to windows':'Look inside')
    el('tl-turn').hidden=flat||looking
    el('tl-pair').hidden=looking
    el('tl-pair').classList.toggle('tl-alone',noPass)
    const names=page.pieces.map(p=>p.pos==null?'Fig at the lake':sites[p.pos].label)
    canvas.setAttribute('aria-label',looking?'A note on the table. Press Enter to lower the lantern.':(flat?'Unfolded panels. ':'Lantern facing '+title+'. ')+
      names.join(' • ')+'. Use left and right arrows to turn.')
  }
  function clearPrint(){
    printID++
    key('save').disabled=false
    write('news','')
  }
  function load(position){
    clearPrint()
    page=windows(index,sites,chart,position)
    const n=page.base/6+1
    write('part','Lantern '+n+' of '+page.total)
    write('kind',ui.sample?'Sample trip':'My trip')
    const lit=page.pieces.filter(p=>p.lit).length
    insert=lit===page.count?note(n):null
    write('hint',insert?'All the windows are lit. Fig left something for you inside. It’s on your print too.':
      index.db.orbit?lit+' of '+page.count+' lit. Catch a pass over each stop to turn its moon into a star and look inside.':
        'Each stop gets its state stamp. Fig fills the spaces between stops.')
    // Stack invisible copies of the six captions under the live one.
    // This fixes the control positions across short and long town names,
    // even when text zoom or a narrow screen changes the line breaks.
    titles.replaceChildren(el('tl-place'))
    for(const p of page.pieces){
      const s=node('span',p.pos==null?'Fig at the lake':sites[p.pos].label)
      s.setAttribute('aria-hidden','true')
      titles.append(s)
    }
    groups.selectedIndex=n-1
    faces=panels(page.pieces)
    stage.load(faces,page.front,insert)
  }
  async function print(){
    if(key('save').disabled)return
    const id=++printID
    try{
      stage.settle()
      key('save').disabled=true
      write('news','Preparing the sheet…')
      const pdf=await modelPDF(faces,ui.sample,1+page.base/6,page.total,insert)
      if(id!==printID||!alive())return
      save(pdf,'Night Mail - Travel lantern '+(1+page.base/6)+'.pdf')
      write('news','Check Downloads for the model. Cut around the strip and keep the tab.')
    }catch{
      if(id===printID&&alive())write('news','The press couldn’t finish this sheet. Your book is safe.')
    }finally{
      if(id===printID)key('save').disabled=false
    }
  }
  try{
    stage=turntable(canvas,{on,active:alive,fail,moves:ui.moves,present})
    el('tl-groups').hidden=sites.length<=6
    for(let i=0;i<sites.length;i+=6){
      const n=Math.min(i+6,sites.length)
      groups.append(node('option',(1+i/6)+'   /   '+(i+1)+'–'+n+' · '+sites[i].label))
    }
    on(groups,'change',()=>{
      if(alive()&&groups.selectedIndex>=0)load(groups.selectedIndex*6)
    })
    listen('left',()=>stage.step(-1))
    listen('right',()=>stage.step(1))
    listen('play',()=>stage.play())
    listen('fold',()=>stage.open())
    listen('peek',()=>stage.peek())
    listen('pass',()=>{
      if(chosen!=null)ui.close(chosen)
    })
    listen('save',print)
    listen('exit',()=>ui.close())
    on(room,'cancel',e=>{e.preventDefault();e.stopPropagation();ui.close()})
    room.showModal()
    room.scrollTop=0
    load(start)
  }catch(error){
    dispose()
    throw error
  }
  return {dispose,rest(){clearPrint();stage?.settle()}}
}
