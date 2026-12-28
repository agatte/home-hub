import { clamp, colour, fir, lerp, line, oval, paper, random, rect, shape, wash } from '../ink.js'
import { frame } from './country.js'

// Each layer covers the whole leg. The farthest peaks travel the least.
// Overlapping landforms either side of the endpoints keep the horizon full.
export function under(cells, w, span, x) {
  const s=frame(cells,(x-w*.46)/span)
  const style=s.blend<.5 ? s.left : s.right
  const open=s.shimmer>.9 && s.glow<.1
  return {...s,style,open}
}

function crags(r,x,y,u,v,rough,edge) {
  if(Math.abs(u-x)<5) {
    edge.push(x,y)
    return
  }
  const f=r(.4,.6), a=lerp(x,u,f), b=lerp(y,v,f)+r(-rough,rough)
  crags(r,x,y,a,b,rough*.58,edge)
  crags(r,a,b,u,v,rough*.58,edge)
}

const rise={
  volcano:235,tundra:82,snow:271,fir:198,cypress:100,sierra:231,mesa:172,basin:119,
  marsh:48,pines:132,prairie:45,groves:68,folds:163,mist:44
}

function mountain(c,r,x,h,w,p,snow) {
  c.save()
  c.translate(x,654)
  const light=colour(p.haze,p.tusk,.44)
  const left=[-w,0,-.84*w,-.22*h,-.66*w,-.24*h,-.42*w,-.55*h,
    -.36*w,-.56*h,-.22*w,-.82*h,-.14*w,-.83*h,0,-h]
  const right=[0,-h,.075*w,-.91*h,.13*w,-.9*h,.23*w,-.66*h,
    .32*w,-.61*h,.44*w,-.47*h,.53*w,-.48*h,.7*w,-.23*h,.81*w,-.21*h,w,0]
  const edge=[]
  for(const ridge of [left,right]){
    for(let i=0;i<ridge.length-2;i+=2) {
      crags(r,ridge[i],ridge[i+1],ridge[i+2],ridge[i+3],h*.023,edge)
    }
  }
  shape(c,wash(c,-h,0,p.high,p.haze,p.glow),edge)
  c.clip()
  // Dark facets meet a common snowline. Some snow breaks into narrow gullies.
  shape(c,wash(c,-h,0,p.dark,p.high,p.haze),[-4,-h,0,-h-20,w,-h-20,w,0,
    -w*.45,0,-w*.1,-h*.54,-w*.18,-h*.5,w*.008,-h*.84,-w*.066,-h*.77])
  for(let i=0;i<106;i++) {
    const u=r(-.64,.68), k=1-Math.abs(u), y=-h*k
    const dx=w*u, s=u<0?-1:1, hh=h*r(.09,.54), d=w*r(.012,.19)
    c.globalAlpha=r(.08,.52)
    shape(c,i%3===0?p.dark:light,[dx,y,dx-s*d,y+hh,dx+s*d*.46,y+hh*.5])
  }
  c.globalAlpha=1
  if(snow){
    const a=[]
    const high=r(.72,.87)
    for(let i=0;i<=42;i++){
      const u=(i/21-1)*.45, dx=u*w, s=u>0?-1:1
      const z=-h*(high-r(.01,.32)-Math.abs(u)*.32)
      a.push(dx+s*h*.07,z,dx+s*h*.026,z-h*r(.06,.21))
    }
    a.push(w,-h*1.1,-w,-h*1.1)
    shape(c,wash(c,-h,-h*.38,'#fff3cc',p.tusk,p.haze),a)
    c.clip()
    shape(c,p.haze+'de',[-1,-h,.02*w,-h*1.1,w,-h*1.1,w,0,-w*.18,0,
      -.015*w,-.51*h,-.08*w,-.46*h,.047*w,-.84*h,-.02*w,-.78*h])
    for(let i=0;i<43;i++){
      const u=r(-.39,.32), dx=w*u, y=-h*(1-Math.abs(u)-r(.01,.2)), d=w*r(.01,.1)
      shape(c,i%3?p.high+'90':'#fff5d196',[dx,y,dx-d,y+h*.33,dx+d*.6,y+h*.29])
    }
  }
  c.restore()
  c.save()
  c.translate(x,654)
  line(c,p.tusk+'a6',1.65,edge)
  c.restore()
}

