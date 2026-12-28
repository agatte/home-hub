// Cuts shared by the garden plates. The ink goes right up to the perforated sheet's window.
import { line, oval, path, random, rect, shape, wash } from '../ink.js'

export const navy='#102738', pine='#12474a', jade='#24877a', mint='#88be89'
export const paper='#fff1c5', butter='#ffca62', coral='#e54932', rust='#a83a36'

export function plate(c,paint) {
  c.save()
  c.beginPath()
  c.rect(0,0,800,570)
  c.clip()
  c.lineJoin=c.lineCap='round'
  paint(c)
  c.restore()
}

export function place(c,x,y,a,sx=1,sy=sx) {
  c.save()
  c.translate(x,y)
  c.rotate(a)
  c.scale(sx,sy)
}

// A gouge tapers into both ends. Bend is measured perpendicular to its chord.
export function cut(c,color,x,y,u,v,w,bend=0) {
  const a=x+u*.48,b=y+v*.48,q=Math.hypot(u,v)||1
  c.fillStyle=color
  c.beginPath()
  c.moveTo(x,y)
  c.quadraticCurveTo(a-v*(bend+w)/q,b+u*(bend+w)/q,x+u,y+v)
  c.quadraticCurveTo(a-v*(bend-w)/q,b+u*(bend-w)/q,x,y)
  c.fill()
}

export function leaf(c,x,y,a,s,face,glint) {
  place(c,x,y,a,s)
  path(c,'M0 0Q15 -39 51 -31Q84 -28 110 -13Q90 -11 77 4Q31 37 0 0Z',face,navy,2)
  path(c,'M4 1Q44 -6 104 -13Q83 -11 65 8Q29 27 4 1Z',pine)
  cut(c,glint,0,1,100,-14,2.7,1)
  for(let j=0;j<6;j++) {
    const q=j*11
    cut(c,glint,12+q,-4-j*1.4,14,-18+j*.9,2.8,-4)
    cut(c,face,16+q,3-j*1.5,17,12-j*.7,2,1)
  }
  c.restore()
}

export function gull(c,x,y,a,s,col) {
  place(c,x,y,a,s)
  path(c,'M-32 -9Q-11 -9 0 1Q12 -16 34 -13Q13 -8 1 11Q-10 -2 -32 -9Z',col)
  c.restore()
}

export function disk(c,x,y,r,fill,stripe) {
  oval(c,fill,x,y,r)
  for(let i=1;i<8;i++) {
    const h=i*i*.015*r,w=Math.sqrt(r*r-h*h)
    cut(c,stripe,x-w-27,y+h,2*w+40,-1,.75+i*.72)
  }
}

export function sky(c,h,seed,colors) {
  const r=random(seed)
  rect(c,wash(c,0,h,...colors),0,0,800,570)
  for(let j=0;j<165;j++)cut(c,j%3?'#ffebb644':'#12474a24',r(-40,805),r(0,h),r(17,175),-1,r(.7,2.8))
}

function peach(c,x,y,s,a,foliage=false) {
  place(c,x,y,a,s)
  path(c,'M-9 -53C-43 -81 -92 -33 -61 21Q-41 57 9 67Q65 54 70 -2C76 -51 29 -78 -9 -53Z','#ff9a42',navy,4)
  path(c,'M19 -56C89 -51 83 42 10 64Q-50 55 -64 10Q-39 37 -15 27Q-4 -22 19 -56Z',coral)
  path(c,'M62 -24Q73 41 8 64L-22 57Q46 56 62 -24Z',rust)
  path(c,'M-36 -52Q-16 -65 -8 -48Q-46 -32 -54 9Q-76 -24 -36 -52Z',butter)
  cut(c,paper,-58,-11,26,-35,7,-13)
  cut(c,'#aa3932',-7,-49,8,92,6,-21)
  cut(c,butter,0,-43,7,81,3,-20)
  cut(c,'#843732',-27,-48,47,-6,7,11)
  for(let j=0;j<8;j++) {
    cut(c,'#f36e30',42+j*2,-31+j*4,-4,24,1.8,-5)
    cut(c,'#c94327',-36+j*3,35+j*2,14,7,1.6,2)
  }
  for(let j=0;j<11;j++) {
    cut(c,j%3?butter:'#fb7742',34+Math.sin(j*2.4)*11,-42+j*4,7,-1,2.2)
    cut(c,j%4?'#f78f41':rust,-51+j*9,29+Math.sin(j*.41)*17,7,5,2)
  }
  if(foliage) {
    line(c,navy,6,[-5,-46,-8,-59,-2,-79])
    leaf(c,-6,-63,-.4,.82,jade,mint)
  }
  c.restore()
}

