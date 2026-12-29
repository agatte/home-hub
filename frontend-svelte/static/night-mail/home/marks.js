import { honey, line, oval, path, rect, star, TAU, wash } from '../ink.js'

const cream='#fff1c8'
const inks=['#245564','#b1392b','#343759']

// Three dies for the edge of the invitation, and for the return print.
export function seal(c,i,inked=true) {
  const color=inked?inks[i]:'#926444'
  const fill=inked?cream:color
  const ground=inked?color:'#ffe8b3'
  c.save()
  c.lineJoin=c.lineCap='round'
  c.rotate([-.1,.12,-.055][i])
  if(!inked)c.globalAlpha*=.62
  oval(c,ground,0,0,33)
  for(const r of [31.6,27]) {
    c.beginPath()
    c.arc(0,0,r,0,TAU)
    c.strokeStyle=fill
    c.lineWidth=r===27?.95:1.6
    c.stroke()
  }
  c.save()
  for(let j=0;j<48;j++) {
    line(c,fill,j%4?.9:1.6,[0,-27,0,j%4?-28.4:-30.6])
    c.rotate(TAU/48)
  }
  c.restore()
  if(i===0) {
    path(c,'M-17-8h11v8H9v-5H7v-4h9v4h-2v5h3v7h-34zM-19-12h15v3h-15',fill)
    rect(c,ground,-14,-5,5,6)
    for(const x of [-12,-2,10]){
      oval(c,ground,x,8,5.5)
      oval(c,fill,x,8,4.3)
      oval(c,ground,x,8,1.9)
    }
    line(c,fill,2,[-15,14,15,14])
    path(c,'M11-11Q0-12 0-16Q3-21 6-17Q13-18 11-11',fill)
  }else if(i===1) {
    c.rotate(-.2)
    path(c,'M-18-2Q-2-18 17-8Q25-2 17 4Q2 12-18-2L-22 5V-10Z',fill)
    path(c,'M-16-2Q0-7 20-2Q3 2-16-2',ground)
    line(c,fill,1.3,[-5,4,-3,12,8,12,10,5])
    rect(c,fill,-5,10,15,4)
    star(c,10,-15,4,fill)
  }else{
    path(c,'M-5 17Q-18 11-14-5Q-9-19 8-17Q-5-8 1 3Q6 12 18 8Q8 21-5 17',fill)
    star(c,10,-3,10,fill)
    star(c,-17,-12,4,fill)
    star(c,18,-12,3,fill)
  }
  c.restore()
}

function wax(c) {
  oval(c,'#61211e80',1,5,23,19)
  oval(c,'#702027',0,2,22,20)
  oval(c,wash(c,-18,18,'#ff7645','#af2023','#d04427'),0,0,22,19)
  oval(c,'#ff9d52',0,.7,17,15)
  oval(c,'#902033',0,-.7,17,15)
  oval(c,'#be2520',0,.3,16,14)
  for(const [x,y,a] of [[-9,-3,-.52],[-3,-7,-.12],[4,-7,.12],[9,-3,.52]])oval(c,honey,x,y,2.2,3.2,a)
  path(c,'M-8 6Q-7 2 0-1Q7 2 8 6Q9 10 0 8Q-9 10-8 6',cream)
}

// Airmail envelope on the desk. No postmark data is encoded in the drawing.
export function envelope(c,x,y,q,angle) {
  c.save()
  c.translate(x,y)
  c.rotate(angle)
  c.scale(q,q*.83)
  rect(c,'#190b144d',-115,-60,237,140)
  rect(c,'#2e1215b5',-115,-63,233,138)
  rect(c,wash(c,-63,62,'#fff1bb','#df9850'),-115,-66,230,132)
  c.save()
  c.beginPath()
  c.rect(-114,-65,228,130)
  c.clip()
  for(let i=-11;i<11;i++)line(c,i%2?inks[0]:inks[1],7,[i*18-55,70,i*18+55,-70])
  c.restore()
  rect(c,'#f1bd79',-108,-60,216,120)
  path(c,'M-108 60L-9-12H9L108 60Z',wash(c,0,60,'#f5c685','#ffdd9d'),'#bd7338')
  path(c,'M-109-61L-10 22Q0 29 10 22L109-61Z',wash(c,-60,22,cream,'#ffd98e'),'#c4803a')
  line(c,'#fff4bc',1.4,[-106,-60,106,-60])
  c.translate(0,16)
  wax(c)
  c.restore()
}
