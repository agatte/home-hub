import { clamp, mod } from '../ink.js'

// Full stamp 900 x 780, scene inset by 50. A detail is exactly one 240 x 208
// crop of that scene. Always pan in scene units, even across display densities.
export const magnification = 3.75
export function focus(x, y) {
  return { x:clamp(x,120,680), y:clamp(y,104,466) }
}

export function within(view, u, v) {
  return { x:view.x + (u - 450)/magnification, y:view.y + (v - 390)/magnification }
}

export function spotted(print, view, u, v, width) {
  if (!view || width <= 0 || u < 0 || u > 900 || v < 0 || v > 780) return false
  const at = within(view,u,v)
  const radius = clamp(22 * 240 / width,25,38)
  return Math.hypot(print.x - at.x,print.y - at.y) <= radius &&
    Math.abs(print.x - view.x) < 121 && Math.abs(print.y - view.y) < 105
}

const columns = [130,310,490,670]
const rows = [125,285,445]
function nearest(values, v) {
  let best = 0
  for (let i=1; i<values.length; i++)
    if(Math.abs(values[i]-v) < Math.abs(values[best]-v)) best=i
  return best
}

export function step(view, key = '') {
  // Overlap gives every hiding place at least one view with both ears in frame.
  const col = nearest(columns,view?.x ?? 310)
  const row = nearest(rows,view?.y ?? 285)
  const x = clamp(col + Number(key==='ArrowRight') - Number(key==='ArrowLeft'),0,3)
  const y = clamp(row + Number(key==='ArrowDown') - Number(key==='ArrowUp'),0,2)
  return { x:columns[x], y:rows[y], name:['Top','Middle','Bottom'][y]+', column '+(x+1)+' of 4.' }
}

export function purring(print, view) {
  return Math.abs(print.x-view.x)<=99 && Math.abs(print.y-view.y)<=84
}

export function advance(list, current, direction, already=new Set()) {
  const i=list.findIndex(p=>p.ab===current)
  for(let j=1;j<=list.length;j++){
    const p=list[mod(i+j*direction,list.length)]
    if(!already.has(p.ab))return p
  }
  return null
}
