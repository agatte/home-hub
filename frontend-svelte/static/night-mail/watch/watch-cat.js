import { clamp, halo, line, mod, oval, path, random, smooth, star, wash } from '../ink.js'
import { clip, fur, glaze, plate, ruff, stroke } from './brush.js'
import { tabbyHead } from './tabby.js'

// Fig, on the inside of the glass. Window light above, clock light on the right.
// Only the eyes, whiskers and end of the tail are inked on each frame.
const night = '#081020'
const deep = '#060b16'
const gold = '#ffbd69'
const ice = '#bde2f1'

function haunch(c) {
  const r = random(105)
  const body = 'M50 265C43 186 119 122 205 128Q251 127 294 158C365 193 353 264 375 302Q355 336 287 331L125 326Q50 319 50 265Z'
  path(c, body, wash(c, 128, 333, '#a1b2c0', '#6e717b', '#554c4b', '#2f2c32', '#27232e'), deep, 2.8)
  clip(c, body)
  halo(c, 265, 222, 139, '5,7,22', .95)
  halo(c, 168, 155, 118, '99,123,166', .38, .53)
  path(c, 'M195 156Q263 173 260 250L282 229Q256 297 208 302C246 245 202 186 150 191Q161 176 202 182Z', '#1013296b')
  path(c,'M114 120Q150 151 125 178Q131 142 86 129M152 123Q192 151 159 187Q168 148 129 132M194 117Q217 145 198 173Q194 139 170 118M233 126Q262 143 244 171Q237 135 216 123','#272637a6')
  fur(c, r, 1450, '#b2deff22', 41, 115, 255, 113, 2.38, 1.48)
  fur(c, r, 782, '#09112451', 44, 128, 241, 170, 2.12, 1.85)
  const knee = 'M51 266C57 169 163 146 206 209C224 234 217 266 196 283Q216 281 238 299L244 326L64 333Z'
  path(c, knee, glaze(c, 64, 185, 144, 298, '#838994', '#62616a', '#443e42', '#302c30', '#44333a'))
  clip(c, knee)
  halo(c, 134, 205, 75, '93,113,153', .35, .64)
  path(c,'M49 197Q102 168 134 212Q72 185 55 230M41 243Q98 201 147 245Q104 226 55 267M73 283Q133 246 194 277Q137 266 94 304','#2627349c')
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
  path(c, d, glaze(c, 212, 219, 401, 256, '#656875', '#494347', '#302d30', '#423535', '#995b40'), deep, 1.6)
  clip(c, d)
  halo(c, 388, 241, 83, '255,149,56', .35, 1.31)
  halo(c, 323, 193, 92, '1,5,17', .98, .85)
  fur(c, r, 1273, '#9bbfe522', 202, 159, 156, 139, 1.93, -.55)
  fur(c, r, 888, '#f6914543', 357, 193, 55, 108, .95, .56)
  fur(c, r, 970, '#01051565', 207, 173, 200, 128, 1.87, -.79)
  path(c, 'M211 199Q221 183 241 179Q221 191 211 211Z', '#f5bc813d')
  halo(c,333,255,60,'223,223,202',.13,1.16)
  c.restore()
  c.save()
  c.translate(310,128)
  c.scale(.99,1.04)
  ruff(c)
  c.restore()
  path(c, 'M383 195Q399 214 398 236L407 230M400 254L407 248Q404 267 399 273', null, gold, 1.8)
}

