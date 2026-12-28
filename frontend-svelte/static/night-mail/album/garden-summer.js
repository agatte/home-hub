// A summer of sun and seed. Spiral florets and a pieced wooden star.
import { line, oval, path, random, rect, shape, star, TAU } from '../ink.js'
import { butter, coral, cut, jade, leaf, mint, navy, paper, pine, place, plate, sky } from './garden-orchard.js'

function sunflower(c,x,y,s,a,full) {
  const r=random(662)
  place(c,x,y,a,s)
  for(let j=0;j<2;j++) {
    const n=j===0?25:21
    for(let i=0;i<n;i++) {
      place(c,0,0,(i+.43*j)*TAU/n+r(-.04,.04),r(.77,1.14),r(.92,1.08))
      const face=j?'#ffd642':'#ed7625'
      path(c,'M-24 -78Q-29 -104 -32 -135C-48 -189 -17 -230 10 -247Q14 -234 28 -215Q52 -184 31 -134Q26 -100 8 -77Z',face,'#7e372a',3)
      path(c,'M-18 -95Q-42 -158 -26 -184Q-23 -146 -5 -128Q1 -192 15 -204Q-5 -155 5 -112L26 -152L16 -91Z',j?'#f48a25':coral)
      cut(c,j?paper:butter,-20,-159,29,-83,j?8:6,-17)
      if(full) {
        for(let k=-2;k<3;k++)cut(c,k===2?'#bf5120':'#af4b25',k*7,-112,k*4+2,-31-(k+2)*8,1.8,7)
        cut(c,j?butter:coral,21,-153,-5,-67,5,16)
      }
      c.restore()
    }
  }
  oval(c,'#572b2b',0,0,116)
  oval(c,navy,0,0,96)
  const n=full?492:86
  for(let j=1;j<n;j++) {
    const a=j*2.39996,r=Math.sqrt(j/n),u=r*Math.cos(a),v=r*Math.sin(a)
    const seed=r>.9?(j%3===0?butter:'#ef8428'):r>.75?'#b54c26':r>.45?'#804030':'#5d3432'
    const rad=full?3.3:7
    oval(c,seed,u*114,v*114,rad,rad*1.65,a)
    if(full&&j%3)oval(c,r>.8?'#ffd356':'#d58735',u*114-1.7,v*114-2.6,1.8,1.3,a)
  }
  c.restore()
}

function workerBee(c) {
  place(c,599,174,-.21,1.08)
  for(const a of [-1.1,-.11]) {
    place(c,0,0,a,a<-.5?.77:1)
    path(c,'M-14 0C-31 -90 7 -148 42 -139Q90 -118 48 -55Q27 -18 3 4Z',paper,navy,4)
    path(c,'M-6 -8Q1 -63 42 -136L28 -77L44 -99L16 -42L41 -60L7 -12Z','#9ed0b3')
    line(c,pine,2,[-8,-11,7,-79,42,-136])
    line(c,pine,2,[5,-7,27,-76,62,-106])
    line(c,pine,2,[5,-62,23,-54,39,-50])
    line(c,pine,2,[14,-91,47,-95,51,-77])
    line(c,pine,2,[4,-76,12,-91,-1,-105])
    c.restore()
  }
  for(const [x,y] of [[-38,17],[-9,31],[16,33]]) {
    line(c,navy,7,[x,y,x+9,y+19,x-11,y+37,x-26,y+33])
    line(c,butter,2,[x+8,y+19,x-6,y+34])
  }
  path(c,'M-14 -15Q65 -49 107 23L93 25Q30 48 -16 18Z','#f7a527',navy,5)
  path(c,'M14 -21Q44 -7 29 32L50 32Q61 -3 37 -23M60 -18Q78 -6 73 29L90 25Q92 -6 74 -10Z',navy)
  cut(c,paper,26,-16,61,19,5,-16)
  for(let j=0;j<13;j++)cut(c,j%2?navy:coral,24+j*5,24-j*.39,5,-9,1.6,1)
  oval(c,navy,-15,1,42,36,.25)
  oval(c,'#f6a822',-21,-6,28,28)
  for(let j=0;j<44;j++) {
    const a=j*.145
    cut(c,j%3?butter:'#d3772a',-17+20*Math.cos(a),-8+17*Math.sin(a),14*Math.cos(a),15*Math.sin(a),3.5)
  }
  for(let j=0;j<19;j++) {
    const x=-41+j*2.1
    cut(c,j%2?paper:'#985129',x,-14+Math.sin(j*.28)*5,5,-14,2,-4)
  }
  oval(c,navy,-62,0,26,25)
  cut(c,pine,-81,0,19,-18,13,-8)
  oval(c,paper,-72,-10,4)
  line(c,navy,3,[-75,-18,-90,-43,-108,-41])
  line(c,navy,3,[-65,-20,-71,-46,-88,-56])
  oval(c,navy,-109,-41,3.6)
  oval(c,navy,-88,-56,3.6)
  line(c,navy,5,[-50,18,-64,41,-86,43])
  oval(c,'#ff9020',-16,58,11,15,-.5)
  cut(c,butter,-22,48,4,14,6,4)
  c.restore()
}

