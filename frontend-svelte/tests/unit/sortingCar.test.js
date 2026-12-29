import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import { control, el, isOpen } from '../../static/night-mail/post/controls.js'
import { atlas } from '../../static/night-mail/post/directory.js'
import { receiveLetter } from '../../static/night-mail/home/airmail.js'
import { story } from '../../static/night-mail/home/postbag.js'
import * as stage from '../../static/night-mail/home/stage.js'
import { current, newBag, post, saveForLater, shift, town } from '../../static/night-mail/sort/mail.js'
import { key } from '../../static/night-mail/sort/print.js'
import { emphasis } from '../../static/night-mail/sort/cards.js'
import { addTicket, readTicket, serial } from '../../static/night-mail/sort/ticket.js'
import { sortingCar } from '../../static/night-mail/sort/sorting.js'

const { readFileSync } =
  /** @type {{readFileSync(path:string):Uint8Array}} */ (await vi.importActual('node:fs'))
const { gunzipSync } =
  /** @type {{gunzipSync(bytes:Uint8Array):Uint8Array}} */ (await vi.importActual('node:zlib'))
const bytes=gunzipSync(readFileSync('static/night-mail/post/chart.gz'))
const index=atlas(JSON.parse(new TextDecoder().decode(bytes)))

describe('Nine bags of night mail',()=>{
  it('resolves all origins, six channels, handoffs and the printed page key in all nine bags',()=>{
    const {log}=shift()
    const states=new Set(), voices=new Set()
    expect(log).toHaveLength(9)
    for(const bag of log) {
      const {bundle,slots,pile}=bag
      expect(pile.slice().sort()).toEqual([0,1,2,3,4,5])
      const towns=slots.map(i=>bundle.letters[i].town)
      expect(towns).toEqual(Array.from(new Set(towns)).sort((a,b)=>a.localeCompare(b,'en')))
      expect(new Set(bundle.letters.map(l=>l.kind)).size).toBe(6)
      const printed=key(bag).split(' · ')
      expect(printed).toHaveLength(7)
      for(const [i,issue] of printed.entries()){
        expect(Number(issue[0])).toBe(i+2)
        const id=slots['ABCDEF'.indexOf(issue[1])]
        expect(post(bag,current(bag),id)).toBe(i===6?'home':'sent')
      }
      for(const l of bundle.letters) {
        const from=town(index,l.from),to=town(index,l.town)
        states.add(from.state.ab)
        const record=index.tune(from.site,l.kind)
        const copy=receiveLetter(index,record,to.site)
        expect(copy.plan.pair.map(p=>p.label)).toEqual([l.from,l.town])
        expect(copy.progress).toBe(3)
        expect(copy.source).toBe('received')
        voices.add(story({...copy,opened:true})[0])
      }
    }
    expect([...states].sort()).toEqual(index.states.map(s=>s.ab).sort())
    expect(voices.size).toBe(6)
    expect(log.map(b=>b.bundle.reply.title[0]).join('')).toBe('HOMEAGAIN')
  })

  it('does not mark a second item on stale clicks, wrong towns, rotating or rereading a reply',()=>{
    const work=shift()
    for(const b of work.log) {
      const l=current(b),target=b.pile[0]
      saveForLater(b)
      expect(post(b,l,target)).toBe('stale')
      expect(post(b,current(b),target)).toBe('miss')
      expect(b.filed).toEqual([])
      while(b.pile.length){
        const next=current(b), where=b.pile[0]
        expect(post(b,next,-1)).toBe('stale')
        expect(post(b,next,where)).toBe('sent')
        expect(post(b,next,where)).toBe('stale')
      }
      expect(current(b)).toBe(b.returning)
      saveForLater(b)
      const id=b.bundle.reply.index
      expect(post(b,b.returning,(id+1)%6)).toBe('miss')
      expect(post(b,b.returning,id)).toBe('home')
      expect(post(b,b.returning,id)).toBe('stale')
      expect(current(b)).toBe(null)
      expect(new Set(b.filed).size).toBe(6)
      expect(newBag(b.number).filed).toEqual([])
    }
  })

  it('finds the town itself in every lunch order and every acrostic',()=>{
    for(const n of [2,5])for(const {town,body} of newBag(n).bundle.letters) {
      const marks=emphasis(n,body,town)
      expect(marks.map(i=>body[i]).join('').toUpperCase()).toBe(town.split(',')[0].toUpperCase())
      expect(marks.at(-1)-marks[0]).toBeGreaterThan(marks.length-1)
      expect(emphasis(0,body,town)).toEqual([])
    }
  })
})

