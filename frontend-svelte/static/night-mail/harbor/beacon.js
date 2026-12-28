// Gannet Light. The sky, sea, moving beam and paper grain belong to the harbour.
import { fir, halo, line, oval, path, random, rect, shape, star } from '../ink.js'

const navy = '#0b2034', lamp = '#ffb54f', butter = '#ffedbc'
const dawn = {
  stone:'#ffefbb', shade:'#d59764', blue:'#357784', red:'#f34427', ruby:'#9b2934',
  last:'#ffc253', grass:'#9aa648', pine:'#124956', face:'#207174', cut:'#53ada1'
}
const dusk = {
  stone:'#ffdea1', shade:'#d06a58', blue:'#494d72', red:'#fa493b', ruby:'#872240',
  last:'#ff9556', grass:'#d47b44', pine:'#2a3556', face:'#304466', cut:'#78778b'
}
const night = {
  stone:'#89bbb5', shade:'#397f85', blue:'#1e455d', red:'#b83136', ruby:'#552338',
  last:'#66b0ac', grass:'#28655e', pine:'#0e2d3b', face:'#103947', cut:'#256765'
}

/** @param {CanvasRenderingContext2D} c @param {'dawn'|'dusk'|'night'} phase */
export function light(c, phase) {
  const p = phase === 'night' ? night : phase === 'dusk' ? dusk : dawn
  const r = random(1691)
  c.save()
  c.beginPath()
  c.rect(0,0,520,460)
  c.clip()
  c.lineJoin = c.lineCap = 'round'

  // Narrow gouge with an asymmetric point.
  /** @param {string} color @param {number} x @param {number} y @param {number} u @param {number} v */
  function nick(color,x,y,u,v,w=2) {
    const d = Math.hypot(u,v)||1, a=v*w/d, b=u*w/d
    shape(c,color,[x,y,x+.19*u-a,y+.19*v+b,x+u,y+v,x+.55*u+a*.4,y+.55*v-b*.4])
  }
  /** @param {number} x @param {number} y @param {number} w @param {number} h */
  function pane(x,y,w,h) {
    rect(c,navy,x-3,y-4,w+6,h+6)
    rect(c,lamp,x,y,w,h)
    rect(c,butter,x,y,w*.61,h*.8)
    rect(c,navy,x,y+h*.38,w,2)
    rect(c,navy,x+w*.5-1,y,2,h)
    rect(c,p.last,x-4,y+h+2,w+8,2)
    if (p===night)halo(c,x+w/2,y+h/2,h*1.38,'255,160,54',.39)
  }

  // Two ranks of evergreens leave the western sky open.
  for(const [x,y,h] of [[160,340,79],[199,333,144],[216,324,98],[351,310,151],
    [385,289,122],[435,288,136],[480,315,213],[499,304,243],[528,302,175]]){
    fir(c,r,x,y,h,p.pine,p.cut)
  }
  path(c,'M307 310L364 287L435 268L521 245V329L320 340Z',navy)
  for(const [x,y,h] of [[179,337,95],[338,324,134],[464,302,129],[504,321,199],[519,313,153]]){
    fir(c,r,x,y,h,navy,p.grass)
  }

  // North-facing gable. The chimney catches the last of the low light.
  if (p!==dawn) {
    path(c,'M350 169C339 152 373 141 358 122Q375 133 361 147Q348 157 350 169Z M362 125Q345 119 359 103Q352 118 362 125Z','#f9e6bb59')
    nick('#f9e6bb66',355,164,13,-23)
  }
  path(c,'M327 239L365 200H413L465 246V316H322Z',p.shade,navy,5)
  path(c,'M372 247L413 198L462 244V315H370Z',p.stone)
  for(let i=0;i<10;i++)line(c,p.shade,1.6,[371,246+i*7,460,246+i*7])
  for(let i=0;i<8;i++)line(c,p.blue,1,[328,261+i*7,368,261+i*7])
  path(c,'M314 252L353 195H415L371 254Z',p.red,navy,4)
  path(c,'M331 249L371 197H410L368 249Z',p.ruby)
  for(let i=0;i<8;i++)nick(p.last,351+8*i,200,-34,47,1.5)
  path(c,'M346 222V177H365V222Z',p.ruby,navy,4)
  rect(c,p.red,347,180,10,39)
  rect(c,navy,341,172,29,8)
  rect(c,p.last,340,171,29,3)
  for(let i=0;i<5;i++)nick(p.shade,347,185+i*7,10,0)
  if (p===night) {
    halo(c,405,265,66,'255,154,53',.32)
    line(c,'#ffaf6382',2,[325,254,367,254])
  }
  path(c,'M359 254L413 188L477 246L464 254L415 207L373 257Z',p.red,navy,5)
  line(c,p.last,3,[359,252,413,189,474,243])
  oval(c,navy,415,234,12)
  oval(c,lamp,415,234,8)
  line(c,navy,2,[406,234,423,234])
  line(c,navy,2,[415,226,415,242])
  pane(344,267,14,24)
  pane(384,263,18,25)
  pane(434,263,17,25)
  rect(c,navy,407,267,22,47)
  rect(c,p.ruby,411,271,15,43)
  rect(c,lamp,413,274,11,13)
  oval(c,butter,423,293,1.7)
  if (p===night) {
    halo(c,417,285,37,'255,167,66',.37)
    halo(c,415,234,22,'255,167,66',.36)
  }
  // A witch's cap and swallowtail pennant above the lantern.
  const tower='M248 112H312L336 318H220Z'
  path(c,tower,p.stone,navy,5)
  c.save()
  c.clip(new Path2D(tower))
  path(c,'M264 110L243 318H300L298 114Z',p.shade)
  path(c,'M284 108L290 328H345V105Z',p.blue)
  path(c,'M227 141Q282 157 325 141V184Q282 204 226 184Z M214 223Q275 242 341 223V267Q280 287 210 267Z',p.red)
  path(c,'M283 149L325 141V184Q306 192 285 193Z M286 232L341 223V267L289 276Z',p.ruby)
  for(let i=0;i<77;i++) {
    const x=r(226,334),y=r(131,319)
    nick(i%3?'#0a203549':'#fff0b248',x,y,r(5,23),1,1)
  }
  for(let i=0;i<10;i++)nick('#071f3566',287+i*3,113,7+i*1.95,201,1.3)
  path(c,'M225 111L320 110L321 146L263 134L240 117Z',navy)
  c.restore()
  for(const [x,y,w] of [[241,184,46],[235,222,52],[232,265,58]]) {
    nick(p.last,x,y,w,7,1.7)
  }
  pane(263,156,12,23)
  pane(257,206,15,20)
  pane(252,245,16,23)
  path(c,'M246 323V296C246 277 275 277 275 296V322Z',navy)
  path(c,'M251 319V295Q260 280 269 295V320Z',p.ruby)
  path(c,'M251 297Q258 282 269 297Z',lamp)
  rect(c,lamp,251,298,3,22)
  oval(c,butter,265,305,1.7)
  line(c,navy,5,[280,46,280,8])
  path(c,'M278 11Q260 21 238 14L210 19L233 26L218 35Q242 25 253 30L278 25Z',p.red,navy,2.4)
  nick(p.last,273,13,-51,9,2.4)
  oval(c,lamp,280,7,4)
  path(c,'M236 56Q240 42 267 36L273 30H287L294 36Q325 43 325 56Z',p.red,navy,5)
  path(c,'M278 37Q294 39 299 56H321Q315 44 278 37Z',p.ruby)
  nick(p.last,248,50,26,-13,4)
  for(let j=0;j<6;j++)nick(p.ruby,280,37,10+j*5,15,1.25)
  rect(c,navy,232,53,96,7)
  rect(c,navy,244,59,72,46)
  rect(c,lamp,249,62,62,28)
  for(let i=0;i<5;i++)rect(c,'#ff792b',250+i*14,62,4,28)
  rect(c,butter,270,62,20,29)
  for(const x of [261,299])rect(c,navy,x,58,3,36)
  path(c,'M225 105H335L315 120H244Z',navy)
  line(c,p.last,2.5,[230,106,310,106])
  for(let i=0;i<9;i++)rect(c,navy,227+i*13,85,3,21)
  rect(c,navy,223,84,114,4)
  line(c,p.stone,1.6,[223,84,245,84])
  halo(c,280,76,p===night?72:49,'255,165,40',p===night ? .84 : .45)
  star(c,280,76,23,'#fff4ad',1.5)
  oval(c,'#ffffdf',280,76,8)

  // A stone footpath winds down from the gate to basalt shelves.
  const bluff='M9 445L44 409L81 399L101 366L148 343L173 321L231 310L266 315L334 301L401 312L448 303L521 267V446Z'
  path(c,bluff,navy)
  c.save()
  c.clip(new Path2D(bluff))
  path(c,'M14 449L42 411L118 369L81 404L168 371L144 395L244 344L199 414L267 380L291 351L355 324L313 375L394 347L365 395L465 318L526 305V375L491 363L442 415L450 376L379 425L402 387L317 435L335 391L280 405L227 452L238 406L141 439L168 415L79 443L83 426Z',p.face)
  path(c,'M22 432L70 410L98 412L159 392L95 428L99 419L31 446Z M117 381L184 333L226 328L175 356L207 353Z M231 377L301 342L278 366L312 345L252 390L257 375Z M334 366L365 334L427 316L378 350Z M416 412L530 345V367L467 388L476 377Z',p.cut)
  path(c,'M67 401L123 341L222 281L540 264L524 310L442 327L460 315L387 327L351 322L288 336L166 342L138 364Z',p.grass)
  path(c,'M38 414L77 406L113 377L53 402Z M90 391L176 337L230 329L159 332L248 301L136 312Z M207 323L266 315L318 319L381 313L336 332L265 324L209 345L266 347L157 378L196 350L234 350L187 347Z M378 318L430 308L469 296L430 315Z M292 385L337 355L301 363Z',p.last)
  for(let i=0;i<145;i++){
    const x=r(8,553),y=r(342,447)
    nick(i%4?navy:p.cut,x,y,r(-53,-9),r(6,48),r(.9,3.6))
  }
  for(let j=0;j<9;j++)nick(p.shade,102+j*6,366-j*3,69,-34,1.4)
  c.restore()
  // A few warm gouges from the open door and steps worn into the grass.
  if (p===night) {
    path(c,'M251 316L269 316L216 335L207 329Z M410 309H427L406 318L346 323L367 316Z','#e39a58')
    halo(c,257,306,34,'255,175,52',.42)
    halo(c,411,306,48,'255,175,52',.38)
  }
  for(let i=0;i<7;i++) {
    const x=243-11*i,y=321+3*i
    nick(p===night?lamp:butter,x,y,26,-.4,2.5)
    nick(p.pine,x,y+2,23,-.7,1.5)
  }
  for(let i=0;i<6;i++) {
    const x=143+18*i,y=345-i*6
    line(c,navy,3.8,[x,y,x-1,y-17])
    if(i<5)line(c,navy,2,[x,y-13,x+18,y-19])
    nick(p.last,x-2,y-17,1,11,1)
  }
  for(let i=0;i<21;i++) {
    const x=r(446,532),y=333-(x-430)*.51
    nick(i%3?navy:p.cut,x,y,r(-12,15),-r(16,42),r(3,7))
    if(i%4===0)oval(c,p.red,x,y-19,r(2,5))
  }
  for (let j=0;j<21;j++) {
    const x=307+j*6,y=311+r(-1,8)
    nick(j%3?p.grass:p.last,x,y,r(3,9),r(-12,0),1.7)
  }
  // Two gannets face into the wind on the low outcrop.
  for(const [x,y,s] of [[94,386,1.08],[73,403,.8]]){
    c.save()
    c.translate(x,y)
    c.scale(s,s)
    line(c,navy,2,[1,-8,0,0,-5,1])
    path(c,'M-10 -15Q-1 -16 13 -6Q-7 2 -10 -15',p.stone,navy,1)
    path(c,'M-7 -13L20 -3L8 -4Z',navy)
    oval(c,p===night?butter:p.last,-9,-16,5)
    oval(c,navy,-11,-17,1.2)
    nick(p.stone,-13,-15,-8,2,2)
    c.restore()
  }
  for(let i=0;i<12;i++)nick(p.face,508-8*i,444,-28,2-3*i,2.4)
  for(let j=0;j<12;j++) {
    const x=28+j*42
    nick(j%4?p.cut:p.stone,x,444+r(-3,5),r(20,69),r(-2,2),r(1,3))
  }
  path(c,'M148 446L184 427L224 434L257 450H108Z M342 444L384 424L435 427L465 442L492 447Z',navy)
  nick(p.cut,187,428,-40,18,5)
  nick(p.cut,386,425,44,4,5)
  nick(p.stone,97,452,148,-1,2.4)
  nick(p.cut,206,455,86,-1,2)
  c.restore()
}
