import { clamp, halo, line, mod, oval, paper, path, random, smooth, star, wash } from '../ink.js'

// Fig, on the inside of the glass. Window light above, clock light on the right.
// Only the eyes, whiskers and end of the tail are inked on each frame.
const night = '#081020'
const deep = '#060b16'
const gold = '#ffbd69'
const ice = '#bde2f1'

function glaze(c, x, y, u, v, ...stops) {
  const g = c.createLinearGradient(x, y, u, v)
  stops.forEach((s, i) => g.addColorStop(i / (stops.length - 1), s))
  return g
}

function plate(density, x, y, w, h, draw) {
  const c = paper(w, h, density)
  c.translate(-x, -y)
  draw(c)
  return target => target.drawImage(c.canvas, x, y, w, h)
}

function clip(c, d) {
  c.save()
  c.clip(new Path2D(d))
}

// A pointed brush. Tufts follow the curve of the shoulder, haunch and cheek.
function stroke(c, x, y, dx, dy, width, arch, col) {
  const len = Math.hypot(dx, dy) || 1
  const nx = -dy / len, ny = dx / len
  const mx = x + dx * .45, my = y + dy * .45
  c.fillStyle = col
  c.beginPath()
  c.moveTo(x, y)
  c.quadraticCurveTo(mx + nx * (arch + width), my + ny * (arch + width), x + dx, y + dy)
  c.quadraticCurveTo(mx + nx * (arch - width), my + ny * (arch - width), x, y)
  c.fill()
}

function fur(c, r, n, fill, x, y, w, h, angle, curve = 0) {
  for (let i = 0; i < n; i++) {
    const u = r(), v = r()
    const a = angle + (u - .5) * curve + r(-.24, .24)
    const l = r(4, 19)
    const ox = x + u * w, oy = y + v * h
    const dx = l * Math.cos(a), dy = l * Math.sin(a)
    stroke(c, ox, oy, dx, dy, r(.41, 1.65), l * -.11, fill)
    if (i % 5 === 0) stroke(c, ox + 1.3, oy + 1.3, dx * .81, dy * .83, .77, -1, fill)
  }
}

function haunch(c) {
  const r = random(105)
  const body = 'M50 265C43 186 119 122 205 128Q251 127 294 158C365 193 353 264 375 302Q355 336 287 331L125 326Q50 319 50 265Z'
  path(c, body, wash(c, 128, 333, '#7393b4', '#2a3b5a', '#1a263f', '#0a1124', '#0a0e1c'), deep, 2.8)
  clip(c, body)
  halo(c, 265, 222, 139, '5,7,22', .95)
  halo(c, 168, 155, 118, '99,123,166', .38, .53)
  path(c, 'M195 156Q263 173 260 250L282 229Q256 297 208 302C246 245 202 186 150 191Q161 176 202 182Z', '#1013296b')
  fur(c, r, 1450, '#b2deff22', 41, 115, 255, 113, 2.38, 1.48)
  fur(c, r, 782, '#09112451', 44, 128, 241, 170, 2.12, 1.85)
  const knee = 'M51 266C57 169 163 146 206 209C224 234 217 266 196 283Q216 281 238 299L244 326L64 333Z'
  path(c, knee, glaze(c, 64, 185, 144, 298, '#46567c', '#23324f', '#141c34', '#0b1121', '#261d30'))
  clip(c, knee)
  halo(c, 134, 205, 75, '93,113,153', .35, .64)
  fur(c, r, 1658, '#90c4e624', 44, 163, 179, 137, 2.14, 2.2)
  fur(c, r, 970, '#01071537', 55, 174, 180, 130, 2.16, 2.6)
  c.restore()
  path(c, 'M66 217Q106 151 177 185M96 203Q143 172 180 197M172 194Q211 211 214 241', null, '#a4b8d94d', 1.3)
  path(c, 'M183 281Q227 250 202 214Q231 247 202 277Q227 280 243 292Q210 286 183 281Z', '#0608178a')
  halo(c, 95, 316, 119, '172,85,68', .5, .28)
  c.restore()
  path(c, 'M53 232C70 170 133 119 211 129Q255 131 283 153', null, '#93bdda', 2.45)
  path(c, 'M87 177Q122 142 173 136M125 155Q159 127 213 131M61 209Q68 184 92 168', null, '#c3e5e9a1', 1.35)
  for (let i = 0; i < 94; i++) {
    const u = r(.28, 1.83)
    stroke(c, 188 - Math.cos(u) * 140, 257 - Math.sin(u) * 126,
      -r(4, 15) * Math.sin(u), r(2, 13) * Math.cos(u) - r(1, 6), r(.5, 1.8), 1, i % 4 ? '#94bfdf9e' : ice)
  }
}