function mittens(c) {
  const r = random(2049)
  // The foreshortened far leg rests a little farther back on the sill.
  const far = 'M358 242Q383 240 398 267Q401 279 403 300L411 320Q393 346 352 332Q336 321 350 290Z'
  path(c, far, glaze(c, 350, 273, 403, 275, '#393136','#5b4943','#926143'))
  clip(c, far)
  path(c,'M343 252Q377 280 397 252L409 270Q383 292 349 266M339 266Q368 294 411 279L413 288Q383 307 347 276','#271d26a1')
  fur(c,r,235,'#f6c98a29',364,255,48,55,1.35)
  c.restore()
  const rear = 'M359 297Q375 301 382 293L385 299L401 295Q406 302 419 305C437 306 444 327 428 331Q424 339 410 336Q402 340 385 337Q356 338 351 327Q348 314 359 297Z'
  path(c, rear, glaze(c,407,298,389,335,'#786053','#896b54','#513b3a','#32242d'))
  path(c,'M401 295Q406 302 419 305C437 306 444 327 428 331Q424 339 410 336Q402 340 385 337Q356 338 351 327Q348 314 359 297',null,night,1.7)
  clip(c, rear)
  fur(c,r,155,'#ffecb83d',354,289,84,40,.73,-.87)
  fur(c,r,60,'#64394331',358,302,82,36,.57,-.6)
  c.restore()
  path(c,'M401 295Q408 302 419 305Q438 309 435 323',null,'#f8c883',2.6)
  path(c,'M427 331Q433 320 423 314M409 336Q418 322 407 315',null,'#362529',2)
  const fore = 'M230 223Q246 207 280 227Q286 240 292 259C298 278 305 288 310 298L309 324Q265 345 239 314C223 291 213 255 230 223Z'
  path(c,fore,glaze(c,213,271,306,247,'#797480','#524c54','#29272e','#46383a','#72463e'))
  clip(c,fore)
  path(c,'M225 241Q260 259 293 233L299 248Q265 269 220 250M220 269Q265 287 303 258L307 268Q273 297 226 281','#1c1726a8')
  fur(c,r,484,'#86a3cb29',214,219,92,96,1.06,.58)
  fur(c,r,166,'#05091576',226,221,80,91,1.27)
  path(c,'M235 229Q212 268 246 306M267 224Q292 247 292 268',null,'#b5c5eb42',1.3)
  c.restore()
  const paw = 'M245 293Q257 303 271 297L268 302L280 297L279 301Q300 298 300 291Q304 299 318 301Q340 299 348 309C365 314 364 327 356 333Q356 343 339 342Q325 348 305 343Q277 347 261 337C250 331 242 309 245 293Z'
  path(c,paw,glaze(c,291,293,300,347,'#48404a','#645a56','#86766d','#544846','#382d33'))
  path(c,'M318 301Q340 299 348 309C365 314 364 327 356 333Q356 343 339 342Q325 348 305 343Q277 347 261 337C250 331 242 309 245 293',null,deep,1.8)
  clip(c,paw)
  halo(c,338,305,54,'255,218,149',.31)
  halo(c,252,317,63,'104,78,99',.82)
  fur(c,r,328,'#dec8ac48',242,295,118,44,.59,-1.1)
  fur(c,r,182,'#91544624',245,292,111,46,.66,-1)
  c.restore()
  path(c,'M289 340Q307 336 309 325C313 314 306 311 302 310Q318 310 316 324L309 344Q296 349 289 340M337 342Q344 320 333 313Q346 315 345 327L342 337ZM354 337Q357 330 350 320Q359 320 359 329Z','#39243079')
  path(c,'M309 343Q317 321 305 316M339 341Q349 322 333 314M355 335Q358 329 350 322',null,'#352830',1.9)
  path(c,'M289 333Q284 320 293 318M318 316Q323 311 331 315M342 313Q351 313 355 320',null,'#ccaa86',2.5)
  fur(c,r,161,'#97887863',245,279,54,25,1.22)
  fur(c,r,84,'#e4c49640',359,279,38,21,1.2)
  // The long collar overlaps the shoulders, especially above the bow.
  for (const side of [-1,1]) {
    for(let j=0;j<110;j++) {
      const x = r(28,73), y=202+(74-x)*.28+r(-5,10)
      stroke(c,310+side*x,y,side*r(-4,13),r(7,30),r(.45,3),side*4,
        ['#e6d5bf85','#c9b9a5a8','#8d7a6c9e','#483d40cc'][j%4])
    }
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

// The fur and the broad mass of the curled tail are cached together. The live
// edge curves all the way out of the haunch, with no joint at the flick.
function plume(c) {
  const r = random(204)
  path(c, 'M8 164H336V365H8Z', wash(c,180,346,'#707c89','#605d68','#483e42','#352f32','#32282c'))
  halo(c,174,294,110,'122,149,187',.40,.31)
  path(c,'M116 185Q63 207 61 233Q47 281 174 306L195 322Q89 318 41 269Q27 231 48 208Z','#3755766e')
  path(c,'M25 219Q51 201 89 226L86 245Q53 223 12 245M11 267Q41 236 85 253L95 268Q52 265 32 289M54 326Q45 298 93 273L104 279Q70 306 89 345M123 354Q103 300 137 285L151 290Q121 321 154 350M178 342Q157 311 185 285L195 293Q179 320 207 347M225 355Q201 307 235 286L245 296Q224 309 254 342','#1e1923b9')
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
  const bib = plate(d,192,116,231,229,chest)
  const paws = plate(d,198,204,249,153,mittens)
  const hairs = plate(d,10,171,316,182,plume)
  const tie = plate(d,-70,-37,142,86,ribbon)
  const head = tabbyHead(d)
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
    c.translate(318+turn*7+rub*9, 136+sleepy*18-lean*6-breath*1.65)
    c.rotate(.037+turn*.07+sleepy*.14+lean*.19+.014*Math.sin(t*.92))
    c.scale(.94,.93)
    head(c,{open, gaze:turn, flick:twitch + rub*.48, sway:breath*.24-lean})
    c.restore()
    c.save()
    c.translate(319+turn*2,255+sleepy*10-breath*1.2-lean*1.1)
    c.rotate(-.084+turn*.02+rub*.1)
    c.scale(.81,.81)
    tie(c)
    c.restore()
    c.restore()
  }
}
