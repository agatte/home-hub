import { halo, line, oval, path, random, rect, smooth, star, wash } from '../ink.js'
import { glaze } from '../watch/brush.js'
import { paw } from '../album/press.js'

const ink='#281929', rope='#e94631', gold='#ffcb6d', rim='#ffdb8b'

function seal(c,x,y) {
  c.save()
  c.translate(x,y)
  oval(c,'#40101f8f',3,7,43,41)
  for(let j=0;j<13;j++){
    const a=j*2*Math.PI/13
    oval(c,'#83232a',31*Math.cos(a),31*Math.sin(a),12+j%3)
  }
  oval(c,wash(c,-41,39,'#ffb05c','#eb4b2d','#7b1b2e'),0,-1,41)
  oval(c,'#6c1825',0,-2,34)
  oval(c,wash(c,-30,31,'#ad2729','#df3729','#f36130'),0,0,32)
  path(c,'M-32-18Q-12-44 14-34M10 31Q30 24 31 13',null,rim,2)
  paw(c,0,3,.86,'#942132')
  paw(c,-1,0,.86,'#ffdd92')
  c.restore()
}

// The tag has a second side. Neither face uses a real address or a trip date.
export function tag(c,back) {
  const r=random(93)
  const label=(message,x,y,size,w=288)=>{
    c.fillStyle=ink
    c.textAlign='center'
    c.font='bold italic '+size+'px Georgia, serif'
    c.fillText(message,x,y,w)
  }
  rect(c,'#5b222182',-155,-67,324,151)
  rect(c,wash(c,-76,76,'#fff1bc','#ffe9bb','#f1c785'),-160,-74,320,148)
  for(const side of [-1,1]){
    for(let i=0;i<16;i++){
      const x=-160+20*i,y=side*73
      path(c,'M'+x+' '+y+'l5 '+(-side*7)+'h12l-5 '+(side*7)+'Z',i%2?'#327080':'#c5392c')
    }
  }
  for(let j=0;j<1137;j++)rect(c,'#80492e17',r(-157,157),r(-66,66),r(.5,1.6),1)
  if(back) {
    label('You take the trip.',0,-20,31)
    label('I’ll take the box.',0,16,31)
    label('— Fig',40,51,26,130)
    paw(c,126,40,.46,'#bf392f')
  }else{
    c.font='bold 16px Georgia, serif'
    c.fillStyle='#a93026'
    c.textAlign='center'
    c.fillText('N I G H T   M A I L',-40,-27)
    line(c,'#ca8153',1.3,[-132,-16,49,-16])
    label('Home',-40,33,56,181)
    seal(c,98,1)
  }
}

export function carton(c) {
  const r=random(7747)
  rect(c,glaze(c,-233,472,189,619,'#aa522e','#e4924c','#f5af5a','#cb7137','#ffc572'),-241,452,482,212)
  rect(c,wash(c,449,659,'#91422292','#8630210e','#78362613','#54232661'),-241,452,482,212)
  for(let j=0;j<8630;j++)rect(c,j%3?'#ffd49744':'#5e1a2545',r(-240,238),r(454,660),r(.5,2.1),r(.35,1.8))
  for(let i=0;i<6;i++){
    line(c,'#ffe69b6c',1.2,[-233+i*88,460,-229+i*88,662])
  }
  path(c,'M-241 453V662H241V453',null,ink,4)
  path(c,'M-237 459H237V659',null,rim,2.4)
  rect(c,'#83351d',-241,451,482,6)
  for(let i=0;i<94;i++)line(c,rim,1.2,[-239+i*5.13,451,-236+i*5.13,454])
  line(c,'#ffc978',1.7,[-240,451,239,451])
  // Small shipping marks on the two corners.
  for (const x of [-220,-200]) {
    line(c,'#72362a',3,[x,641,x,614])
    line(c,'#72362a',3,[x-6,621,x,613,x+6,621])
  }
  line(c,'#72362a',2.5,[-228,645,-191,645])
  for (let i=0;i<9;i++)rect(c,'#72362a',191+i*4,624,r(1,3),18)
}

