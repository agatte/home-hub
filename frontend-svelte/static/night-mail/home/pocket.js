import { line, paper, rect, shape, star } from '../ink.js'
import { editions } from '../album/registers.js'
import { button, node, save } from '../post/controls.js'
import { timestamp } from '../post/directory.js'
import { paintBook } from './art.js'
import { fold } from './fold.js'
import { lesson } from './lesson.js'
import { band, story } from './postbag.js'

// Each leaf carries consecutive pages. In a narrow window move the binding
// as well, so the whole page can be read without zooming.
export function facing(page,single) {
  const turn=Math.floor((page+1)/2)
  const left=single?page:Math.max(0,turn*2-1)
  const right=single?page:Math.min(7,turn*2)
  const shift=left===right?(page%2?25:-25):0
  return {left,right,shift,turn}
}

function transcript(letter,print) {
  const {pair,time,threads}=letter.plan
  return [
    'Night Mail. A Letter Home. Fig, a cat in a blue bow tie, sits on a radio below the moon.',
    'The keeper. Posted in '+pair[0].label+'. Dear Captain, Fig has been sleeping on the wireless ever since you left. Tonight he tapped out a letter. It’s addressed to you. — Nell.',
    'Midnight Local. “I punched it twice. Once for you and once for whatever’s purring in the envelope.” — The conductor.',
    'The Starling. An airship over '+pair[0].label+'. “A little white paw rubbed off the address above the clouds.”',
    'Same sky. '+pair[1].label+'. We stitched it back in stars. '+threads.map(t=>t.name).join(', ')+'. '+timestamp(time)+'.',
    'The wireless. In the last town, a small amber light came on. '+pair[1].label+'. '+letter.station.id+', '+band(letter.station.channel)+' MHz. Weather radio directory.',
    'The reply. '+story(letter).join(' '),
    'Back cover. Find Fig in the '+print.title+' stamp. Write a dedication on the lines below it.'
  ]
}

function diagram(i) {
  const c=paper(172,112,2)
  const ink='#152f47',cream='#ffedc8',ruby='#a63126',green='#7adcca'
  if(i<=1){
    rect(c,cream,22,6,128,100)
    c.setLineDash([3,3])
    for(const x of [54,86,118])line(c,ink,1,[x,6,x,106])
    line(c,ink,1,[22,56,150,56])
    c.setLineDash([])
    if(i===1) {
      line(c,ruby,3.5,[54,56,118,56])
      for(const x of [54,118])line(c,ruby,2,[x,52,x,60])
    }
    rect(c,ink,121,60,26,42)
    star(c,134,79,8,cream)
  }else if(i===2){
    const a=[56,50,86,25,116,50,86,75]
    for(let j=0;j<8;j+=2){
      const [x,y]=a.slice(j,j+2), u=a[(j+2)%8], v=a[(j+3)%8]
      shape(c,j===2||j===4?cream:'#d99349',[x,y,u,v,u,v+19,x,y+19])
    }
    rect(c,cream,20,50,36,19)
    rect(c,cream,116,50,36,19)
    shape(c,ink,a)
    line(c,'#ffdda1',2,[...a,a[0],a[1]])
    for(const [x,d] of [[18,1],[154,-1]]){
      line(c,green,3,[x,84,x+27*d,84])
      line(c,green,3,[x+21*d,78,x+27*d,84,x+21*d,90])
    }
  }else {
    for(let j=3;j>=0;j--){
      rect(c,cream,54+j*3,7+j*2,61,93)
      line(c,ink,1,[114+j*3,7+j*2,114+j*3,100+j*2,54+j*3,100+j*2])
    }
    rect(c,ink,60,13,49,81)
    star(c,84,50,16,cream)
    line(c,cream,2,[69,79,99,79])
  }
  c.canvas.setAttribute('aria-hidden','true')
  return c.canvas
}

function instructions() {
  const holder=node('ol','','pk-cards')
  const steps=[
    ['Make eight panels','Print one side of US Letter, landscape, at actual size. Fold top to bottom, then unfold. Fold left to right and unfold. Bring each short edge to the center crease and open flat.'],
    ['Cut the red line','Fold left to right again. Cut from the middle of the folded edge along the crease to the first vertical crease. Open flat. Only the middle two panels should be slit.'],
    ['Open a diamond','Fold the top half behind the bottom half, pictures outside and slit on top. Push the short ends together. The slit opens into a diamond, then closes into a cross.'],
    ['Give Fig the cover','Keep the blue cover facing you. Bring pages 2 and 3 face to face, then 4 and 5, then 6 and 7. The stamp goes on the back. Pinch the spine.']
  ]
  for(const [i,[label,copy]] of steps.entries()){
    const row=node('li')
    const item=node('div')
    item.append(node('strong',(i+1)+'. '+label),node('p',copy))
    row.append(diagram(i),item)
    holder.append(row)
  }
  const guide=node('div','','pk-steps')
  const all=node('details')
  all.open=true
  all.append(node('summary','Four steps on one page'),holder)
  guide.append(all)
  guide.setAttribute('role','group')
  return guide
}