function chest(c) {
  const r = random(802)
  const d = 'M203 216Q210 202 214 184L209 191Q227 151 269 135Q319 134 364 168Q398 186 398 237L407 230L400 252L407 248Q401 287 386 307C353 328 247 330 212 283Q219 285 219 278Q204 260 205 236L213 242L204 225L210 228Z'
  path(c, d, glaze(c, 212, 219, 401, 256, '#233553', '#0d152b', '#080d1c', '#211826', '#76403b'), deep, 1.6)
  clip(c, d)
  halo(c, 388, 241, 83, '255,149,56', .35, 1.31)
  halo(c, 323, 193, 92, '1,5,17', .98, .85)
  fur(c, r, 1273, '#9bbfe522', 202, 159, 156, 139, 1.93, -.55)
  fur(c, r, 888, '#f6914543', 357, 193, 55, 108, .95, .56)
  fur(c, r, 970, '#01051565', 207, 173, 200, 128, 1.87, -.79)
  path(c, 'M211 199Q221 183 241 179Q221 191 211 211Z', '#f5bc813d')
  halo(c,333,255,60,'223,223,202',.13,1.16)
  c.restore()
  path(c, 'M383 195Q399 214 398 236L407 230M400 254L407 248Q404 267 399 273', null, gold, 1.8)
}

function mittens(c) {
  const r = random(2049)
  // The foreshortened far leg rests a little farther back on the sill.
  const far = 'M358 242Q383 240 398 267Q401 279 403 300L411 320Q393 346 352 332Q336 321 350 290Z'
  path(c, far, glaze(c, 350, 273, 403, 275, '#080c1b','#1c1827','#633633'))
  clip(c, far)
  fur(c,r,235,'#f6c98a29',364,255,48,55,1.35)
  c.restore()
  const sock = 'M359 297Q375 301 382 293L385 299L401 295Q406 302 419 305C437 306 444 327 428 331Q424 339 410 336Q402 340 385 337Q356 338 351 327Q348 314 359 297Z'
  path(c, sock, glaze(c,407,298,389,335,'#fff1af','#fac67f','#c07c5c','#71465b'),night,1.7)
  clip(c, sock)
  fur(c,r,155,'#ffedaa55',354,289,84,40,.73,-.87)
  fur(c,r,60,'#64394331',358,302,82,36,.57,-.6)
  c.restore()
  path(c,'M401 295Q408 302 419 305Q438 309 435 323',null,'#fff3b5',2.6)
  path(c,'M427 331Q433 320 423 314M409 336Q418 322 407 315',null,'#8f4f48',2)
  const fore = 'M230 223Q246 207 280 227Q286 240 292 259C298 278 305 288 310 298L309 324Q265 345 239 314C223 291 213 255 230 223Z'
  path(c,fore,glaze(c,213,271,306,247,'#29314e','#121c31','#080e1d','#251928','#603635'))
  clip(c,fore)
  fur(c,r,484,'#86a3cb29',214,219,92,96,1.06,.58)
  fur(c,r,166,'#05091576',226,221,80,91,1.27)
  path(c,'M235 229Q212 268 246 306M267 224Q292 247 292 268',null,'#b5c5eb42',1.3)
  c.restore()
  const paw = 'M245 293Q257 303 271 297L268 302L280 297L279 301Q300 298 300 291Q304 299 318 301Q340 299 348 309C365 314 364 327 356 333Q356 343 339 342Q325 348 305 343Q277 347 261 337C250 331 242 309 245 293Z'
  path(c,paw,glaze(c,291,293,300,347,'#e8b385','#ffdda1','#ffe9b8','#d28d5c','#78515a'),deep,1.8)
  clip(c,paw)
  halo(c,338,305,54,'255,237,154',.95)
  halo(c,252,317,63,'104,78,99',.82)
  fur(c,r,328,'#ffefc836',242,295,118,44,.59,-1.1)
  fur(c,r,182,'#91544624',245,292,111,46,.66,-1)
  c.restore()
  path(c,'M289 340Q307 336 309 325C313 314 306 311 302 310Q318 310 316 324L309 344Q296 349 289 340M337 342Q344 320 333 313Q346 315 345 327L342 337ZM354 337Q357 330 350 320Q359 320 359 329Z','#ac625379')
  path(c,'M309 343Q317 321 305 316M339 341Q349 322 333 314M355 335Q358 329 350 322',null,'#854842',1.9)
  path(c,'M289 333Q284 320 293 318M318 316Q323 311 331 315M342 313Q351 313 355 320',null,'#fff2c2',2.5)
  for(let i=0;i<18;i++){
    const x=r(251,297)
    stroke(c,x,293+(x-250)*.12,r(1,6),r(4,10),r(.4,1.9),1,i%3?'#43304b':'#f6d59f')
  }
}

