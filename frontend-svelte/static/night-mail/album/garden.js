import { district, virginia } from './garden-spring.js'
import { iowa, kansas } from './garden-summer.js'
import { carolina, mississippi } from './garden-river.js'

import { fir, halo, line, oval, path, random, rect, shape, star, wash } from '../ink.js'
import { butter, coral, cut, georgia, jade, mint, paper, pine, place, plate, sky } from './garden-orchard.js'

const deep='#101934', blue='#1f3e64', mist='#67acbf', glow='#f8ff88'
const fireflies=[[143,443,12],[630,251,9],[354,208,4],[316,282,4],[262,233,5],[536,199,4],
  [117,219,4],[523,272,6],[649,325,4],[588,351,5],[201,348,4],[229,418,3],[263,457,7],
  [343,502,5],[466,456,6],[564,415,4],[678,408,8],[727,465,6],[539,523,5],[97,311,5]]

function lantern(c,x,y,s,a) {
  place(c,x,y,a,s)
  // Outspread wing covers and translucent flying wings.
  for(const d of [-1,1]) {
    place(c,0,0,0,1,d)
    path(c,'M36 -5Q-35 -87 -74 -43Q-92 -9 -9 -11Z',mist,deep,3)
    cut(c,paper,-66,-40,88,26,4,-19)
    for(let j=0;j<6;j++)cut(c,blue,-52+j*8,-34,12,18,2,-4)
    path(c,'M36 -9C-1 -53 -69 -70 -97 -104C-45 -114 11 -81 36 -9Z',deep,mist,3)
    cut(c,jade,-82,-100,106,70,8,-39)
    cut(c,butter,-53,-89,56,37,3,-14)
    line(c,mist,2,[47,-6,61,-22,78,-20])
    line(c,mint,1.5,[26,-7,35,-18,45,-21])
    c.restore()
  }
  oval(c,deep,15,0,44,18)
  for(let j=0;j<4;j++)cut(c,mint,j*6,-14,2,27,3,8)
  oval(c,coral,39,0,13,18)
  oval(c,deep,48,0,14,13)
  oval(c,paper,48,-8,3)
  oval(c,glow,-5,0,19,15)
  cut(c,paper,-19,-4,21,-4,5,-6)
  c.restore()
}

function cabin(c) {
  const log='#763d3c'
  path(c,'M136 325V268L191 219L246 267V325Z',log)
  rect(c,deep,242,269,84,56)
  for(let j=0;j<9;j++) {
    const x=135+j*13
    cut(c,'#dc6940',x,274,1,48,5)
    cut(c,log,244,274+j*6,77,0,3)
  }
  rect(c,deep,271,210,17,36)
  rect(c,coral,269,210,22,6)
  shape(c,deep,[118,272,190,206,285,224,340,275,233,276,190,229,135,274])
  cut(c,mist,117,274,72,-69,5)
  for(let i=0;i<9;i++)cut(c,blue,194+i*10,210+i*2,45,61-2*i,4)
  line(c,butter,3,[132,270,190,222,244,274])
  for(const [x,y] of [[151,283],[205,283],[271,283]]) {
    rect(c,deep,x-3,y-3,24,30)
    rect(c,butter,x,y,17,23)
    rect(c,paper,x,y,7,23)
    line(c,log,2,[x+8,y,x+8,y+23])
    line(c,log,2,[x,y+12,x+16,y+12])
    halo(c,x+8,y+10,59,'255,154,62',.48)
  }
  rect(c,deep,179,278,20,47)
  oval(c,butter,184,305,2)
  path(c,'M275 205Q291 191 264 180Q228 151 183 162Q260 160 271 185Q292 191 283 205Z',mist)
}

