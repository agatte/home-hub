import { TAU, line, oval, paper, path, random, rect, shape, star, wash } from '../ink.js'
import { paw } from './press.js'
import { foil, height, ivory, navy, places, spot, station, tooth, width } from './punch.js'
import { portrait } from './portrait.js'

const rust='#aa3823', copper='#ce8446', gilt='#e7ad5b', pine='#16474d'
function type(c,word,x,y,style,limit,ink=navy) {
  c.fillStyle=ink
  c.textAlign='center'
  c.textBaseline='middle'
  c.font=style
  c.fillText(word,x,y,limit)
}

function box(c,ink,weight,x,y,w,h) {
  c.strokeStyle=ink
  c.lineWidth=weight
  c.strokeRect(x,y,w,h)
}

function coin(c,x,y,r,ink) {
  c.save()
  c.translate(x,y)
  for(let k=0;k<24;k++){
    c.rotate(TAU/24)
    oval(c,ink,0,r*.63,r*.155,r*.405,.27)
    oval(c,ivory,0,r*.827,r*.032,r*.171,.27)
  }
  oval(c,ivory,0,0,r*.674)
  oval(c,ink,0,0,r*.621)
  paw(c,0,0,r*.018,ivory)
  c.restore()
}

function stock(c) {
  rect(c,navy,0,0,width,height)
  for(let i=0;i<130;i++){
    const x=i*18-120
    for(const y of [0,height]){
      const dy=y===0?32:-32
      shape(c,i%2?gilt:pine,[x,y,x+14,y,x-2,y+dy,x-16,y+dy])
    }
  }
  rect(c,navy,0,18,width,height-36)
  box(c,gilt,3,24,24,width-48,height-48)
  box(c,gilt,1.5,32,32,width-64,height-64)
  rect(c,wash(c,46,1214,'#f1d6a2','#ffefcb','#f8e3b5'),46,46,2068,1168)
  box(c,navy,3,55,55,2050,1150)
  box(c,copper,2,62,62,2036,1136)
  for(let i=0;i<2;i++){
    c.save()
    c.translate(1616,630)
    c.rotate(i*Math.PI)
    for(let j=0;j<20;j++){
      const inset=j*3
      path(c,'M-487 '+(-353-inset)+' Q-404 -564 '+(-268-inset)+' -564',null,'#bd824670',1)
      path(c,'M480 '+(-353-inset)+' Q404 -564 '+(268+inset)+' -564',null,'#bd824670',1)
    }
    c.restore()
  }
  for(const x of [1162,2078])for(const y of [97,1163]){
    star(c,x,y,19,rust)
  }
  for(const x of [1460,1780])star(c,x,132,12,gilt)
  type(c,'N I G H T   M A I L',1620,133,'bold 27px Georgia,serif',257,rust)
  type(c,'Collector’s pass',1620,217,'italic bold 84px Georgia,serif',798)
  for(const x of [1200,1660]){
    line(c,copper,2,[x,279,x+380,279])
  }
  star(c,1620,280,16,rust)
  rect(c,navy,1083,46,36,1168)
  for(const x of [1087,1115])line(c,gilt,2,[x,61,x,1199])
  for(const y of [0,height]){
    oval(c,navy,1101,y,43)
    oval(c,gilt,1101,y,38)
    oval(c,navy,1101,y,33)
  }
}

function punch(c,i,signed) {
  const {x,y}=spot(i)
  const cut=tooth(i)
  oval(c,gilt,cut.x,cut.y,9)
  oval(c,signed?foil:navy,cut.x,cut.y,7)
  oval(c,navy,x,y,34)
  oval(c,gilt,x,y,32)
  oval(c,navy,x,y,30)
  if(signed){
    const points=[]
    for(let k=0;k<10;k++){
      const a=TAU*k/10
      const d=k%2?11:24
      points.push(x+d*Math.sin(a),y-d*Math.cos(a))
    }
    shape(c,foil,points)
  }else{
    oval(c,ivory,x,y,21)
    oval(c,gilt,x,y,15)
    oval(c,ivory,x,y,13)
  }
  type(c,places[i],x,y+56,'bold 31px Georgia,serif',68,signed?rust:pine)
}

function seal(c,count) {
  coin(c,1236,944,56,rust)
  coin(c,2004,944,56,rust)
  rect(c,navy,1177,1044,886,124)
  rect(c,pine,1191,1053,858,106)
  box(c,gilt,2,1186,1051,868,110)
  for(const x of [1225,2015])star(c,x,1106,18,gilt)
  line(c,gilt,2,[1700,1072,1700,1140])
  type(c,station(count).title,1470,1108,'bold italic 64px Georgia,serif',382,ivory)
  type(c,String(count).padStart(2,'0')+'  /  51',1852,1108,'bold 54px Georgia,serif',248,ivory)
}

export function pass(finds) {
  const c=paper(width,height)
  stock(c)
  const count=places.filter(ab=>finds.has(ab)).length
  box(c,navy,14,90,78,960,1104)
  box(c,ivory,3,88,76,964,1108)
  c.save()
  c.translate(90,78)
  c.scale(1.2,1.2)
  c.beginPath()
  c.rect(0,0,800,920)
  c.clip()
  portrait(c,count)
  c.restore()
  seal(c,count)
  const r=random(1501)
  for(let i=0;i<20000;i++)rect(c,i%2?'#ffe29820':'#2e10120f',r(0,width),r(0,height),r(1,4),r(.7,3))
  places.forEach((ab,i)=>punch(c,i,finds.has(ab)))
  return c.canvas
}