describe('A return ticket',()=>{
  it('keeps every subset of a bag and merges in either order, including unreturned mail',()=>{
    for(let id=0;id<9;id++)for(let n=0;n<65;n++){
      const {log}=shift()
      const bag=log[id]
      for(let j=0;j<6;j++){
        const i=bag.pile[0]
        if(n===64||n&(1<<i))post(bag,current(bag),i)
        else saveForLater(bag)
      }
      if(n===64)post(bag,bag.returning,bag.bundle.reply.index)
      const code=serial(log)
      expect(readTicket(code)?.[id]).toBe(n)
      const visitor=shift().log
      expect(addTicket(visitor,code.replaceAll(' ',''))).toBe(n===64?7:bag.filed.length)
      expect(addTicket(visitor,code)).toBe(0)
      expect(serial(visitor)).toBe(code)
      if(n===63)expect(current(visitor[id])).toBe(visitor[id].returning)
      const more=shift().log
      const mark=more[id]
      post(mark,current(mark),mark.pile[0])
      const second=serial(more)
      addTicket(more,code)
      addTicket(visitor,second)
      expect(serial(more)).toBe(serial(visitor))
    }
  })

  it('rejects a wrong digit, an out-of-bounds pair, or a malformed number without partial application',()=>{
    const {log}=shift()
    const before=serial(log)
    const code='64646425006400000022'
    expect(readTicket(code)).toEqual([64,64,64,25,0,64,0,0,0])
    const bad=['',code.slice(1),code+'3',code+'x', ' '.repeat(50)+code,'64646425006400006587']
    for(let i=0;i<20;i++)for(let j=0;j<10;j++){
      if(String(j)!==code[i])bad.push(code.slice(0,i)+j+code.slice(i+1))
    }
    for(const number of bad)expect(addTicket(log,number)).toBe(null)
    expect(serial(log)).toBe(before)
  })
})

const tap=id=>control('sc-'+id).click()
const address=name=>{
  const b=[...el('sc-slots').querySelectorAll('button')].find(b=>b.getAttribute('aria-label')?.endsWith(name))
  if(!b)throw new Error('Missing slot '+name)
  return b
}

function open(paused=true) {
  const doc=new DOMParser().parseFromString(page,'text/html')
  document.body.replaceChildren(...doc.body.children)
  for(const id of ['homebound','lh-slip','sc-slip','sorting-car']){
    const dialog=el(id,HTMLDialogElement)
    dialog.showModal=()=>{dialog.open=true}
    dialog.close=()=>{dialog.open=false}
  }
  vi.spyOn(document,'hidden','get').mockReturnValue(false)
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(null)
  vi.stubGlobal('ResizeObserver',class {observe(){} disconnect(){}})
  vi.spyOn(stage,'illustration').mockReturnValue({
    mount:vi.fn(),sync:vi.fn(),unload:vi.fn(),paintOnce:vi.fn(),stop:vi.fn(),paused:()=>true
  })
  vi.spyOn(stage,'marks').mockImplementation(()=>{})
  const sorting=shift(),exit=vi.fn()
  const launch=()=>sortingCar({index,sorting,fromLetter:true,paused,exit})
  const close=launch()
  expect(typeof close).toBe('function')
  return {sorting,exit,launch,close}
}

