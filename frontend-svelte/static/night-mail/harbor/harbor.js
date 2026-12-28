import { clamp, lerp } from '../ink.js'

export const sea = {
  dawn:{
    air:['#185273','#2b8f9c','#7ec8b8','#fff1bf','#ffd085'],
    cloud:'#ffe8ba', sun:'#fffbd2', shore:'#438591', far:'#669faa', town:'#1c526d',
    swell:['#86d7be','#258c94','#166879','#144760','#0c3248'],
    reflection:'#fff6bf', wave:'#67cfbd', spark:'#ffeea0', haze:'#ffe4a2', ray:'#ffefae'
  },
  dusk:{
    air:['#0f2849','#53456b','#c75761','#ff8850','#ffe59c'],
    cloud:'#ffb166', sun:'#ffefa8', shore:'#6a4460', far:'#a95660', town:'#303751',
    swell:['#f59353','#a74952','#463e60','#1a405b','#102f49'],
    reflection:'#ffd768', wave:'#ec8a59', spark:'#ffda83', haze:'#ff9859', ray:'#ffd888'
  },
  night:{
    air:['#081831','#112b49','#124968','#1b7990','#55b7a2'],
    cloud:'#2c8997', sun:'#ffebae', shore:'#174965', far:'#376e80', town:'#102c49',
    swell:['#1f818e','#1b5d80','#133d62','#0e324d','#091d36'],
    reflection:'#ffebaf', wave:'#4bb0b0', spark:'#facf7b', haze:'#469293', ray:'#ffdf9d'
  }
}

export const phases=['dawn','dusk','night']

// Preserve the walk from the pier to the light in a tall as well as a wide
// frame. The six chapter links are laid out in this space too.
export function compose(aspect) {
  const ratio=clamp(aspect,.62,2.8)
  const w=clamp(ratio*860,920,1820), h=w/ratio
  const tall=clamp((1.62-ratio)/.85)
  const waterline=h*lerp(.526,.472,tall)
  const railScale=w/1530
  const railX=(w-1200*railScale)/2, railY=waterline-108*railScale
  const towerScale=Math.min(w/1780,h/810)
  const shoreScale=Math.min(w/1820,h/775)
  const rightY=h*lerp(.628,.573,tall), leftY=h*lerp(.625,.571,tall)
  const beamX=w-240*towerScale, beamY=rightY-368*towerScale
  const shipX=w*lerp(.229,.26,tall), shipY=h*lerp(.158,.205,tall)
  const shipScale=Math.min(w/1480,h/806)
  const skiffX=w*lerp(.17,.162,tall), skiffY=h*lerp(.85,.696,tall)
  const deskX=w*lerp(.868,.838,tall), deskY=h*lerp(.858,.68,tall)
  const boatY=h*lerp(.893,.927,tall)
  const boatScale=Math.min(w/(1440-486*tall),h/745)
  const stampScale=Math.min(w/1600,h/879)
  const r=Math.min(w*.091,h*.14)
  const sunX=w*.606
  const sunY=Math.max(1.05*r,railY-Math.max(h*.105,75*railScale+r*.69))
  const anchors={
    air:[shipX,shipY],
    rail:[w*.5,railY-32*railScale],
    post:[316*shoreScale,leftY-97*shoreScale],
    ferry:[skiffX,skiffY-55*stampScale],
    watch:[beamX,rightY-230*towerScale],
    album:[deskX,deskY-76*stampScale]
  }
  return {w,h,tall,waterline,railScale,railX,railY,towerScale,shoreScale,rightY,leftY,
    beamX,beamY,shipX,shipY,shipScale,skiffX,skiffY,deskX,deskY,stampScale,
    boatY,boatScale,sunX,sunY,r,anchors}
}

export function at(c,x,y,s,angle,paint) {
  c.save()
  c.translate(x,y)
  c.rotate(angle)
  c.scale(s,s)
  paint()
  c.restore()
}