function ribbon(c) {
  const r = random(663)
  path(c,'M-64 -9Q-46 -10 -6 0Q41 -12 59 -30L62 -19Q19 6 -9 11L-58 4Z','#2c587b',deep,2)
  path(c,'M-7 4Q-26 6 -39 33L-32 29L-23 40Q-19 23 -3 15L9 39L14 29L30 33Q25 13 8 4Z',glaze(c,-24,5,20,31,'#4088ad','#123a65','#0d5890'),deep,2.5)
  const fabric = 'M-8 -9C-21 -15 -30 -26 -50 -22Q-60 -16 -55 -6C-49 5 -58 17 -49 23Q-35 29 -8 11L8 9Q22 12 35 18Q52 24 51 9C48 -5 57 -22 48 -25Q36 -32 6 -10Z'
  path(c,fabric,glaze(c,-47,-22,-35,31,'#64d4e3','#298cc4','#2072b1','#104375','#2985b7'),deep,2.8)
  clip(c,fabric)
  path(c,'M-5 -7C-21 -9 -41 -26 -53 -15Q-27 -7 -33 -2L-53 5Q-36 2 -10 7L-43 19L-14 17L0 8ZM3 -5Q36 -24 46 -20Q32 -15 26 -6L43 -12Q31 2 12 4L43 14L21 20Z','#9ad7d449')
  path(c,'M-5 -4L-39 -7L-20 3L-42 12L-12 9L-6 7ZM4 4L31 8L18 1L36 -13Q20 -8 7 -9Z','#052756a3')
  for(let j=0;j<180;j++){
    const x=r(-55,50),y=r(-25,26)
    line(c,'#c6c7d744',.5,[x,y,x+3.4,y-2.1])
  }
  c.restore()
  path(c,'M-53 -19Q-35 -22 -14 -8M16 -12Q42 -32 49 -22L48 -11M48 5Q50 24 25 11',null,'#a7e5e3',2)
  path(c,'M-12 -11Q-1 -17 11 -10Q16 1 11 12Q3 16 -9 14Q-17 6 -12 -11Z',glaze(c,-9,-11,7,11,'#66dbed','#329bdd','#1a659d','#09385d'),deep,2.2)
  path(c,'M-10 -8Q0 -13 10 -8M7 -6L8 6',null,'#94e1ed',1.7)
  star(c,1,0,5,'#ffda88')
}

