import { clamp, lerp, mod, smooth } from '../ink.js'

// An illustrated day by the sea. Only the hands show actual local time.
// Dawn and dusk on these islands come at the same hour in every season.
const washes = [
  // hour, zenith, sky, cloud, horizon, sea, distant hills, lit windows
  [0,'#020d23','#162b59','#514f82','#ffa981','#061b37','#23345b',1],
  [4.5,'#07152e','#184063','#4c728d','#f98b79','#0c2240','#28395d',.9],
  [6,'#1c2a57','#805182','#e47880','#ffda82','#222650','#86415d',.67],
  [7.5,'#203763','#6282a0','#ffae89','#fff2ae','#1d405a','#75526c',.23],
  [10.5,'#185282','#569cb6','#9ecec8','#fff2be','#0d425b','#406783',0],
  [14,'#165080','#408fa8','#a8d8cc','#ffe6a5','#103555','#365d7d',.06],
  [17.5,'#18335e','#626995','#db8185','#ffdc7c','#1e3151','#714f73',.44],
  [18.75,'#122350','#5f4678','#e3615b','#ffb66e','#241f49','#7d3854',.78],
  [20,'#0a163b','#204766','#66749b','#ffac8d','#122046','#29375c',.95],
  [22,'#040d27','#152f55','#43558a','#f39b88','#091b35','#1b2b47',1],
  [24,'#020d23','#162b59','#514f82','#ffa981','#061b37','#23345b',1]
]
function blend(a,b,f){
  return '#'+[1,3,5].map(i=>Math.round(lerp(parseInt(a.slice(i,i+2),16),parseInt(b.slice(i,i+2),16),f)).toString(16).padStart(2,'0')).join('')
}

export function colours(hour) {
  const h=mod(hour,24)
  const i=washes.findIndex(s=>Number(s[0])>h)
  const a=washes[i-1], b=washes[i]
  const f=smooth((h-Number(a[0]))/(Number(b[0])-Number(a[0])))
  const mix=k=>blend(a[k],b[k],f)
  return { top:mix(1), sky:mix(2), cloud:mix(3), line:mix(4),
    sea:mix(5), far:mix(6), night:lerp(Number(a[7]),Number(b[7]),f) }
}

export function lookout(w) {
  const narrow=w<905
  const foot=narrow?704:746
  const dialWidth=Math.min(w*(narrow?.587:.412),565)
  const catWidth=Math.min(w*(narrow?.515:.34),515)
  const dial={x:w/2+Math.min(431,w*(narrow?.139:.244)), y:foot, w:dialWidth}
  const fig={x:w/2-Math.min(453,w*(narrow?.235:.278)),y:narrow?816:797,w:catWidth}
  const horizon=narrow?clamp(490-w*.184,368,442):481
  const sill=narrow?Math.min(654,horizon+198):658
  const letter={x:w/2+(narrow?w*.19:-Math.min(w*.048,84)),y:narrow?787:769,w:Math.min(w*(narrow?.375:.178),254)}
  return {w,narrow,horizon,sill,fig,dial,letter}
}

// Preserve the atlas projection, order and return legs. A single place or
// repeated visits to the same point use the five lights on the postcard.
export function skyRoute(index,cards,pattern) {
  const points=cards.map(s=>index.get(s.site)).map(p=>[p.x,p.y])
  if(points.length>1){
    const xs=points.map(([x])=>x), ys=points.map(([,y])=>y)
    const x=Math.min(...xs), y=Math.min(...ys)
    const w=Math.max(...xs)-x, h=Math.max(...ys)-y
    const scale=Math.max(w,h*2.6)
    if(scale>0)return points.map(([u,v])=>[.5+(u-x-w/2)/scale,.5+2.6*(v-y-h/2)/scale])
  }
  return Array.from(pattern,(v,i)=>[i/4,Number(v)*.25])
}

// Read the wall clock again on every visit. No ticking while the tab is
// out of view, and no awards, streaks or missed events to catch up on.
export function watchTime(date){
  const h=date.getHours(), m=date.getMinutes(), s=date.getSeconds()+date.getMilliseconds()/1000
  return {h,m,s, tint:h+Math.floor(m/5)/12, label:(h%12||12)+':'+String(m).padStart(2,'0')+(h<12?' AM':' PM')}
}