afterEach(()=>{
  if(document.getElementById('homebound')?.hasAttribute('open'))control('lh-exit').click()
  if(document.getElementById('sc-slip')?.hasAttribute('open'))tap('close')
  if(document.getElementById('sorting-car')?.hasAttribute('open'))tap('exit')
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('A sorting shift without illustrations',()=>{
  it('leaves all the mail playable, including hints, the ledger and isolation from the ordinary receiver',()=>{
    const {sorting,exit,launch}=open()
    expect(isOpen()).toBe(true)
    const slot=address('Harmony, IN')
    address('Aurora, IN').click()
    expect(el('sc-hint').textContent).toMatch(/doesn’t fit/)
    tap('tip')
    tap('tip')
    expect(el('sc-hint').textContent).toContain('Harmony, IN')
    tap('next')
    slot.click()
    expect(sorting.log[0].filed).toEqual([])
    for(const name of ['Star City','Long Beach','Aurora','Hope','Santa Claus','Harmony'])address(name+', IN').click()
    tap('log')
    expect(el('sc-insert').textContent).toContain('Ada in Hope, IN')
    expect(el('sc-insert').textContent).toContain('flowerpot')
    tap('close')
    address('Hope, IN').click()
    tap('exit')
    expect(exit).toHaveBeenCalledExactlyOnceWith(false)
    expect(isOpen()).toBe(false)
    launch()
    const sealed=address('Hope, IN')
    sealed.focus()
    sealed.click()
    expect(el('lh-back').textContent).toBe('Sorting Car')
    expect(el('lh-route').textContent).toContain('Kitty Hawk, NC')
    control('lh-find').click()
    control('lh-next').click()
    expect(el('lh-copy').textContent).toContain('I waved at your plane.')
    control('lh-exit').click()
    expect(document.activeElement).toBe(sealed)
    expect(el('lh-back').textContent).toBe('Map')
    expect(el('lh-copy').textContent).toBe('')
    tap('onward')
    expect(sorting.run).toBe(1)
    tap('bags')
    expect(el('sc-insert').textContent).toContain('First collectionSorted')
    el('sc-insert').querySelector('.sc-index button')?.click()
    expect(sorting.run).toBe(0)
    expect(sorting.log[0].done).toBe(true)
    address('Santa Claus, IN').click()
    window.dispatchEvent(new Event('pagehide'))
    expect(el('homebound',HTMLDialogElement).open).toBe(false)
    window.dispatchEvent(new Event('pageshow'))
    expect(sorting.log[0].done).toBe(true)
  })

  it('only imports a ticket on request and ignores abandoned controls',()=>{
    const {sorting}=open()
    tap('bags')
    const btn=el('sc-insert').querySelector('button')
    btn?.click()
    const input=el('sc-insert').querySelector('input:not([readonly])')
    const apply=el('sc-insert').lastElementChild?.lastElementChild
    if(!(input instanceof HTMLInputElement)||!(apply instanceof HTMLButtonElement))throw new Error('Missing ticket')
    input.value='6464 6425 0064 0000 0021'
    apply.click()
    expect(el('sc-message').textContent).toContain('didn’t match')
    input.value='6464 6425 0064 0000 0022'
    expect(sorting.log[0].done).toBe(false)
    tap('close')
    apply.click()
    expect(sorting.log[0].done).toBe(false)
    tap('bags')
    el('sc-insert').querySelector('button')?.click()
    const again=el('sc-insert').querySelector('input:not([readonly])')
    if(!(again instanceof HTMLInputElement))throw new Error('Cannot open ticket twice')
    again.value=input.value
    again.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter'}))
    expect(sorting.run).toBe(3)
    expect(serial(sorting.log)).toBe(input.value)
    expect(el('sc-hint').textContent).toContain('31 punches')
  })

  it('delivers each bag and gives the person sorting the mail a letter, too',()=>{
    const {sorting}=open()
    for(const b of sorting.log){
      expect(sorting.run).toBe(b.number)
      const l=current(b)
      for(const i of [...b.pile])address(b.bundle.letters[i].town).click()
      tap('log')
      if(b.number===2||b.number===5){
        const marked=el('sc-insert').querySelectorAll('section:first-child mark')
        expect([...marked].map(x=>x.textContent).join('').toLowerCase()).toBe(l.town.split(',')[0].toLowerCase())
      }
      tap('close')
      address(b.bundle.letters[b.bundle.reply.index].town).click()
      tap('onward')
    }
    expect(el('sc-insert').textContent).toContain('HOME AGAIN')
    tap('close')
    tap('bags')
    const replay=el('sc-insert').lastElementChild
    if(!(replay instanceof HTMLButtonElement))throw new Error('Cannot replay bag')
    replay.click()
    expect(sorting.log.filter(b=>b.done)).toHaveLength(8)
    expect(sorting.log[8].pile).toHaveLength(6)
  })
})