function ear(c, warm) {
  // The base of each ear sits inside the skull, so it can swivel on a sound.
  const r = random(warm ? 25 : 12)
  const ear = 'M-31 4C-25 -23 -15 -57 11 -83Q15 -88 18 -81C26 -59 28 -22 26 3Q25 17 15 31L-24 19Z'
  path(c,ear,glaze(c,-27,-25,27,-40,'#131932',night,warm?'#6f3939':'#3b516b'),deep,3)
  clip(c,ear)
  path(c,'M-25 6Q-16 -34 12 -73Q24 -41 16 -8Q3 18 -25 6Z',wash(c,-77,11,warm?'#ff9556':'#d57e68','#ad4d46','#61283c','#19142b'),night,2)
  path(c,'M-14 -19Q-8 -45 11 -67Q-3 -34 -2 -18L11 -35L-2 -10Z','#f39569a8')
  path(c,'M15 -61Q26 -23 9 -8Q12 -34 15 -61', '#3a132d9e')
  fur(c,r,290,'#fbbd7325',-11,-71,34,61,1.86,.45)
  fur(c,r,132,'#58445765',-27,-61,47,52,-1.32)
  for(let i=0;i<43;i++) {
    const x=r(13,21), y=r(-41,4)
    stroke(c,x,y,-r(6,21),r(-13,9),r(.7,2.2),-2,i%3?'#201831':'#d08068')
  }
  c.restore()
  path(c,'M-26 -11Q-10 -62 12 -84Q19 -88 22 -54Q26 -29 26 -17',null,warm?gold:ice,2)
  path(c,'M-18 -36Q0 -68 10 -76M19 -78Q27 -37 21 -19',null,warm?'#ffdd93':'#658aad',1.2)
  for(let i=0;i<14;i++) {
    const y=r(-60,0)
    stroke(c,21,y,r(2,7),-r(8,21),r(.6,1.3),1,warm?'#ffd88fa4':'#a8c7e68a')
  }
}
function mask(c) {
  const r = random(8206)
  const d = 'M-85 -19Q-87 -62 -41 -74Q-9 -87 38 -75Q78 -65 84 -31L87 -17L91 -20L90 -7L95 -10Q93 2 87 13L96 9Q90 22 78 29L83 30L73 36Q64 47 45 51Q30 62 11 62Q-9 63 -29 52Q-48 51 -67 40L-61 39Q-86 32 -91 20L-84 21Q-99 13 -100 2L-92 6Q-101 -7 -99 -15L-91 -10L-95 -29Z'
  path(c,d,glaze(c,-84,-45,92,-25,'#233651','#10182d','#0e192b','#14192c','#312032','#7a4038'),deep,2.1)
  clip(c,d)
  halo(c,-9,-72,144,'123,162,205',.5,.46)
  halo(c,-25,24,108,'1,4,15',.64,.84)
  halo(c,63,11,89,'242,116,57',.32,.79)
  path(c,'M-73 -47Q-58 -54 -33 -58L-57 -48Q-9 -44 -12 -22Q-27 -42 -60 -29ZM-19 -74Q-13 -57 6 -49Q5 -58 -19 -74M5 -79Q18 -45 21 -51L28 -72L23 -42Q9 -43 5 -79M66 -54Q42 -55 36 -32Q54 -46 72 -34Z','#090c2096')
  for (const s of [-1,1]) {
    fur(c,r,841,s < 0 ? '#7094bd29' : '#f9946119',s<0?-94:13,-78,s<0?109:76,76,s<0?-2.32:-1.14,s<0?1.7:1.1)
    fur(c,r,601,'#0204154b',s<0?-95:12,-80,s<0?106:78,86,s<0?-2.3:-1.08,s<0?1.5:1.6)
    for(let j=0;j<655;j++){
      const x=r(15,91), y=r(-12,54)
      const col=j%3===0?'#01041359':s<0?'#92bbe327':'#ffae6927'
      stroke(c,s*x,y,s*r(4,17),r(-5,6)+y*.06,r(.48,1.3),2*s,col)
    }
  }
  halo(c,-31,-6,57,'2,5,13',.94,.88)
  halo(c,53,-7,37,'7,1,10',.87,.85)
  halo(c,15,24,46,'143,85,72',.31,.62)
  path(c,'M-67 -26Q-57 -48 -13 -37Q-42 -40 -67 -26M29 -36Q54 -56 70 -27Q51 -43 29 -36M-55 11Q-26 21 -5 5Q-16 23 -55 11M50 12Q71 11 77 0Q75 19 50 12', '#a3a6b153')
  path(c,'M-45 -47Q-20 -40 -19 -42M34 -45Q54 -56 65 -41M-77 1L-51 9M60 26L79 20',null,'#e8ac6f58',1.2)
  path(c,'M-10 16Q-1 6 1 -12Q3 14 21 6Q29 6 31 -18Q31 9 43 14L25 31L3 32Z','#08111ecc')
  c.restore()
  path(c,'M-80 -43Q-53 -84 8 -80Q29 -80 45 -72',null,ice,2.4)
  path(c,'M-78 -46Q-61 -72 -48 -69L-35 -74M-92 -18L-99 -26L-93 -9L-102 -11L-94 3',null,'#6da7d0',1.6)
  path(c,'M50 -71Q80 -57 84 -31L86 -17L91 -20L89 -8L94 -10L89 8M95 11Q90 21 77 29M77 33Q60 52 40 53',null,gold,2.3)
  for(let i=0;i<80;i++){
    const a=r(-1.2,1.25), x=64*a, y=-77+a*a*22
    stroke(c,x,y,r(-9,7),-r(3,9),r(.6,1.5),2,i%3?'#b0d7e0ab':'#5a83a9')
  }
  for(const s of [-1,1]){
    for(let j=0;j<34;j++){
      const a=r(-.15,.99)
      stroke(c,s*85*Math.cos(a),53*Math.sin(a),s*r(4,15),-r(1,9),r(.38,1.7),-s,s<0?'#82a2d578':'#ffb56cab')
    }
  }
}

