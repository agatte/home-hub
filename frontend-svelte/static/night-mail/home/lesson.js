import { paper } from '../ink.js'
import { button, node } from '../post/controls.js'
import { picture } from './crease.js'

// The timeline is continuous. A jump lands on the most useful still
// inside each interval so the lesson also works with no animation.
const step=(start,still,title,text)=>({start,still,title,text})
const chapters=[
  step(0,0,'One sheet','Print on one side of US Letter paper, landscape, at actual size. Place Fig’s blue cover at the bottom right.'),
  step(1.9,3.1,'Top to bottom','Bring the top edge behind the bottom edge. Press the long crease and open flat.'),
  step(6.5,7.8,'Left to right','Bring the left edge behind the right edge. Press the short crease and open flat.'),
  step(11.1,12.6,'Two ends in','Fold both short edges back to the middle crease. Open flat. There should be eight panels.'),
  step(15.9,18,'Fold in half','Tuck the left half behind the right. Keep the sheet folded for the cut.'),
  step(19,21,'One short cut','Cut both layers from the middle of the folded edge. Follow the red line to the first crease and stop.'),
  step(22.95,26.8,'Check the slit','Open flat. Only the two middle panels should be cut. Both ends stay intact.'),
  step(28.3,29.65,'Print outside','Fold the top half behind the bottom half. Keep the pictures outside and the slit on top.'),
  step(33,36.9,'Open a diamond','Push the two short edges toward each other. Ease the slit open as you go.'),
  step(37.6,39.7,'Four wings','Keep pushing until the cut closes into a cross. Look straight down the spine.'),
  step(41,42.25,'Close the book','Press 2 against 3, 4 against 5, and 6 against 7. The cover and the stamp stay on the outside.'),
  step(46.2,49.8,'Front cover','Pinch the spine. Fig should be facing you.'),
  step(51.6,53.5,'Back cover','Find Fig in the stamp on the back. The two lines are for a dedication.'),
  step(55.5,58.6,'Yours to keep','Eight pages from one sheet. Slip it into a pocket for the journey home.')
]
const end=58.6

// No new video and no second set of page rasters. The guide borrows the
// reader's leaves until the same print dialog closes or leaves the screen.
export function lesson(steps,pages,current) {
  const list=steps.querySelector('details')
  const view=node('div','','pk-lesson')
  const select=node('select')
  select.setAttribute('aria-label','Jump to a fold')
  for(const [i,chapter] of chapters.entries()){
    select.append(node('option',(i+1)+'. '+chapter.title))
  }
  const words=node('p')
  words.setAttribute('aria-live','polite')
  const slider=node('input')
  slider.type='range'
  slider.min='0'
  slider.max=String(end)
  slider.step='0.05'
  slider.setAttribute('aria-label','Fold position')
  const back=button('Previous',()=>jump(index-1))
  back.setAttribute('aria-label','Previous fold')
  const next=button('Next',()=>jump(index+1))
  next.setAttribute('aria-label','Next fold')
  const play=button('Play',toggle,'main-btn')
  const controls=node('div','','pk-turns')
  controls.append(back,play,next)
  const desk=node('div','','pk-caption')
  desk.append(select,words,slider,controls)
  let frame=null, seconds=0, index=-1
  let c
  try {
    c=paper(848,666)
  }catch{
    // Keep the full illustrated guide if there is no room for another canvas.
    return ()=>{}
  }
  c.canvas.setAttribute('aria-hidden','true')
  view.append(c.canvas,desk)

  function pause() {
    if(frame!==null)cancelAnimationFrame(frame)
    frame=null
    play.textContent=seconds>=end?'Replay':'Play'
  }
  function release() {
    pause()
    c.canvas.width=c.canvas.height=1
  }
  function show(at) {
    if(!current()||steps.hidden||view.hidden)return false
    try {
      picture(c,at,pages)
    }catch{
      release()
      view.hidden=true
      list.open=true
      list.querySelector('summary').focus()
      return false
    }
    seconds=at
    slider.value=String(at)
    let chapter=0
    while(chapters[chapter+1]?.start<=at)chapter++
    slider.setAttribute('aria-valuetext',chapters[chapter].title+', '+at.toFixed(1)+' seconds')
    if(index!==chapter){
      index=chapter
      select.selectedIndex=index
      words.textContent=chapters[index].text
      back.setAttribute('aria-disabled',String(index===0))
      next.setAttribute('aria-disabled',String(index===chapters.length-1))
    }
    return true
  }
  function seek(at) {
    if(show(at))pause()
  }
  function jump(i) {
    if(chapters[i])seek(chapters[i].still)
  }
  function toggle() {
    if(frame!==null)return pause()
    if(!current()||steps.hidden||view.hidden)return
    if(seconds>=end&&!show(0))return
    play.textContent='Pause'
    const start=performance.now()-seconds*1000
    function queue() {
      const id=requestAnimationFrame(now=>{
        if(frame!==id)return
        if(!current()||steps.hidden)return pause()
        const t=Math.min(end,Math.max(seconds,(now-start)/1000))
        if(t>=end||Math.floor(t*24)>Math.floor(seconds*24)){
          if(!show(t)||t>=end)return pause()
        }
        queue()
      })
      frame=id
    }
    queue()
  }
  steps.prepend(view)
  list.open=false
  list.ontoggle=()=>{if(list.open)pause()}
  select.onpointerdown=pause
  select.onkeydown=pause
  slider.onpointerdown=pause
  slider.oninput=()=>seek(slider.valueAsNumber)
  select.onchange=()=>jump(select.selectedIndex)
  current.signal.addEventListener('abort',release,{once:true})
  show(0)
  return pause
}