function canyon(c,r,x,h,w,p){
  c.save()
  c.translate(x,654)
  c.scale(w/188,h/168)
  const rim=[-188,0,-117,-52,-93,-78,-84,-126,-71,-131,-68,-153,-46,-162,
    -32,-162,-24,-168,56,-165,59,-143,64,-130,85,-123,94,-63,117,-41,188,0]
  shape(c,wash(c,-162,12,'#a44839','#ce6640',p.glow),rim)
  c.clip()
  for(let i=0;i<55;i++){
    const dx=r(-110,90),d=r(.8,7)
    rect(c,i%2?'#ffaf5579':'#81414366',dx,-168,d,r(38,170))
  }
  shape(c,p.dark+'b5',[36,-177,196,-179,206,8,-134,1,-58,-44,-23,-49,1,-66,16,-77,17,-127,28,-130])
  for(let j=0;j<14;j++){
    const y=r(-168,-21)
    line(c,j%2?'#ffaa644c':'#371f393b',r(.6,6),[-169,y,0,y+5,61,y,89,y+3,150,y+10])
  }
  line(c,p.tusk,3,rim)
  c.restore()
}

export function highlands(w,z,cells,p,seed) {
  const span=1410,total=w+span
  const c=paper(total,371,Math.min(z,4050/total)),r=random(seed^8638)
  c.translate(0,-300)
  const profile=x=>under(cells,w,span,x)
  const range=(row,top,fill)=>{
    const pts=[-1,657]
    for(let x=-5;x<=total+18;x+=12){
      const at=profile(x), h=rise[at.style]
      const slope=row ? .84+.18*Math.cos(x*.018) : 1
      const v=654-(at.open?2:1+h*top*slope*(.82+.13*Math.sin(x*.052)+r(-.145,.145)))
      pts.push(x,v)
    }
    pts.push(total+1,665)
    shape(c,fill,pts)
    return pts
  }
  range(0,.55,wash(c,415,651,colour(p.high,p.haze,.41),p.glow))
  for(let x=-55;x<total+185;){
    const at=profile(x), s=at.style
    const h=rise[s]*r(.56,1.14)
    if(!at.open){
      if(['snow','sierra','volcano','fir','folds','basin','tundra'].includes(s)){
        mountain(c,r,x,h,r(1.26,2.21)*h,p,['sierra','snow','fir'].includes(s))
      }
      if(s==='mesa')canyon(c,r,x,h,r(.38,1.61)*h,p)
    }
    x+=r(163,410)
  }
  // Glazing over the base makes an atmospheric shelf below the peaks.
  rect(c,wash(c,488,654,p.glow+'00',p.glow+'44',p.tusk+'86'),0,480,total,182)
  const edge=range(1,.37,wash(c,513,662,p.high,colour(p.dark,p.haze,.56)))
  for(let j=2;j<edge.length-4;j+=2) {
    const x=edge[j],y=edge[j+1]
    if(y>644)continue
    const s=profile(x).style
    if(['fir','pines','sierra','snow','folds'].includes(s)){
      for(let k=0;k<4;k++)fir(c,r,x+k*3,lerp(y,edge[j+3],k/4)+4,r(9,23),colour(p.dark,p.high,.82))
    }else if(s!=='mesa'&&s!=='tundra')oval(c,p.high,x,y+3,r(4,17),r(1,6))
  }
  rect(c,wash(c,565,659,p.glow+'00',p.haze+'57'),0,557,total,108)
  return (ctx,u)=>ctx.drawImage(c.canvas,-u*span,300,total,371)
}