function bushel(c) {
  const oak='#c17835', dark='#75382a'
  place(c,547,327,-.055)
  oval(c,navy,0,0,204,53)
  oval(c,dark,0,0,193,47)
  for(const [x,y,a,s] of [[-132,-29,-.25,.99],[137,-28,.5,1.06],[-39,-57,.09,1.27],[74,-82,-.11,.96]])peach(c,x,y,s,a)
  peach(c,-22,-130,1.14,-.12,true)
  leaf(c,-132,-41,-2.68,.96,jade,mint)
  peach(c,-89,-19,1.12,-.51,true)
  peach(c,72,-24,1.22,.3,true)
  leaf(c,142,-22,-.36,1.25,jade,mint)
  // The lower arc of each slat tracks the mouth of the basket.
  path(c,'M-204 0Q-3 85 204 0L158 188Q12 258 -158 188Z',oak,navy,6)
  for(let j=0;j<19;j++) {
    const a=-198+j*21.4,b=a+18,h=42-.00102*a*a
    shape(c,j%3?butter:'#dd8835',[a,h,b,h-2,b*.78,h+178,a*.78,h+179])
    cut(c,dark,a-1,h,-a*.22,174,5)
    cut(c,'#e0702d',a+4-a*.027,h+23,-a*.18,141,3,3)
    cut(c,j%2?oak:paper,a+12-a*.074,h+65,-a*.13,112,4,-5)
  }
  for(const i of [0,1,2]) {
    const w=203-i*20,y=i*79
    c.beginPath()
    c.moveTo(-w,y)
    c.quadraticCurveTo(0,y+83,w,y)
    c.lineTo(w-5,y+24)
    c.quadraticCurveTo(0,y+108,-w+5,y+24)
    c.closePath()
    c.fillStyle=i===1?dark:oak
    c.fill()
    c.strokeStyle=navy
    c.lineWidth=4
    c.stroke()
    cut(c,butter,-w+3,y+4,2*w-7,0,5,82)
    for(let j=0;j<17;j++) {
      const x=(j-8)*(w-11)/8,v=y+12+41*(1-(x/w)**2)
      cut(c,j%2?butter:paper,x-4,v-6,8,13,3)
      if(j%3===0)oval(c,navy,x-7,v+1,3)
    }
  }
  c.restore()
}

function peachGrove(c) {
  const r=random(737)
  sky(c,294,131,['#238284','#85c8af','#ffe0a1'])
  disk(c,595,139,148,butter,'#ec7e4f')
  path(c,'M180 149L369 103L427 121L518 117L457 135L332 139L400 151L277 160Z M652 135L800 97V142Z',paper)
  for(const [x,y,a,s] of [[381,76,.24,.69],[439,53,-.28,.5],[414,88,-.03,.42]])gull(c,x,y,a,s,pine)
  path(c,'M0 268Q174 171 360 231Q508 267 677 195L803 211V570H0',jade)
  path(c,'M0 227Q520 352 802 221V570H0',mint)
  for(let i=0;i<17;i++)cut(c,i%2?pine:butter,292+i*17,264,(i-8)*71,284,32,16)
  for(let j=0;j<3;j++)for(let k=0;k<7;k++) {
    const x=381-k*57-j*72,y=234+j*59+Math.pow(k,1.22)*9
    const s=.4+j*.34+.044*k
    place(c,x,y,0,s)
    line(c,navy,9,[-3,36,1,-14])
    cut(c,pine,-25,36,102,1,9)
    for(let n=0;n<9;n++) {
      const a=n*.77
      oval(c,n%2?pine:jade,30*Math.cos(a),-11+23*Math.sin(a),20,18)
    }
    for(let n=0;n<10;n++)oval(c,n%3?coral:butter,r(-34,34),r(-34,11),4.3)
    c.restore()
  }
  path(c,'M201 441L297 360L343 322L271 441Z',mint)
  path(c,'M229 441L298 359L343 322L263 441Z',butter)
  // Wooden fruit stand with two sunlit boards.
  path(c,'M-5 454L801 373V578H-5Z','#d28338',navy,5)
  for(let j=0;j<150;j++) {
    const x=r(-123,807),y=r(457,639)-x*.1
    cut(c,j%3?butter:rust,x,y,116,-11,r(1,4),r(-3,2))
  }
  line(c,navy,6,[0,507,802,429])
  line(c,navy,7,[0,569,802,543])
  oval(c,navy,501,522,290,35,-.06)
  bushel(c)
  leaf(c,198,466,-2.99,1.42,jade,mint)
  oval(c,navy,225,532,144,22)
  peach(c,192,474,1.04,-.3,true)
  peach(c,306,503,1.03,.51)
  path(c,'M-2 -2H366Q285 18 242 57L151 76L-5 159',navy)
  for(const [x,y,a,s] of [[34,83,1.9,1.57],[91,78,1.8,1.87],[96,64,1.14,2.21],[180,55,-.11,1.55],[190,35,.54,1.58],[76,69,-.46,1.84]]) {
    leaf(c,x,y,a,s,jade,mint)
  }
  peach(c,135,177,1.48,.04,true)
  leaf(c,161,85,.41,1.35,jade,mint)
  leaf(c,128,74,2.51,1.36,jade,mint)
}

export function georgia(c) {
  plate(c,peachGrove)
}