function prairie(c) {
  const r=random(444)
  sky(c,323,723,['#166493','#209caa','#b4dabe'])
  path(c,'M400 257L551 233L603 239L664 220L736 225L801 196V230L693 240L632 256Z M533 269L735 247L683 263Z M27 43L229 13L123 39Z',paper)
  path(c,'M0 280L180 268L308 300L417 287L514 307L648 283L800 316V485H0',pine)
  path(c,'M0 293Q226 318 388 309Q562 348 800 302V458H0','#e99c39')
  for(let j=0;j<136;j++) {
    const x=r(0,810),y=r(319,392)
    cut(c,j%3?butter:pine,x,y,r(26,82),0,r(.8,4))
  }
  // Prairie windpump. The tail projects away from the vanes.
  for(const d of [-1,1]) {
    line(c,navy,5,[697,277,697+d*27,383])
    line(c,navy,2,[697+d*9,308,697-d*14,331,697+d*23,360])
  }
  shape(c,navy,[697,273,753,271,782,258,775,288,745,277,697,279])
  for(let j=0;j<15;j++) {
    place(c,697,276,j*TAU/15)
    shape(c,navy,[-2,0,-7,-44,7,-45,7,-23])
    cut(c,paper,-4,-40,4,18,2)
    c.restore()
  }
  oval(c,coral,697,276,6)
  path(c,'M0 377Q571 432 801 331V572H0',jade)
  for(let j=0;j<21;j++) {
    const x=403+j*21
    cut(c,mint,x,395-(j*.43)**2,x-550,148,12,-33)
  }
  line(c,navy,5,[323,457,805,406])
  line(c,paper,2,[411,486,800,432])
  for(const [x,y] of [[551,400],[766,386],[391,428]]) {
    shape(c,navy,[x-14,561,x-17,y,x-6,y-5,x+13,y+1,x+17,563])
    cut(c,'#e68a33',x-10,y+1,6,111,8,-2)
  }
  path(c,'M0 428Q407 436 804 481V571H0',pine)
  for(let i=0;i<98;i++) {
    const x=r(0,840),y=r(440,600)
    cut(c,i%2?mint:jade,x,y,33,-52,9,-7)
    if(i%3===0) {
      oval(c,i%2?butter:'#fd8d22',x,y-33,15,11)
      oval(c,navy,x,y-33,7)
    }
  }
  line(c,navy,36,[210,307,285,610])
  line(c,jade,11,[210,307,277,610])
  for(const [x,y,a,s] of [[259,562,-.37,2.42],[203,558,-2.63,2],[746,511,-2.6,1.76],[685,520,2.7,1.7]])leaf(c,x,y,a,s,jade,mint)
  sunflower(c,712,530,.51,-.24,false)
  sunflower(c,210,256,.99,.32,true)
  workerBee(c)
  for(const [x,y] of [[416,54],[461,98],[685,86]])star(c,x,y,7,paper)
}

export function kansas(c) {
  plate(c,prairie)
}

