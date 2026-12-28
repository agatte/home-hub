import { line, oval, path, random, rect, shape, star, wash } from '../ink.js'

const ink='#18213b', coal='#0d182c', chalk='#fff4d0', pink='#ff9479', orange='#d34832'
function nose(c) {
  path(c,'M-101 48 Q-133 89 -113 134 C-72 169 -43 190 20 186 Q86 176 110 124 Q126 94 95 55Z','#ab4755',ink,7)
  path(c,'M-116 81 C-135 126 -60 174 5 168 C86 169 142 103 110 61 Q94 22 34 44 L-26 42 Q-90 20 -116 81Z',pink,ink,6)
  for(const d of [1,-1]){
    c.save()
    c.scale(d,1)
    path(c,'M29 106 C41 76 81 64 89 81 Q108 124 29 106Z',ink)
    path(c,'M28 86 Q66 56 86 69 Q51 43 28 86Z','#a13b52')
    for(let i=0;i<8;i++)oval(c,orange,12+i*8,125+i%2*7-i*1.1,1.7)
    c.restore()
  }
  path(c,'M-33 146 Q12 159 51 137 Q14 167 -33 146Z','#c55455')
  line(c,chalk,3,[-92,61,-67,49,-40,49])
}
function cow(c) {
  c.save()
  c.translate(527,309)
  c.rotate(.226)
  const dusk='#74b3bd'
  path(c,'M43 -150 Q247 -152 395 -30 L407 314 L62 326 Q143 232 53 110Z',ink)
  path(c,'M153 -152 Q289 -132 264 -40 Q239 -16 276 55 Q243 24 221 85 Q178 183 210 280 Q144 195 169 129 Q217 25 153 -152Z',chalk)
  for(const d of [1,-1]){
    c.save()
    c.scale(d,1)
    path(c,'M99 -159 Q230 -251 288 -200 Q259 -69 124 -93Z',ink,coal,5)
    path(c,'M135 -143 Q199 -184 272 -187 Q233 -129 141 -117Z','#c25856')
    path(c,'M142 -135 Q195 -177 268 -183 L202 -158 L228 -161 Q197 -139 142 -135Z',pink)
    line(c,'#568495',5,[153,-174,204,-199,244,-210])
    c.restore()
  }
  path(c,'M-104 71 Q-177 -61 -149 -149 Q-139 -239 -41 -249 C67 -267 153 -222 168 -126 Q186 -19 89 96Z',chalk,ink,7)
  path(c,'M-118 -157 Q-95 -193 -65 -184 Q-98 -158 -65 -127 Q-50 -89 -103 -35 Q-117 -12 -88 44 Q-170 -50 -118 -157Z',ink)
  path(c,'M-17 -244 Q161 -280 163 -129 Q181 -43 113 25 Q99 -50 55 -42 Q9 -56 30 -122 Q-12 -165 23 -182 Q74 -206 -17 -244Z',ink)
  path(c,'M-133 -198 Q-164 -170 -168 -140 L-151 -156 L-164 -97 Q-185 -181 -133 -209 L-141 -233 L-103 -221 L-106 -256 L-79 -230 L-61 -267 L-30 -247 L40 -265 L-8 -218Z',ink)
  shape(c,dusk,[30,-193,4,-154,-29,-143,-17,-123,-5,-139,-14,-88,-43,-150,-10,-173,-46,-215,-3,-191])
  shape(c,dusk,[-54,-45,-18,12,55,35,22,1,64,32,36,56,-68,62])
  for(const d of [1,-1]){
    c.save()
    c.scale(d,1)
    path(c,'M70 -123 Q108 -141 144 -110 L131 -142 Q98 -165 70 -123',dusk)
    path(c,'M63 -82 Q100 -118 140 -89 Q114 -54 63 -82Z',chalk)
    for(let i=0;i<5;i++)line(c,coal,3,[112+i*4,-91-i,123+i*6,-110-i])
    oval(c,coal,99,-85,24,19,.1)
    oval(c,'#c77231',100,-82,19,14)
    oval(c,coal,97,-85,17,10,.11)
    oval(c,chalk,91,-88,5.9)
    oval(c,chalk,107,-79,2)
    c.restore()
  }
  nose(c)
  c.restore()
}
function milkCan(c) {
  path(c,'M131 395 L267 395 L249 433 L259 460 L292 502 L296 580 L101 580 L110 499 L142 453 L145 430Z','#216185',ink,6)
  shape(c,'#6dbcbc',[133,398,208,399,198,462,229,505,233,570,113,570,120,494,151,456,151,432])
  shape(c,chalk,[154,441,175,436,170,465,148,505,143,570,126,570,132,500,159,460])
  shape(c,ink,[247,473,277,502,280,562,261,562])
  path(c,'M100 488 Q75 483 84 530 Q90 563 141 548 M251 460 Q311 468 313 504 L292 527',null,ink,8)
  path(c,'M122 504 Q155 525 281 507 M124 514 Q200 531 276 516 M130 529 Q154 541 277 527',null,'#396889',2)
  oval(c,ink,195,418,78,17)
  oval(c,chalk,195,415,73,14)
  oval(c,'#185073',195,414,68,9)
}
export function wisconsin(c) {
  const grass='#81ad58',pine='#133e45'
  rect(c,wash(c,0,296,'#2c7999','#63cec3','#ffed9b'),0,0,800,570)
  oval(c,'#ffdd73',156,122,82)
  path(c,'M-40 109 Q54 46 130 101 Q168 72 205 105 L232 125 L-19 125Z',chalk)
  path(c,'M-4 126 L282 130 L186 136 L34 134 L104 153 L-30 154','#ef9b67')
  path(c,'M-18 205 C185 187 171 260 340 240 L800 214 L810 590 L-30 590Z','#27776c')
  path(c,'M-18 255 C163 350 230 175 490 250 L800 312 L810 590 L-30 590Z','#cdd267')
  path(c,'M-8 309 Q193 204 351 338 L810 350 L810 590 L-30 590Z',grass)
  for(let i=0;i<8;i++)path(c,'M-4 '+(323+i*27)+' Q221 '+(199+i*16)+' 413 381',null,'#ecdb66',6)
  rect(c,chalk,110,191,29,66)
  rect(c,ink,129,191,10,65)
  oval(c,ink,124,191,16,12)
  shape(c,orange,[25,241,60,202,101,214,119,234,120,274,24,274])
  shape(c,'#8d303a',[79,233,119,231,120,274,81,274])
  shape(c,ink,[18,243,30,216,57,195,107,201,127,235,83,235,65,211,57,206,38,218,29,240])
  rect(c,chalk,39,241,28,31)
  rect(c,orange,42,244,22,25)
  line(c,chalk,2,[41,245,64,268])
  line(c,chalk,2,[41,268,64,245])
  for(let i=0;i<3;i++)oval(c,pine,152+i*22,250,12,20+i*11)
  path(c,'M-10 338 Q158 303 561 391 L810 332 L810 590 L-10 590Z',pine)
  for(let i=0;i<19;i++)line(c,'#69913a',7,[i*14,347+i*4,i*14+60,365+i*6])
  cow(c)
  milkCan(c)
  const r=random(327)
  for(let i=0;i<66;i++){
    const x=i%2?r(-5,105):r(272,811),h=r(13,97),y=r(570,615)
    line(c,i%4?grass:pine,5,[x,y,x-12,y-h])
    shape(c,i%3?grass:pine,[x,y,x-2,y-h*.55,x-50,y-h*.91])
    if(i%3===1){
      for(let j=0;j<6;j++)oval(c,chalk,x-12+9*Math.cos(j*1.047),y-h+9*Math.sin(j*1.047),8,3.6,j*1.047)
      oval(c,orange,x-12,y-h,5)
    }
  }
}