function flaps(c,f) {
  // The side lids hinge between the front and back corners. The free
  // edges lift first, then come to rest just outside the front wall.
  const a=f*2.27, dx=Math.cos(a), lift=130*Math.sin(a)
  const back=205*(1-dx), front=241*(1-dx)
  for(const side of [-1,1]) {
    c.save()
    c.scale(side,1)
    const lid='M205 353L'+back+' '+(353-lift)+'L'+front+' '+(452-lift)+'L241 452Z'
    path(c,lid,wash(c,353-lift,451,dx<.16?'#c26937':'#f9c074','#eb9b51','#994629'),ink,3)
    c.save()
    c.clip(new Path2D(lid))
    const r=random(1218)
    for(let j=0;j<96;j++){
      const u=r(),v=r()
      const x=(205+36*v)*(1-u*dx),y=353+99*v-u*lift
      line(c,j%3?'#7e2d1b54':'#ffe7a377',r(.35,1.2),[x,y,x+dx*15,y+lift*.065])
    }
    path(c,'M205 353L'+(205-16*dx)+' '+(353-lift*.08)+'L'+(241-21*dx)+' '+(452-lift*.08)+'L241 452','#6e2a1c55')
    line(c,rim,4,[back,353-lift,front,452-lift,241,452])
    line(c,'#722f26',1.5,[back+dx*6,356-lift,front+dx*6,453-lift])
    if(f<.5) {
      path(c,'M220 391l'+(-223*dx)+' '+(-lift)+'l7 24L230 415Z','#a72529')
      line(c,'#ff7741',3,[219,394,220-222*dx,394-lift])
    }
    c.restore()
    c.restore()
  }
}

export function lids(c,open) {
  const f=smooth((open-.08)/.56)
  const rise=91*f
  // Inside of the carton and the flap folded behind the shoulders.
  path(c,'M-205 353V'+(350-rise)+'H205V353L241 452H-241Z',wash(c,240,423,'#e09854','#a4462a','#3d2024'),ink,4)
  path(c,'M-204 355H204L239 454H-239Z',wash(c,354,453,'#291729','#64342c','#271729'))
  line(c,rim,2,[-203,350-rise,203,350-rise])
  for(const s of [-1,1]){
    path(c,'M'+(s*205)+' 353L'+(s*241)+' 452H'+(s*204)+'Z','#733323')
  }
  flaps(c,f)
}

export function ribbon(c,t) {
  const a=1-smooth(t/.15)
  if(!a)return
  c.save()
  c.globalAlpha*=a
  path(c,'M-12 353H12L19 454H-19Z',rope)
  rect(c,'#671731',-241,542,482,30)
  rect(c,rope,-241,543,482,25)
  for (const y of [546,565])line(c,gold,1.6,[-241,y,241,y])
  rect(c,'#891d2a',-20,452,40,212)
  rect(c,rope,-15,452,30,212)
  rect(c,'#ff8a46',-13,452,3,212)
  c.translate(0,404)
  c.scale(a,a)
  path(c,'M-7 1L-96 46L-74 48L-84 65L0 12L74 63L66 43L87 46L4-4Z','#b7262c',ink,3)
  for(const side of [-1,1]){
    c.save()
    c.scale(side,1)
    path(c,'M0 0C59-71 115-58 98-17Q84 15 8 11Z',wash(c,-46,10,'#ff9e41','#e43824','#98212d'),ink,4)
    path(c,'M12 1Q97-46 92-22Q84 5 12 1Z','#72142d')
    path(c,'M8-3Q54-48 86-46M16 7Q64 12 86-7',null,gold,2.3)
    c.restore()
  }
  oval(c,ink,0,0,21,18)
  oval(c,wash(c,-18,14,'#ffb158',rope,'#91232e'),0,0,19,16)
  star(c,-5,-5,9,'#fff3ba')
  c.restore()
}

export function yarn(c) {
  c.save()
  halo(c,21,-28,95,'255,106,34',.5)
  oval(c,ink,0,0,60)
  oval(c,glaze(c,-12,-54,14,56,'#ff924d','#e7472e','#8b1d30','#43172a'),0,0,57)
  c.clip()
  for(const sign of [-1,1]){
    c.rotate(sign*1.25)
    if(sign>0){c.beginPath();c.ellipse(19,-39,72,53,-.61,0,Math.PI*2);c.clip()}
    for(let i=0;i<16;i++){
      const d='M-72 '+(-83+i*6)+'Q-31 '+(-10+i*6)+' 71 '+(-80+i*5)
      path(c,d,null,'#692333',5)
      path(c,d,null,i<8?'#fe975a':'#d94c35',3.4)
    }
  }
  c.restore()
}
