import { halo, line, oval, paper, path, rect, star, wash } from '../ink.js'
import { at } from './harbor.js'
import { paw } from '../album/press.js'

const deep='#0a1b2c', ink='#0d3344', bone='#ffedbc', brass='#ffb54c', trim='#a25532'

function wheelhouse(c,phase) {
  // Small varnished cabin and the skipper’s very own dry step.
  path(c,'M-68 -78L-53 -154H53L68 -78Z',wash(c,-152,-79,brass,'#d55e28','#642237'),deep,5)
  rect(c,ink,-54,-153,108,64)
  const windows=phase==='dawn'?['#ddf3be','#3a9697','#1e536d']:['#fff4af','#ffc253','#fa6d2d']
  for(let i=-1;i<2;i++){
    c.save()
    c.translate(i*34,-145)
    path(c,'M-13 46V14A13 13 0 0 1 13 14V46Z',wash(c,0,47,...windows),trim,3)
    for(let x=-9;x<=9;x+=18)line(c,'#522e38',1,[x,10,x,46])
    line(c,deep,2.3,[-13,26,13,26])
    line(c,ink,2,[0,0,0,45])
    line(c,'#ffffd876',3,[-9,21,4,9])
    line(c,'#ffffd876',1.2,[-9,24,7,9])
    c.restore()
  }
  oval(c,deep,0,-103,9)
  oval(c,'#ce6034',0,-103,6)
  for(let i=0;i<4;i++){
    line(c,i%2?trim:brass,2,[-62,-94+3*i,62,-94+3*i])
  }
  for(const side of [-1,1]){
    line(c,deep,3,[side*67,-91,side*67,-115,side*57,-121])
    oval(c,deep,side*67,-118,6.5)
    oval(c,brass,side*67,-118,4)
  }
  path(c,'M-70 -160H70L64 -146H-64Z','#d9472b',deep,4)
  rect(c,deep,-73,-166,146,8)
  rect(c,brass,-70,-164,140,3)
  line(c,bone,2,[-67,-158,67,-158])
  halo(c,0,-110,75,'255,168,64',.29,.55)
}

function figurehead(c) {
  // Enamel and brass wings around the original mail seal.
  path(c,'M-53 -29Q-117 -28 -152 -58Q-95 -45 -41 -57Z',brass,deep,4)
  path(c,'M-37 -25Q-89 -18 -122 -42L-27 -47Z',bone,deep,3)
  path(c,'M-23 -19Q-81 -14 -98 -32L-29 -39Z',brass,deep,3)
  path(c,'M-26 -16Q-60 -13 -77 -25L-17 -29Z',bone,deep,2)
  path(c,'M-80 -52L-145 -55Q-93 -48 -40 -53Z',bone)
}

function treads(c,col) {
  for(let i=0;i<24;i++) {
    const x=12+i*12
    line(c,col,1.4,[x,-73,x-5,-68])
    line(c,col,1.4,[x,-63,x+4,-68])
    if(i%4===2){
      oval(c,deep,x,-67.5,3.5)
      oval(c,bone,x-1,-69,1)
    }
  }
  for(let x of [158,202,246]){
    const y=-39-.045*(x-160)
    oval(c,deep,x,y,16)
    oval(c,brass,x,y,13)
    oval(c,ink,x,y,10.5)
    oval(c,'#1b848a',x,y,9)
    line(c,bone,2.5,[x-6,y,x+1,y-6])
    line(c,'#639e8c',1,[x-5,y+6,x+6,y-3])
    oval(c,'#fff1b8',x-7,y-8,1.2)
  }
}

function hull(c,phase) {
  const enamel=phase==='night'?'#2a8388':'#48aea0'
  path(c,'M-351 -95Q-295 -87 -239 -87H247Q301 -87 361 -107Q343 -90 326 -53Q309 -10 269 2L-281 4Q-314 -3 -328 -38Z',
    wash(c,-94,0,enamel,'#115467','#063146','#0b2032'),deep,6)
  path(c,'M-343 -84L-322 -41Q-296 -2 -219 -2Q-297 13 -317 -16Z',enamel)
  path(c,'M-335 -57Q-253 -30 -145 -42L-21 -12Q-233 1 -322 -34Z','#156a70')
  path(c,'M-313 -25Q-208 -2 129 -13Q247 -10 314 -34Q290 0 276 6L-267 5Z','#d03f2b',deep,3.2)
  path(c,'M-335 -56Q-321 -22 -292 -16Q-108 -2 79 -13Q337 -9 338 -81',
    null,brass,3)
  path(c,'M-350 -96Q-138 -72 224 -86Q310 -88 359 -107L341 -81Q270 -73 92 -75Q-242 -66 -344 -80Z',
    wash(c,-100,-73,'#d5422c','#962c2e','#5f2235'),deep,4.5)
  path(c,'M-345 -94Q-126 -73 231 -87Q307 -88 350 -103',null,bone,3)
  path(c,'M-339 -81Q-116 -69 223 -76Q310 -77 342 -86',null,brass,3)
  path(c,'M-339 -78Q-179 -62 233 -73Q299 -73 333 -81',null,ink,3)
  for(let dir of [-1,1]){
    c.save()
    c.scale(dir,1)
    treads(c,dir===1?'#addeb095':'#32878e')
    figurehead(c)
    for(let j=0;j<7;j++)line(c,'#de925a',1.2,[256+j*9,-85,265+j*9,-82-j*1.32])
    const u=292
    path(c,'M274 -100V-82H306V-102Q290 -90 274 -100Z',deep)
    for(let i=0;i<6;i++)line(c,i%2?brass:trim,3,[281+3*i,-91,284+3*i,-81])
    oval(c,deep,u,-58,9,26)
    oval(c,brass,u-2,-64,5,19)
    star(c,u+8,-39,9,bone)
    c.restore()
  }
  // A lantern at each end.
  for(const x of [-315,321]) {
    const y=x<0?-106:-118
    line(c,deep,5,[x,-85,x,y-21])
    oval(c,deep,x,y,13,17)
    rect(c,x<0?'#ff523a':'#78deaf',x-9,y-11,18,22)
    rect(c,brass,x-14,y-15,28,4)
    rect(c,trim,x-13,y+11,26,4)
    halo(c,x,y,47,x<0?'255,73,22':'133,255,180',.65)
    oval(c,bone,x-1,y-1,4,8)
    star(c,x,y,13,bone)
  }
  oval(c,deep,0,-45,37,36)
  oval(c,brass,0,-45,33)
  oval(c,'#8c2c23',0,-45,28)
  oval(c,'#df432b',0,-45,25)
  at(c,0,-45,.71,-.11,()=>paw(c,0,0,1,bone))
  star(c,-23,-67,9,bone)
}

export function vessel(phase,s) {
  const tile=paper(758,188,s)
  tile.translate(377,170)
  wheelhouse(tile,phase)
  hull(tile,phase)
  return tile.canvas
}