function nose(c) {
  const r=random(95)
  const warm = wash(c,12,49,'#2e1f2c','#2f222a','#4e3339','#201a2a')
  path(c,'M-15 35Q-17 18 0 14Q13 8 27 12Q45 12 48 31Q44 42 29 41Q15 52 -2 41Z',warm)
  for(const s of [-1,1]){
    for(let i=0;i<145;i++){
      const u=r(1,23),v=r(4,19)
      stroke(c,16+s*u,18+v,s*r(4,12),v*.14,r(.35,1.4),1.4,s<0?'#ad817223':'#ffc67737')
    }
    for(const [x,y] of [[12,5],[18,7],[12,10],[24,11],[16,13]])oval(c,night,16+s*x,20+y,1.4,1)
  }
  path(c,'M-3 40Q9 51 17 43Q24 49 35 42Q29 56 18 53Q5 54 -3 40Z','#a5776a7d')
  path(c,'M15 24Q20 39 4 39Q-4 38 -6 35M17 32Q24 45 38 35',null,deep,2.7)
  path(c,'M5 41Q12 43 17 37Q22 41 30 41M10 48Q18 54 27 48',null,'#efb17c8a',1.3)
  path(c,'M5 15Q15 12 28 15Q31 17 26 21Q21 22 18 27Q16 29 14 27Q10 22 6 21Q2 17 5 15Z',wash(c,14,28,'#ffb380','#f68670','#a63e46'),night,2)
  oval(c,'#ffdb9e',20,16.7,4,1.4)
  path(c,'M7 20L12 20L14 24M21 23L23 19L27 19',null,'#762a35',1.5)
}

