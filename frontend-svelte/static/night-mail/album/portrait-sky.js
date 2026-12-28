// Gannet Light. Cut the paper figure against the warm lower half of the sky.
import { halo, line, oval, path, random, rect, shape, star, TAU, wash } from '../ink.js'

/** @typedef {CanvasRenderingContext2D} Press */
/** @typedef {ReturnType<typeof random>} Dice */
export const ink='#081527', cream='#ffe9b8', gold='#ffb644', copper='#b45929'
export const ember='#ed4525', teal='#17657a', mint='#86e1ca'

/** Two converging curves give each incision a tapered end.
 * @param {Press} c @param {string} paint @param {number} x @param {number} y
 * @param {number} u @param {number} v @param {number} w @param {number} [bow] */
export function cut(c,paint,x,y,u,v,w,bow=0) {
  const k = 1/Math.hypot(u,v), a=x+u*.47, b=y+v*.47
  c.beginPath()
  c.moveTo(x,y)
  c.quadraticCurveTo(a-v*k*(bow+w),b+u*k*(bow+w),x+u,y+v)
  c.quadraticCurveTo(a-v*k*(bow-w),b+u*k*(bow-w),x,y)
  c.fillStyle=paint
  c.fill()
}

/** @param {Press} c @param {string} area @param {()=>void} paint */
export function within(c,area,paint) {
  c.save()
  c.clip(new Path2D(area))
  paint()
  c.restore()
}

/** A miniature of the Starling, under sail to the east.
 * @param {Press} c */
function airship(c) {
  c.save()
  c.translate(34,89)
  c.scale(.946,.946)
  c.rotate(-.105)
  path(c,'M22 0Q18 -24 2 -30Q32 -35 59 -11L69 13Q46 42 6 34L23 14Z',ember,ink,4)
  path(c,'M9 -27Q26 -24 44 -9L36 -9L17 -23M11 32Q25 25 37 9L50 12Q28 31 11 32',cream)
  line(c,ink,3,[69,12,88,49,154,50,179,25])
  line(c,gold,1.5,[82,26,95,49,147,49,157,28])
  path(c,'M77 45L163 42Q159 62 120 63L96 59Z',copper,ink,4)
  path(c,'M77 54L54 54M62 46V62',null,ink,3)
  for(let i=0;i<6;i++) rect(c,cream,94+i*10,48,6,6)
  const silk='M15 5C92 -27 104 -48 172 -44C233 -41 243 -7 217 18Q168 64 15 5Z'
  path(c,silk,wash(c,-45,43,'#a7f5d4','#31968b','#13576e','#10253b'),ink,4)
  within(c,silk,()=>{
    for(let i=0;i<11;i++){
      const x=56+i*15
      path(c,'M'+x+' -50q'+(x-146)*.58+' 51 0 101',null,'#122a408a',1.6)
    }
    path(c,'M32 2Q161 37 224 0L216 16Q172 50 32 2',ember)
    path(c,'M207 -43Q237 -4 207 35L247 29V-48Z',gold,ink,3)
    path(c,'M46 -25Q30 2 46 25L57 24Q40 5 57 -25Z',gold)
    cut(c,cream,91,-23,108,-12,3,-12)
  })
  path(c,'M-5 10L43 -1L62 3L28 12Z',ember,ink,3)
  path(c,'M129 -10L85 -15L101 -2L123 4L163 -1L184 -16L149 -11',gold,ink,2)
  rect(c,cream,119,-14,31,20)
  line(c,copper,2,[120,-12,135,-2,149,-12])
  oval(c,ember,135,-2,4)
  halo(c,232,-1,23,'255,183,70',.83)
  star(c,232,-1,11,cream)
  c.restore()
}

/** @param {Press} c @param {number} x @param {number} y @param {number} radius */
function salute(c,x,y,radius) {
  halo(c,x,y,radius*1.3,'255,171,60',.41)
  for(let i=0;i<28;i++){
    const a=TAU*i/28
    const u=Math.cos(a)*radius, v=Math.sin(a)*radius
    const size=i%2 ? .78 : .46
    cut(c,i%3 ? cream : gold,x+u*.17,y+v*.17,u*size,v*size,i%2 ? 2.5 : 1.7,3)
    if(i%2) oval(c,cream,x+u,y+v,2.8)
    if(i%5===0) star(c,x+u*.7,y+v*.7,8,gold)
  }
  star(c,x,y,15,cream)
}

