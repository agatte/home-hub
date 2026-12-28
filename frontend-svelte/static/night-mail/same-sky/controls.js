import { control, el, node } from '../post/controls.js'
import { knot } from './silk.js'

export const key=k=>control('ss-'+k)
export const part=k=>el('ss-'+k)
export const input=k=>el('ss-'+k,HTMLInputElement)
export function write(k,value) {
  const target=part(k)
  if(target.textContent!==value)target.textContent=value
}
export function focus(target) {
  target?.focus({preventScroll:true})
}
export const tip=(b,name)=>{
  b.title=name
  b.setAttribute('aria-label',name)
}

export function bobbins(choose,focus,listen) {
  const options=part('options')
  const list=Array.from({length:3},(_,i)=>{
    const b=node('button')
    b.id='ss-spool-'+i
    const icon=node('canvas')
    icon.width=icon.height=90
    icon.setAttribute('aria-hidden','true')
    const c=icon.getContext('2d')
    if(c) {
      c.lineCap='round'
      knot(c,i,45,42,1.86)
    }
    const title=node('strong')
    const sub=node('small')
    b.append(icon,title,sub)
    listen(b,'click',()=>choose(i))
    for(const event of ['focus','pointerenter'])listen(b,event,()=>focus(i))
    for(const event of ['blur','pointerleave'])listen(b,event,()=>focus(-1))
    return {b,title,sub}
  })
  options.replaceChildren(...list.map(x=>x.b))
  return list
}