function eye(c, far, open, gaze, dip) {
  c.save()
  c.translate(far ? 54 : -26, far ? -8 : -4)
  c.rotate(far ? -.13 : .11)
  if (far) c.scale(.8,.95)
  const upper = 'M-24 2Q-16 '+(9 - 30 * open)+' -2 '+(10 - 30 * open)+'Q13 '+(11 - 29 * open)+' 24 0'
  const eyelid = upper + 'Q18 '+(5+13*open)+' 5 '+(10+10*open)+'Q-11 '+(12+11*open)+' -24 2Z'
  if(open > .04) {
    path(c,eyelid,wash(c,-23,22,'#9a461e','#e58728','#ffd34e','#fff396'),deep,4)
    clip(c,eyelid)
    for(let j=0;j<25;j++){
      const a=j*.251
      line(c,'#95462775',1.1,[Math.cos(a)*14,Math.sin(a)*15,Math.cos(a)*24,Math.sin(a)*23])
    }
    const x=gaze*7.9+(far?-1.35:1.65)
    const y=1+dip*2
    oval(c,'#bd581f7d',x,y,14.2,19.8)
    oval(c,'#120f1d',x,y,12.3,18.1)
    oval(c,'#273249',x,y-7,10.2,8.4)
    oval(c,'#080c15',x+.7,y+1,9.7,14.9)
    oval(c,'#fffbdc',x+5,y-7,4,4.3)
    oval(c,'#fff5cf',x-5,y+8.5,1.6)
    line(c,'#a4d8f2ca',1.15,[x-9.2,y-10,x-7,y-12.5,x-4,y-14])
    path(c,'M-19 6Q-15 14 -10 14',null,'#fff89e',1.3)
    c.restore()
  }
  path(c,upper,null,deep,4)
  if(open < .67) {
    c.globalAlpha *= smooth(1-open/.67)
    path(c,'M-20 7Q0 20 19 5',null,far?'#ecad68':'#aa8685',1.8)
  }
  c.restore()
}

function whiskers(c, tilt) {
  for(const s of [-1,1]){
    const length=s===1?111:135
    for(let i=0;i<5;i++){
      const x=16+s*(14+2*i)
      const y=22+3.3*i
      const bend=5*tilt
      const w=length-i*i*1.55
      const d='M'+x+' '+y+'q'+(s*w*.45)+' '+(i*6-17+bend)+' '+(w*s)+' '+(i*15-18+bend)
      path(c,d,null,i%2?'#f4c6a88f':s>0?'#ffcf8bde':'#ebdbbcb8',i%2?.76:1.17)
    }
  }
}

// The fur and the broad mass of the curled tail are cached together. The live
// edge curves all the way out of the haunch, with no joint at the flick.
function plume(c) {
  const r = random(204)
  path(c, 'M8 164H336V365H8Z', wash(c,180,346,'#3d5576','#2b3a55','#17273f','#101428','#171320'))
  halo(c,174,294,110,'122,149,187',.40,.31)
  path(c,'M116 185Q63 207 61 233Q47 281 174 306L195 322Q89 318 41 269Q27 231 48 208Z','#3755766e')
  for(let i=0;i<1800;i++) {
    const a=r(1.53,4.8), v=r(-12,39)
    const x=155+Math.cos(a)*(97+v), y=249+Math.sin(a)*(55+v)
    stroke(c,x,y,Math.sin(a)*r(5,17),-Math.cos(a)*r(2,10),r(.45,1.6),-1,i%2?'#799cb634':'#00061a4a')
  }
  for(let i=0;i<1100;i++){
    const x=r(96,300), y=r(240,346)
    const a=(x-203)/100
    stroke(c,x,y,r(4,18),r(-1.8,1.5)-a*1.8,r(.4,1.34),-1,i%2?'#070e1a52':'#7595bd42')
  }
  path(c,'M25 263Q17 225 58 196M31 241Q34 215 67 197',null,'#78a4c8',1.9)
  path(c,'M24 266Q38 329 148 338',null,'#b36543',1.7)
  path(c,'M137 300Q168 303 203 297M189 303Q209 297 239 304',null,'#7492af93',1.5)
}
function tip(c, t, rub, hairs) {
  const up = 7 + 5*Math.sin(t*1.24) + rub*41
  const curl = 8*Math.sin(t*.8) + rub*9
  const tx=282-curl,ty=323-up
  const d='M80 181Q65 201 72 223C66 274 114 298 175 296C208 293 227 297 245 300Q'
    +(tx-17)+' '+(308-up*.38)+' '+(tx-7)+' '+(ty-16)+'c22 -8 33 21 13 32Q'
    +(tx-5)+' '+(343-up*.32)+' 244 337Q219 331 184 340C92 353 24 310 21 256Q19 208 80 181Z'
  clip(c,d)
  hairs(c)
  halo(c,tx,ty+19,73,'220,119,72',.43,.41)
  c.restore()
  path(c,d,null,deep,2)
  path(c,'M213 335Q241 332 254 336M'+(tx+2)+' '+(ty-15)+'q9 1 11 11',null,'#ed975d',1.5)
}