/** @param {Press} c @param {Dice} r @param {number} count */
export function coast(c,r,count) {
  rect(c,wash(c,0,682,'#0a1c38','#174963','#37868c','#e89a60','#ffc46e','#d55c3d'),0,0,800,920)
  if(count>=51) {
    const wind=random(783)
    const glow=wash(c,-160,0,'#bbfdcd00','#05b6a876','#acf69ab9')
    for(let x=-26;x<826;x+=5) {
      const y=114+52*Math.cos(x*.019)+24*Math.sin(x*.037)
      c.save()
      c.translate(x,y)
      c.transform(1,0,-.36,wind(.65,1.35),0,0)
      c.globalAlpha=wind(.42,.75)
      rect(c,glow,0,-160,5.1,160)
      c.restore()
    }
  }
  for(let i=0;i<192;i++) {
    const x=r(0,800),y=r(0,371),s=r(.5,1.8)
    if(i%11)oval(c,'#fae5bcbb',x,y,s)
    else star(c,x,y,s*3.7,cream)
  }
  // A solar wheel cut through the blue ink. Open intervals keep the ears legible.
  for(let i=0;i<77;i++){
    const a=TAU*i/77
    const x=Math.cos(a), y=Math.sin(a), reach=r(150,265)
    cut(c,'#fff1b044',400+228*x,435+228*y,reach*x,reach*y,i%3 ? 1.7 : 4)
  }
  oval(c,'#ffd88166',400,435,322)
  oval(c,cream,400,435,306)
  for(let j=0;j<51;j++){
    const y=r(310,678)
    cut(c,j%3 ? '#ffcf82c9' : '#ffeabb',r(-191,788),y,r(59,304),-4,r(1,5))
  }
  path(c,'M0 397Q36 353 83 391Q101 361 155 387L202 404L0 411M800 351Q727 321 675 350L596 376L800 365',cream)
  path(c,'M0 674L0 602L133 543L216 585L343 546L500 625L800 546V697Z','#ac5041')
  for(let i=0;i<18;i++){
    cut(c,i%3 ? '#7c3740' : '#d77449',637+i*9,609-i*2,-56,37,r(2,6))
    cut(c,'#713346',8+i*6,609-i*1.9,-51,32,r(1,4))
  }
  rect(c,teal,0,651,800,269)
  for(let j=0;j<71;j++)cut(c,j%3 ? mint : cream,r(-98,798),r(651,862),r(26,121),-3,r(1.3,4))
  // Lighthouse and ink-black rocks on the right edge of the bay.
  path(c,'M570 699L639 640L682 637L724 594L758 603L809 583V787L677 775Z',ink)
  path(c,'M713 611L725 501H752L767 607L745 599Z',cream,ink,4)
  path(c,'M719 559L760 549L757 525L722 533Z',ember)
  path(c,'M739 501H752L767 607L745 599Z','#762e32b0')
  rect(c,ink,714,493,49,11)
  rect(c,ink,718,460,41,36)
  rect(c,gold,724,466,29,25)
  path(c,'M710 463L738 436L766 463Z',ink)
  line(c,ink,3,[738,447,738,422])
  shape(c,'#fff2b268',[735,473,800,441,800,482,735,483])
  halo(c,739,479,58,'255,183,54',.71)
  star(c,739,479,18,'#fff9d8')
  for(let j=0;j<13;j++) cut(c,j%3?teal:mint,681+j*8,r(616,716),-r(15,54),19,3)
  for(const [x,y] of [[49,636],[79,646],[689,612],[770,598]]) {
    rect(c,ink,x-13,y-10,26,21)
    shape(c,ink,[x-19,y-9,x-3,y-23,x+18,y-9])
    rect(c,gold,x-7,y-5,6,8)
    rect(c,gold,x+3,y-5,6,8)
  }
  for(let i=0;i<8;i++) {
    cut(c,i%2 ? gold : cream,12+i*13,697+i*7,37,-4,3,-2)
    cut(c,mint,712+i*9,769+i*9,58,-10,3,3)
  }
  if(count>=12){
    const route=[333,75,395,102,474,50,537,81,605,46,691,97,754,66]
    line(c,'#ffdd85bd',1.9,route)
    for(let i=0;i<route.length;i+=2) {
      const x=route[i], y=route[i+1]
      halo(c,x,y,26,'255,194,51',.46)
      star(c,x,y,i%4 ? 13 : 9,gold)
      star(c,x,y,i%4 ? 8 : 6,cream)
    }
  }
  if(count>=51) {
    salute(c,67,253,58)
    salute(c,725,225,62)
    salute(c,744,320,28)
  }
  airship(c)
}