const teal='#197680',oldGold='#ffb548',red='#e73e2e',wine='#711e43'
function amplifier(c) {
  rect(c,coal,111,354,331,192)
  rect(c,teal,119,364,301,166)
  rect(c,coal,121,366,294,162)
  rect(c,oldGold,128,375,281,27)
  for(let i=0;i<10;i++){
    oval(c,coal,143+i*28,387,9)
    if(i===8)oval(c,red,143+i*28,387,7)
    line(c,chalk,1.4,[143+i*28,387,142+i*28+Math.sin(i*3)*5,381])
  }
  rect(c,'#593a52',127,408,282,112)
  for(let j=127;j<405;j+=7)line(c,ink,3,[j,408,j,520])
  for(let j=409;j<519;j+=6)line(c,'#ea974e',1.1,[129,j,407,j])
  path(c,'M193 355 L206 338 L310 338 L321 355',null,ink,9)
  path(c,'M138 541 C75 455 13 480 39 554 M555 480 C650 595 303 500 238 595',null,coal,6)
}
function guitar(c) {
  c.save()
  c.translate(565,327)
  c.rotate(.217)
  const body='M-12 -83 C-66 -97 -130 -63 -91 -1 C-50 53 -141 56 -132 141 C-122 263 141 261 128 129 C122 61 55 47 87 1 Q112 -41 69 -78 Q58 -37 23 -55 L8 -83Z'
  c.translate(18,-3)
  path(c,body,wine,ink,8)
  c.translate(-18,3)
  path(c,body,red,coal,7)
  path(c,body,null,oldGold,3)
  path(c,'M-65 -65 Q-107 -29 -67 1 C-26 53 -111 61 -112 135 C-113 154 -96 186 -57 189 Q-84 162 -80 143 C-70 89 3 44 -65 -65Z','#ff7d34')
  path(c,'M19 -42 Q49 -23 71 -45 Q86 -8 56 13 Q33 40 68 66 Q75 96 41 102 Q30 98 22 115Z',wine)
  for(const d of [-1,1]){
    c.save()
    c.scale(d,1)
    path(c,'M66 26 C29 37 97 136 61 120 M42 71 L80 68',null,coal,6)
    oval(c,coal,68,26,7)
    oval(c,coal,60,120,7)
    line(c,oldGold,2,[43,79,72,74])
    c.restore()
  }
  shape(c,coal,[-17,-249,16,-249,23,11,-21,11])
  for(let k=0;k<19;k++){
    let y=3-244*(Math.pow(1.047,k)-1)/(Math.pow(1.047,18)-1)
    line(c,chalk,1.68,[-18,y,19,y])
    if(k%3===1)oval(c,chalk,0,y-6,2.5)
  }
  path(c,'M-12 -235 L-25 -280 L-21 -304 L0 -298 L23 -307 L26 -273 L13 -235Z',wine,coal,5)
  star(c,1,-279,10,oldGold)
  for(const d of [-1,1])for(let j=0;j<3;j++){
    line(c,ink,4,[d*21,-290+j*18,d*32,-290+j*18])
    oval(c,chalk,d*33,-290+j*18,6,8)
  }
  for(const y of [25,77,112,175]){
    rect(c,coal,-33,y,66,17)
    rect(c,oldGold,-29,y,58,8)
  }
  for(let i=-2.5;i<=2.5;i++)line(c,chalk,1.1,[i*8,176,i*4,-248,i*5,-266])
  for(const [x,y] of [[71,148],[87,129],[92,165]]){
    oval(c,wine,x+2,y+2,12)
    oval(c,coal,x,y,9)
    oval(c,oldGold,x,y,6)
  }
  c.restore()
}
export function ohio(c) {
  rect(c,wash(c,0,473,ink,'#27456f',teal,'#ff9442'),0,0,800,570)
  oval(c,'#ffb34b',234,167,103)
  for(let i=0;i<6;i++)rect(c,'#d56b56',101,136+i*23,251,2+i*2)
  const r=random(77)
  for(let x=0;x<800;){
    const y=r(177,293),w=r(16,52)
    rect(c,ink,x,y,w,310-y)
    if(y<210)rect(c,ink,x+12,y-31,4,34)
    for(let f=y+7;f<297;f+=11)for(let j=x+6;j<x+w;j+=9)if(r()>.58)rect(c,r()>.33?oldGold:teal,j,f,3,5)
    x+=w+3
  }
  shape(c,coal,[153,303,153,178,164,159,164,129,176,121,182,97,192,121,203,128,203,156,211,175,211,303])
  line(c,oldGold,3,[160,244,160,187,165,178])
  rect(c,teal,0,298,800,141)
  for(let j=0;j<112;j++){
    const x=r(-50,804),y=r(299,419)
    rect(c,x<288?oldGold:ink,x,y,r(15,82),r(1,5))
  }
  rect(c,'#132342',0,435,800,145)
  shape(c,'#ffd8794a',[404,-5,446,-5,814,487,72,487])
  oval(c,oldGold,463,492,376,51)
  oval(c,'#ea6443',472,501,343,37)
  for(let x=-20;x<940;x+=102)line(c,coal,1.6,[x,435,x*1.4-165,591])
  for(const y of [453,486,544])rect(c,wine,0,y,800,2)
  shape(c,wine,[0,0,125,0,65,240,115,570,0,570])
  shape(c,ink,[12,0,95,0,34,240,72,546,27,546])
  amplifier(c)
  oval(c,coal,592,539,186,17)
  guitar(c)
  for(const [x,y,s] of [[575,62,12],[101,85,6],[282,112,6],[724,176,9],[411,168,12],[530,221,9],[616,413,9]])star(c,x,y,s,chalk)
}
export function music(c,t) {
  for(const [x,y,k] of [[575,62,1],[411,168,3],[616,413,6]]){
    c.globalAlpha=.5+.45*Math.sin(t*1.3+k)
    star(c,x,y,17,chalk)
  }
}