function smokies(c) {
  const r=random(497)
  sky(c,284,174,['#191a42','#383a75','#a05282','#ffa16a'])
  for(let i=0;i<100;i++) {
    const x=r(34,773),y=r(4,201)
    if(Math.hypot(x-451,y-103)<80)continue
    star(c,x,y,i%12?r(1,3):r(4,9),i%2?paper:mist)
  }
  halo(c,451,103,153,'255,209,113',.36)
  path(c,'M428 33A74 74 0 1 0 523 122C451 145 403 82 428 33Z',paper)
  star(c,468,75,16,butter)
  star(c,515,57,7,paper)
  cut(c,'#ffb087',223,144,254,-9,6,-3)
  cut(c,'#ffbd94',432,157,156,-15,4)
  path(c,'M0 159L131 104L194 146L271 112L352 156L446 190L589 127L663 145L808 78V319H0','#734475')
  path(c,'M0 105L138 161L175 196L261 178L327 188L424 218L552 179L694 145L805 164V327H0',blue)
  path(c,'M0 181L204 192L330 221L414 260L481 253L603 208L814 153V357H0',pine)
  for(let j=0;j<24;j++) {
    const x=r(107,703),w=r(11,52)
    if(x+w<375||x>535)cut(c,j%2?'#835582':'#c77c8c',x,136+Math.sin(x*.02)*30,w,7,1.8)
  }
  for(let j=0;j<80;j++) {
    const x=r(-38,812),y=270-Math.abs(x-437)*.17+r(-10,14)
    fir(c,r,x,y+57,r(43,112),j%3?blue:pine,null)
    cut(c,'#71899c',x,y+10,r(18,122),-5,2)
  }
  rect(c,wash(c,295,575,'#73bac2','#347789',blue),0,293,800,277)
  for(let j=0;j<182;j++) {
    const y=r(295,580),x=r(145,666),w=r(14,98),h=r(1,5)
    if(x>388||x+w<335||y<320||y>369)cut(c,j%3?blue:mist,x,y,w,1,h)
    if(j%2===0)cut(c,j%3?paper:butter,438+r(-41,21),y,r(19,77),0,r(1,5))
  }
  for(const [x,y,h] of [[132,306,224],[237,302,135],[304,308,139],[617,351,249],[658,348,214],[109,325,232]])fir(c,r,x,y,h,deep,jade)
  path(c,'M0 261L151 294L232 306L352 322L245 363L359 435L257 448L421 581H0M800 226L603 281L510 335L622 361L550 405L623 434L485 571H800',deep)
  for(let j=0;j<45;j++) {
    const x=r(268,388),y=r(328,544)
    cut(c,j%2?jade:blue,x-70,y,r(3,35),-7,5)
    cut(c,j%3?pine:mist,x+295,y,r(-42,-13),3,3)
  }
  cabin(c)
  // A low wooden footbridge, catching one sliver of moonlight.
  path(c,'M270 373Q420 348 610 371L608 390Q421 364 289 392Z',deep)
  for(let j=0;j<12;j++) {
    const x=279+j*29,y=361+.00043*(x-431)**2
    cut(c,mist,x,y,26,0,3)
    if(j===0||j===1||j===9||j===10)line(c,deep,9,[x,y-26,x,y+53])
  }
  for(const [x,y,h] of [[82,388,379],[19,400,280],[736,408,366],[788,380,440]])fir(c,r,x,y,h,deep,jade)
  for(const d of [-1,1])for(let j=0;j<9;j++) {
    const x=d<0?j*31:795-j*29,y=478+j*13
    place(c,x,y,d*.8+.3,.71)
    for(let k=0;k<8;k++) {
      const b=k*14
      cut(c,k%3?pine:jade,0,-b,44-b*.2,-42,15,-7)
      cut(c,k%2?jade:blue,0,-b,-39+b*.13,-38,14,13)
    }
    line(c,mint,2,[0,0,0,-121])
    c.restore()
  }
  for(let i=0;i<92;i++) {
    const x=r(-30,342),y=421+x*.47+r(0,114)
    cut(c,i%4?pine:jade,x,y,r(-37,17),r(-17,-66),r(2,8),9)
    cut(c,i%4?blue:jade,800-x,y,r(-13,37),r(-42,-21),r(3,7),-9)
  }
  lantern(c,147,440,1.08,-.56)
  lantern(c,627,249,.68,-2.51)
  for(const [x,y,z] of fireflies) {
    halo(c,x,y,z*7,'234,251,75',.53)
    if(z<9)star(c,x,y,z*1.9,glow)
    oval(c,paper,x,y,z*.64)
  }
  for(let j=0;j<66;j++) {
    const x=r(3,795),y=r(236,566)
    if(x>321&&x<392&&y<378)continue
    oval(c,j%3?glow:paper,x,y,r(.5,2.3))
  }
}

function tennessee(c) {
  plate(c,smokies)
}

// Synchronous flashes. Position and base print are fixed even when motion is off.
function fireflyLight(c,t) {
  const pulse=Math.pow(Math.max(0,Math.sin(t*4.36)),3)
  if(pulse<.02)return
  c.save()
  c.globalAlpha*=pulse
  for(const [x,y,z] of fireflies) {
    if(z>7)halo(c,x,y,z*7,'255,233,58',.84)
    star(c,x,y,z*2.4,paper)
  }
  c.restore()
}

export const garden = {
  MS: {
    draw:mississippi,x:714,y:430,name:'Still as Silk',
    alt:'A snowy egret watches a dragonfly above a cypress bayou edged in magnolias.',
    hint:'Look for a lily pad behind the egret.',
    note:'I stood on one foot for a whole second before the lily pad tipped.'
  },
  SC: {
    draw:carolina,x:429,y:273,name:'Charleston Catch',
    alt:'A shrimp boat with a red pennant and raised trawls passes a palmetto in Charleston Harbor.',
    hint:'Who has the best seat on the bow?',
    note:'I signed on as lookout and spotted three shrimp before breakfast.'
  },
  KS: {
    draw:kansas,x:551,y:379,name:'The Pollen Route',
    alt:'A honeybee flies over a field of giant sunflowers beside a prairie windpump.',
    hint:'Try the fence post beneath the bee.',
    note:'I let the bee take my seat in the sunflower and got pollen on my nose.'
  },
  IA: {
    draw:iowa,x:549,y:82,name:'Patchwork Harvest',
    alt:'Tall ears of corn frame a red barn with a star quilt above the double doors.',
    hint:'Trace the high ridge of the barn roof.',
    note:'I tried to curl up on the quilt, but they had nailed it to the barn.'
  },
  GA: {
    draw:georgia,x:256,y:421,name:'One More Peach',
    alt:'A sunlit bushel of peaches waits on a wooden table in the orchard.',
    hint:'Look between the two loose peaches.',
    note:'I counted the peaches twice because one kept rolling back to me.'
  },
  VA: {
    draw:virginia,x:411,y:397,name:'Blue Ridge Duet',
    alt:'A bright red cardinal perches in flowering dogwood above the Blue Ridge.',
    hint:'Follow the branch to the right of the red bird.',
    note:'I sang the low part and the cardinal did all the whistling.'
  },
  DC: {
    draw:district,x:258,y:426,name:'Petal Patrol',
    alt:'Pink cherry blossoms frame the Jefferson Memorial and a skiff on the Tidal Basin.',
    hint:'Find the boat with one oar in the water.',
    note:'I rowed through a pink snowstorm and every flake was a flower.'
  },
  TN: {
    draw:tennessee,live:fireflyLight,x:363,y:346,name:'A Choir of Sparks',
    alt:'Fireflies light a footbridge and a cabin below a crescent moon in the Smokies.',
    hint:'Look for the low bridge across the creek.',
    note:'I blinked along with the fireflies until I fell asleep.'
  }
}
