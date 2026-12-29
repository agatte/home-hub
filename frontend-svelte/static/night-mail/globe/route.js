import { clamp } from '../ink.js'

// Orthographic view with east at the right, north above. A route uses
// the shorter arc. It's a line between entries, not a recorded flight.
export const radians=Math.PI/180
export const wrap=lon=>lon-360*Math.floor((lon+180)/360)
export const location=({lat,lon})=>{
  const a=lat*radians,b=lon*radians,r=Math.cos(a)
  return [r*Math.sin(b),Math.sin(a),r*Math.cos(b)]
}
export function turn({lat,lon}){
  const a=lat*radians,b=lon*radians
  const sa=Math.sin(a),ca=Math.cos(a),sb=Math.sin(b),cb=Math.cos(b)
  return point=>{
    const [x,y,z]=point
    const east=x*cb-z*sb,n=x*sb+z*cb
    return [east,y*ca-n*sa,n*ca+y*sa]
  }
}
export function angle(first,last){
  const [a,b,c]=first,[x,y,z]=last
  return Math.acos(Math.max(-1,Math.min(1,a*x+b*y+c*z)))
}
export function link(first,last){
  const span=angle(first,last),s=Math.sin(span)
  if(Math.abs(s)<1e-7)return t=>t<1?first:last
  return t=>{
    if(t<=0)return first
    if(t>=1)return last
    const a=Math.sin(span*(1-t))/s,b=Math.sin(span*t)/s
    return first.map((v,i)=>v*a+last[i]*b)
  }
}
export function unpack([x,y,z]){
  return {lat:Math.atan2(y,Math.hypot(x,z))/radians,lon:Math.atan2(x,z)/radians}
}

// Every site in the printed atlas lies on the same side of Earth.
// Find a frame for this route, including the return across 180°.
export function overview(sites){
  const anchor=-130
  const lat=sites.map(s=>s.lat),lon=sites.map(s=>wrap(s.lon-anchor))
  const center={lat:(Math.max(...lat)+Math.min(...lat))/2,
    lon:wrap(anchor+(Math.max(...lon)+Math.min(...lon))/2)}
  const project=turn(center)
  const reach=Math.max(...sites.map(p=>{
    const [x,y]=project(location(p))
    return Math.hypot(x,y)
  }))
  return {...center,zoom:clamp(.78/Math.max(.25,reach),1,2.65)}
}

export function flight(view,target){
  const from=location(view),to=location(target)
  const arc=link(from,to)
  const same=angle(from,to)<1e-6 || angle(from,to)>Math.PI-1e-5
  return t=>{
    if(t<=0)return view
    if(t>=1)return target
    const mid=same?{lon:wrap(view.lon+wrap(target.lon-view.lon)*t),lat:view.lat*(1-t)+target.lat*t}:unpack(arc(t))
    return {...mid,zoom:view.zoom*(1-t)+target.zoom*t}
  }
}

export function route(sites) {
  const points=sites.map(location)
  let miles=0
  const path=points.slice(1).map((end,i)=>{
    const start=points[i]
    const span=angle(start,end)
    miles+=3958.76*span
    const at=link(start,end)
    const n=Math.max(1,Math.ceil(span/.045))
    return Array.from({length:n+1},(_,step)=>at(step/n))
  })
  return {points,path,miles:Math.round(miles),home:overview(sites)}
}

export const focused=p=>({lat:p.lat,lon:p.lon,zoom:2.65})
export function peakMatch(pass,at){
  return pass.samples[pass.peak].elevation.toFixed(1)===pass.samples[at].elevation.toFixed(1)
}

// One location can carry many stations, dates or channels. Cycle only
// the nearest stack on a tap. Off-globe buttons reach every one too.
export function pick(points,x,y,active,radius) {
  const hits=[]
  for(let i=0;i<points.length;i++){
    const p=points[i]
    if(!p)continue
    const distance=Math.hypot(p.x-x,p.y-y)
    if(distance<=radius)hits.push({i,distance})
  }
  if(!hits.length)return -1
  hits.sort((a,b)=>a.distance-b.distance || a.i-b.i)
  if(!hits.some(hit=>hit.i===active && hit.distance<=hits[0].distance+1))return hits[0].i
  return hits.find(hit=>hit.i>active && hit.distance<=hits[0].distance+1)?.i??hits[0].i
}

export function receiving(site,pass) {
  const project=turn(site)
  const reach=Math.max(...pass.samples.map(s=>{
    const [x,y]=project(s.point)
    return Math.hypot(x,y)
  }))
  return {lat:site.lat,lon:site.lon,zoom:clamp(.805/Math.max(.2,reach),1,2.25)}
}