function quilt(c,x,y) {
  place(c,x,y,0)
  rect(c,navy,-74,-74,148,148)
  rect(c,paper,-68,-68,136,136)
  rect(c,pine,-46,-46,92,92)
  for(let j=0;j<4;j++) {
    c.rotate(Math.PI/2)
    shape(c,navy,[0,-68,34,-34,-34,-34])
    shape(c,coral,[-34,-34,-34,-66,0,-34])
    shape(c,coral,[34,-34,34,-66,0,-34])
    shape(c,butter,[-34,-34,0,-34,0,0])
    shape(c,'#dc482d',[0,-34,34,-34,0,0])
    shape(c,'#e99134',[0,-34,34,-34,0,-66])
    shape(c,jade,[-66,-66,-34,-66,-66,-34])
    shape(c,navy,[-65,-34,-34,-34,-34,-65])
  }
  star(c,0,0,25,paper,1)
  c.restore()
}

function corn(c,x,y,a,s) {
  place(c,x,y,a,s)
  line(c,navy,14,[0,0,0,-316])
  line(c,mint,3,[-4,0,-4,-306])
  for(let j=0;j<4;j++) {
    place(c,0,-45-j*46,.18-j*.08,j%2?1:-1,.92)
    path(c,'M0 0Q42 -127 158 -85Q114 -84 89 -43Q28 -55 0 0Z',pine,navy,4)
    path(c,'M5 -9Q54 -121 149 -87Q89 -96 5 -9Z',jade)
    cut(c,mint,12,-25,106,-62,3,-36)
    for(let k=0;k<4;k++)cut(c,jade,32+k*10,-38-k*4,41,-4,3,-12)
    c.restore()
  }
  for(let j=0;j<10;j++) {
    const a=(j-5)*6.8
    cut(c,butter,0,-283,a,-68+Math.abs(a),4,a*.27)
    cut(c,'#ed8932',a*.36,-306,a*.7,-54+Math.abs(a),7,a*.28)
  }
  place(c,0,-56,.34,.98)
  oval(c,butter,0,-94,32,95)
  for(let j=0;j<8;j++)for(let i=0;i<13;i++){
    const y=11*i-170,w=1-((y+94)/100)**2
    oval(c,j%3?'#f0992b':paper,(j-3.5)*8*w,y+j*.6,w*4,5)
  }
  path(c,'M0 0Q-53 -28 -47 -157Q-12 -127 7 -60Q33 -133 53 -160Q45 -20 0 0Z',jade,navy,4)
  for(let i=0;i<8;i++) {
    const d=i%2?-1:1
    cut(c,i%3?pine:mint,0,-7-i*5,d*(18+i*4),-71-i*6,4,d*21)
  }
  c.restore()
  c.restore()
}

function barn(c) {
  const red='#d6422b',shade='#932e32',gold='#e58437'
  // Roof, mow and double doors all face the same way as the quilt.
  path(c,'M190 386V200L226 119L329 62L447 125L482 212V389Z',red,navy,7)
  for(let j=0;j<30;j++) {
    const x=192+j*10,y=78+Math.abs(x-329)*.62
    line(c,j%3?shade:gold,2,[x,y, x,381])
  }
  shape(c,shade,[482,210,712,239,712,360,482,389])
  for(let j=0;j<20;j++) {
    const x=483+j*12
    line(c,j%3?red:navy,2,[x,229,x,383-j*1.2])
  }
  shape(c,pine,[329,56,599,109,684,152,735,236,478,220,441,129])
  for(let j=0;j<15;j++) {
    const x=337+j*19
    line(c,j%3?navy:jade,3,[x,59+j*3.4,x+108-j*2,124+j*2,x+144-j*1.6,218+j*1.4])
  }
  line(c,navy,10,[177,215,222,116,329,55,447,124,486,215,733,236,684,152,599,109,329,55])
  line(c,paper,8,[183,219,228,121,329,61,439,128,482,224,735,244])
  line(c,navy,8,[192,216,192,389,478,389,478,222])
  line(c,paper,4,[198,217,198,382,472,382,472,225])
  for(let i=0;i<4;i++) {
    const x=499+i*54,y=263+i
    rect(c,navy,x,y,35,48)
    rect(c,gold,x+6,y+6,24,32)
    line(c,navy,4,[x+18,y+5,x+18,y+39])
    line(c,navy,4,[x+2,y+18,x+32,y+18])
    line(c,paper,3,[x-2,y+46,x+38,y+46])
  }
  for(let j=0;j<48;j++) {
    const x=199+j*5.6, y=165+Math.abs(x-330)*.65
    cut(c,j%3?shade:gold,x,y,0,31,1.8)
  }
  line(c,paper,5,[194,265,478,265])
  for(const x of [239,335]) {
    rect(c,paper,x,271,96,113)
    rect(c,shade,x+6,277,84,101)
    for(let j=0;j<6;j++)rect(c,red,x+8+j*14,277,10,101)
    line(c,paper,7,[x+6,277,x+89,378])
    line(c,paper,7,[x+88,277,x+6,378])
  }
  quilt(c,331,181)
}