export function read(index,letter,show,note,paused) {
  const destination=letter.plan.pair[1].state.ab
  const print=editions(index,[]).all.find(p=>p.ab===destination)
  const pages=paintBook(letter,print)
  const paragraphs=transcript(letter,print)
  readerBook({pages,paragraphs,show,note,paused,
    filename:'Night Mail - Pocket book.pdf',
    caption:'One sheet · US Letter. The PDF shows both towns, sky date, stars and station.'})
}

export function readerBook({pages,paragraphs,show,note,paused,filename,caption}) {
  const single=matchMedia('(max-width: 660px)')
  const panel=node('div','','lh-pocket')
  const reader=node('div','','pk-reader')
  const stage=node('div','','pk-frame')
  const binding=node('div','','pk-binding')
  const leaves=[]
  for(let i=0;i<4;i++){
    const leaf=node('div','','pk-leaf')
    leaf.append(pages[i*2],pages[i*2+1])
    binding.append(leaf)
    leaves.push(leaf)
  }
  stage.append(binding)
  stage.setAttribute('aria-hidden','true')
  stage.classList.toggle('pk-still',paused)
  const turns=node('div','','pk-turns')
  const number=node('span')
  number.setAttribute('aria-live','polite')
  const previous=button('Previous',()=>move(-1)),next=button('Next',()=>move(1))
  turns.append(previous,number,next)
  const text=node('details','','pk-text')
  const reading=node('div')
  reading.setAttribute('aria-live','polite')
  text.append(node('summary','Read as text'),reading)
  reader.append(stage,turns,text)
  const steps=instructions()
  steps.tabIndex=reader.tabIndex=-1
  steps.setAttribute('aria-label','How to fold the book')
  reader.setAttribute('role','group')
  steps.hidden=true
  const tools=node('div','','lh-actions')
  let pauseLesson=null
  const guide=button('How to fold',()=>{
    if(!current())return
    reader.hidden=!reader.hidden
    steps.hidden=!reader.hidden
    if(reader.hidden&&!pauseLesson){
      pauseLesson=lesson(steps,pages,current)
    }else pauseLesson?.()
    guide.textContent=reader.hidden?'Back to reading':'How to fold'
    const visible=reader.hidden?steps:reader
    visible.focus({preventScroll:true})
    panel.closest('dialog')?.scrollTo?.(0,0)
  })
  const download=button('Save PDF',async()=>{
    if(!current()||download.disabled)return
    download.disabled=true
    note('Preparing the sheet…')
    try {
      const pdf=await fold(pages)
      if(current()) {
        save(pdf,filename)
        note('PDF ready. Check your downloads.')
      }
    }catch{
      if(current())note('Couldn’t save this book. You can still read it here.')
    }finally{
      if(current())download.disabled=false
    }
  },'main-btn')
  tools.append(guide,download)
  panel.append(reader,steps,tools,node('p',caption))
  const current=show('Pocket book',panel)
  let page=0, start=null
  function paint() {
    const {turn,shift,left,right}=facing(page,single.matches)
    stage.classList.toggle('pk-single',single.matches)
    binding.style.transform='translateX('+shift+'%)'
    for(const [i,leaf] of leaves.entries()){
      leaf.style.zIndex=String(i<turn?i+1:4-i)
      leaf.classList.toggle('pk-over',i<turn)
    }
    number.textContent=left===0?'Cover':right===7?'Back cover':
      left===right?'Page '+(page+1)+' of 8':'Pages '+(left+1)+'–'+(right+1)
    reader.setAttribute('aria-label',number.textContent)
    previous.setAttribute('aria-disabled',String(left===0))
    next.setAttribute('aria-disabled',String(right===7))
    reading.replaceChildren(...paragraphs.slice(left,right+1).map(t=>node('p',t)))
  }
  function move(direction) {
    if(!current()||reader.hidden)return
    const {left,right}=facing(page,single.matches)
    const target=direction<0?left-1:right+1
    if(target<0||target>=pages.length)return
    page=target
    paint()
  }
  stage.onpointerdown=e=>{
    if(e.isPrimary&&e.button===0){
      start={id:e.pointerId,x:e.clientX,y:e.clientY}
      stage.setPointerCapture(e.pointerId)
    }
  }
  stage.onpointercancel=()=>{start=null}
  stage.onpointerup=e=>{
    if(e.pointerId!==start?.id)return
    const dx=e.clientX-start.x, dy=e.clientY-start.y
    start=null
    if(Math.abs(dx)>26&&Math.abs(dx)>Math.abs(dy))move(dx<0?1:-1)
    else if(Math.hypot(dx,dy)<=8){
      const r=stage.getBoundingClientRect()
      const {turn}=facing(page,single.matches)
      move(turn===4||turn!==0&&e.clientX<r.left+r.width*(single.matches ? .28 : .5)?-1:1)
    }
  }
  const opt={signal:current.signal}
  panel.closest('dialog')?.addEventListener('keydown',e=>{
    if(!current()||reader.hidden||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey)return
    if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
      e.preventDefault()
      move(e.key==='ArrowLeft'?-1:1)
    }
  },opt)
  single.addEventListener('change',paint,opt)
  current.signal.addEventListener('abort',()=>{
    for(const p of pages)p.width=p.height=1
  },{once:true})
  paint()
}
