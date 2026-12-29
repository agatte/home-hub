import { line, paper, rect, star } from '../ink.js'
import { encode, letterCode, paintLetter, readAddress, readWindows } from '../post/code.js'
import { button, node, save } from '../post/controls.js'
import { calendar, channels, details } from '../post/directory.js'
import { decode36, encode36 } from '../post/radio.js'
import { room } from './den.js'
import { envelope } from './marks.js'
import { address, band } from './postbag.js'

// Only the two endpoints and one LP1 travel in a signal. Rebuild the sky,
// dial and story from trusted local data in a separate session. The recipient
// gets to tune the last stage without changing a letter already on the desk.
export function receiveLetter(index,record,site) {
  const to=index.get(site)
  if(!to||to.region)throw new Error('Unknown destination')
  const copy=address(index,record,to,'received')
  copy.progress=3
  return copy
}

export function dialPicture(letter) {
  const c=paper(320,240)
  const [a,b]=letter.plan.pair
  const milk='#ffe7a6',mint='#afffed'
  rect(c,'#0d2033',0,0,320,240)
  c.save()
  c.beginPath()
  c.rect(0,0,178,175)
  c.clip()
  c.scale(178/748,178/748)
  c.translate(-44,0)
  // A reprint from the code has the same sunrise as the outgoing picture.
  room({...letter,progress:3,opened:true,step:letter.station.channel})(c,2.7)
  c.restore()
  rect(c,'#ffd38d',178,0,2,175)
  const label=(s,words,y,color)=>{
    c.fillStyle=color
    c.font='bold '+s+'px Georgia,serif'
    c.textAlign='center'
    c.fillText(words,250,y,122)
  }
  label(16,'NIGHT MAIL',25,mint)
  line(c,milk,1,[197,35,239,35])
  star(c,250,35,5,milk)
  line(c,milk,1,[261,35,303,35])
  label(25,a.state.ab+' – '+b.state.ab,65,milk)
  envelope(c,249,104,.46,-.12)
  label(19,band(letter.station.channel),159,mint)
  paintLetter(c,letter.code,b.site)
  return c.getImageData(0,0,320,240)
}

export function signalFor(letter,picture) {
  const wav=encode36(picture.data)
  const pixels=decode36(wav.buffer)
  const card=readWindows(pixels)
  if(!card||encode(card)!==letter.code||readAddress(pixels,letter.code)!==letter.plan.pair[1].site)
    throw new Error('The letter lost a window.')
  return {pixels,wav}
}

export function radioDesk(letter,index,show,note,back) {
  if(!letter.opened)return
  const {record}=letter
  const {title,line}=details(index,record)
  const [from,to]=letter.plan.pair
  const route=from.label+' → '+to.label
  const picture=dialPicture(letter)
  const view=node('canvas')
  view.width=320
  view.height=240
  const c=view.getContext('2d')
  if(!c)throw new Error('The preview needs a canvas.')
  c.putImageData(picture,0,0)
  view.setAttribute('role','img')
  view.setAttribute('aria-label','Fig on the wireless. Seven rows of light carry your letter from '+from.label+' to '+to.label+'.')
  const code=node('textarea')
  code.rows=2
  code.readOnly=true
  code.autocomplete='off'
  code.spellcheck=false
  code.value=letterCode(letter.code,to.site)
  code.onclick=()=>code.select()
  const label=node('label','Letter code')
  label.append(code)
  const plan=node('div','','lh-signal')
  const place=index.get(record.site)
  const recap=[place.region?place.label:'',calendar(record.date),channels[record.kind].title,title,line].filter(Boolean)
  const controls=node('div','','lh-actions')
  let timer
  const download=button('Save WAV',()=>{
    if(!current()||download.disabled)return
    download.disabled=true
    note('Encoding seven rows of light…')
    timer=setTimeout(()=>{
      if(!current())return
      try {
        const {wav,pixels}=signalFor(letter,picture)
        c.putImageData(new ImageData(pixels,320,240),0,0)
        save(new Blob([wav],{type:'audio/wav'}),'Night Mail - Radio letter.wav')
        note('Decoded both addresses. Check Downloads for your WAV.')
      }catch{
        note('Couldn’t save the signal. You can still use the letter code.')
      }finally{
        download.disabled=false
      }
    },32)
  },'main-btn')
  controls.append(button('Back to print',()=>{if(current()&&!download.disabled)back()}),download)
  plan.append(view,node('strong',route),
    node('p','Original postcard · '+recap.join(' · ')),
    node('p','Anyone with the code or WAV can read both places, the trip date if set and the full postcard reading. Keep them private.'),
    label,controls,
    node('p','On another copy, choose Map → Receive. Type the code or open the original WAV under Radio signal. Nothing is sent or played.'))
  const current=show('Radio letter',plan)
  current.signal.addEventListener('abort',()=>{
    clearTimeout(timer)
    view.width=view.height=1
    code.value=''
    picture.data.fill(0)
  },{once:true})
}