function fields(c) {
  const r=random(644)
  sky(c,329,823,['#196c95','#6ac5c2','#f4da87'])
  for(const [x,y,s] of [[42,168,1.2],[546,61,.65],[784,116,.94]]) {
    place(c,x,y,0,s)
    path(c,'M-135 0Q-114 -41 -72 -36Q-47 -119 23 -93Q64 -89 72 -49Q132 -56 147 -17L233 -9L-11 1Z',paper)
    cut(c,'#90d4c5',-122,-16,244,-7,7,-1)
    cut(c,paper,-61,8,251,-4,4)
    c.restore()
  }
  path(c,'M0 287Q270 208 425 305Q624 199 800 263V571H0',pine)
  for(let i=0;i<101;i++)oval(c,i%3?jade:pine,r(0,798),r(270,305),19,r(9,24))
  path(c,'M0 288Q371 362 800 288V570H0',mint)
  // Steel silo, course by course.
  path(c,'M590 336V160Q590 87 676 87Q752 92 752 163V351Z',paper,navy,5)
  path(c,'M667 88Q750 89 751 160V352H692V162Z','#93c4ac')
  for(let i=0;i<15;i++) {
    const y=151+i*14
    cut(c,pine,598,y,151,0,2,16)
  }
  path(c,'M588 156Q595 89 671 82Q750 87 756 156Q675 130 588 156Z',navy)
  for(let i=0;i<7;i++)cut(c,jade,664,87,-66+i*23,54,8,-24+i*8)
  line(c,pine,3,[716,150,716,349,736,349,736,154])
  for(let k=0;k<19;k++)line(c,pine,2,[716,155+k*10,736,155+k*10])
  barn(c)
  path(c,'M0 336Q217 314 459 412Q703 307 800 328V571H0','#df8a2d')
  path(c,'M22 375Q417 315 800 463L813 575H0Z',pine)
  for(let j=0;j<25;j++) {
    const x=112+j*30
    cut(c,j%3?butter:paper,509+j*11,392-j*2.2,292-j*8,-41+j*3,8,-13)
    cut(c,j%2?mint:jade,x,366+((x-259)*.014)**2,x-477,245,27,-73)
  }
  path(c,'M0 494Q276 490 506 568Q625 436 800 407V577H0Z',navy)
  for(let j=0;j<42;j++) {
    const x=r(536,828),y=568-.46*(x-534)+r(-26,35)
    cut(c,j%3?jade:butter,x,y,35,-55,7,17)
  }
  for(let i=0;i<74;i++) {
    const x=r(533,816)
    cut(c,i%4===0?paper:jade,x,379-(x-533)*.17+r(-10,17),r(3,23),-1,2)
  }
  for(let i=0;i<82;i++) {
    const x=r(422,808)
    cut(c,i%2?pine:jade,x,r(499,601),r(6,35),-19,4)
  }
  line(c,navy,8,[320,446,798,365])
  line(c,navy,6,[332,469,804,384])
  for(let j=0;j<7;j++) {
    const x=318+j*78,y=415-j*13
    rect(c,navy,x,y,18,91)
    cut(c,paper,x+4,y,1,75,3)
  }
  corn(c,104,598,-.17,1.28)
  corn(c,214,625,.06,.65)
}

export function iowa(c) {
  plate(c,fields)
}
