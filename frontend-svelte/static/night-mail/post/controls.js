// Shared tab controls. The hosted owner save is separate from file downloads.
/** @template {HTMLElement} T
 * @param {string} name
 * @param {new () => T} [type]
 */
export function el(name, type) {
  const item = document.getElementById(name)
  if (!item || (type && !(item instanceof type))) throw new Error('Missing control ' + name)
  return /** @type {T} */ (item)
}

export const control = name => el(name, HTMLButtonElement)
export const isOpen = () => el('window', HTMLDialogElement).open || el('ferry', HTMLDialogElement).open
  || !!document.getElementById('homebound')?.hasAttribute('open')
  || !!document.getElementById('sorting-car')?.hasAttribute('open')
  || !!document.getElementById('night-globe')?.hasAttribute('open')
  || !!document.getElementById('same-sky')?.hasAttribute('open')
  || !!document.getElementById('album')?.hasAttribute('open')
  || !!document.getElementById('watch')?.hasAttribute('open') || !!document.getElementById('starling')?.hasAttribute('open')
/** @param {CanvasRenderingContext2DSettings} [options] */
export function drawing(name, options = {}) {
  const ctx = el(name, HTMLCanvasElement).getContext('2d', options)
  if (!(ctx instanceof CanvasRenderingContext2D)) throw new Error('Canvas unavailable')
  return ctx
}

export const say = (id, words) => { el(id).textContent=words }
export const on = (id, fn) => { el(id).onclick=fn }
/** @template {keyof HTMLElementTagNameMap} T
 * @param {T} tag
 * @param {string|number} [label]
 */
export const node = (tag, label, style='') => {
  const item = document.createElement(tag)
  if(label!=null)item.textContent=String(label)
  if(style)item.className=style
  return item
}
export function button(label, fn, style='') {
  const b=node('button',label,style)
  b.type='button'
  b.onclick=fn
  return b
}
export function symbol(id) {
  const ns='http://www.w3.org/2000/svg'
  const svg=document.createElementNS(ns,'svg')
  const use=document.createElementNS(ns,'use')
  svg.setAttribute('aria-hidden','true')
  use.setAttribute('href','#'+id)
  svg.append(use)
  return svg
}
export function chooseFile(accept, fn, current) {
  const input=node('input')
  input.type='file'
  input.accept=accept
  input.onchange=async()=>{
    const file=input.files?.[0]
    if(!file || !current())return
    try { await fn(file) }
    catch { if(current())say('notice','The file couldn’t be read. Check its format and try again.') }
  }
  input.click()
}

export function save(blob, name) {
  if(document.documentElement.hasAttribute('data-private-cover'))return
  const url=URL.createObjectURL(blob)
  const a=node('a')
  a.href=url
  a.download=name
  a.click()
  setTimeout(()=>URL.revokeObjectURL(url),60000)
}

export function saveImage(canvas,name,current=()=>true) {
  canvas.toBlob(blob=>{
    if(!current())return
    if(blob)save(blob,name+'.png')
    else if(isOpen())say('notice','Unable to make a picture. Try again with another browser.')
  },'image/png')
}

export function panels(onChange) {
  const dialog=el('window', HTMLDialogElement)
  let disposer=null
  let generation=0

  function teardown(){
    generation++
    if(disposer)disposer()
    disposer=null
    el('content').replaceChildren()
    say('notice','')
  }

  function open(title, template, wide=false) {
    teardown()
    say('heading',title)
    if(template)el('content').append(el(template, HTMLTemplateElement).content.cloneNode(true))
    dialog.classList.toggle('wide',wide)
    if(!dialog.open)dialog.showModal()
    else el('close').focus({preventScroll:true})
    dialog.scrollTop=0
    onChange()
    const id=generation
    return () => generation===id && dialog.open
  }

  function hide() {
    if(dialog.open) {
      teardown()
      dialog.close()
      onChange()
    }
  }
  dialog.oncancel=e=>{e.preventDefault(); hide()}
  on('close',hide)
  return {open, hide, dispose:fn=>{disposer=fn}}
}

// A quiet preview of the last two seconds of the newly generated signal.
// Never play imported audio or trigger a speaker without a button press.
export function tones() {
  let context=null, playing=null
  function stop(){
    if(playing)playing.stop()
    playing=null
    if(context)context.close().catch(()=>{})
    context=null
  }
  async function hear(wav, done) {
    stop()
    const ctx=new AudioContext()
    context=ctx
    await ctx.resume()
    if(context!==ctx)return
    const tail=new DataView(wav.buffer,wav.byteOffset+wav.byteLength-192000,192000)
    const data=ctx.createBuffer(1,96000,48000)
    const pcm=data.getChannelData(0)
    for(let i=0;i<pcm.length;i++){
      const ramp=Math.min(1,i/1800,(pcm.length-i-1)/3200)
      pcm[i]=ramp*tail.getInt16(2*i,true)/32768*.123
    }
    const source=ctx.createBufferSource()
    source.buffer=data
    source.connect(ctx.destination)
    playing=source
    source.onended=()=>{
      if(playing!==source)return
      playing=null
      stop()
      done()
    }
    source.start()
  }
  return { stop, hear }
}