// Pass elapsed seconds and normalized dials. A complete tap goes from 0 to 1
// in roughly 1.6 seconds. Both endpoints exactly match the resting pose.
export const watchCat = (density = 1) => {
  const d = Math.round(clamp(density,.5,2)*4)/4
  const back = plate(d,26,106,366,244,haunch)
  const bib = plate(d,192,116,231,221,chest)
  const paws = plate(d,198,204,249,153,mittens)
  const hairs = plate(d,10,171,316,182,plume)
  const tie = plate(d,-70,-37,142,86,ribbon)
  const coolEar = plate(d,-40,-103,88,151,c=>ear(c,false))
  const hotEar = plate(d,-40,-103,88,151,c=>ear(c,true))
  const head = plate(d,-114,-105,230,186,mask)
  const muzzle = plate(d,-39,-2,102,64,nose)
  return (c, time, { watch = 0, doze = 0, touch = 0 } = {}) => {
    const t = time
    const look = clamp(watch,-1,1)
    const sleepy = clamp(doze)
    const tap = clamp(touch)
    const rub = smooth(tap/.34) * smooth((1-tap)/.51)
    const lean = smooth(tap/.43) * smooth((1-tap)/.38)
    const breath = .7*Math.sin(t*1.97) + .3*Math.sin(t*1.97+.85)
    const blink = smooth((Math.abs(mod(t + 1.4, 5.59) - 3.29) - .025)/.12)
    const open = blink * (1-sleepy) * (1-smooth((tap-.13)/.19)*smooth((.78-tap)/.26))
    const turn = look * (1 - sleepy*.75) * (1-rub*.77)
    const twitch = smooth(1-Math.abs(mod(t, 8.13)-3.29)/.26)
    c.save()
    c.lineJoin=c.lineCap='round'
    oval(c,'#0d071948',228,337,204,10)
    oval(c,'#0909138a',214,337,140,7)
    oval(c,'#0909138a',342,341,74,5)
    back(c)
    c.save()
    c.translate(0, 315)
    c.scale(1,1+breath*.014)
    c.translate(0,-315)
    bib(c)
    c.restore()
    paws(c)
    tip(c,t,rub,hairs)
    c.save()
    c.translate(322+turn*4+rub*9, 151+sleepy*18-lean*9-breath*1.65)
    c.rotate(-.045+turn*.043+sleepy*.14+lean*.18+.012*Math.sin(t*.92))
    c.save()
    c.translate(-57,-45)
    c.rotate(-.29 - .16*sleepy - twitch*.23 - rub*.14)
    c.scale(-1,1)
    coolEar(c)
    c.restore()
    c.save()
    c.translate(55,-43)
    c.rotate(.05 + .13*sleepy + rub*.17)
    hotEar(c)
    c.restore()
    head(c)
    c.translate(turn*4, 2*sleepy-rub*4)
    eye(c,false,open,turn,sleepy)
    eye(c,true,open,turn,sleepy)
    muzzle(c)
    whiskers(c,breath*.24-lean)
    c.restore()
    c.save()
    c.translate(319+turn*2,236+sleepy*10-breath*1.2-lean*1.1)
    c.rotate(-.084+turn*.02+rub*.1)
    tie(c)
    c.restore()
    c.restore()
  }
}
